# AlejandrIA — documentación del modelo y proceso experimental

**Corte documental:** 22 de noviembre de 2026.

**Propósito:** explicar el proceso de EDA, preparación, entrenamiento, adaptación y evaluación que da soporte al servicio de recomendación.

**Versión en servicio:** factorización matricial y TF‑IDF base **V2**, más ranking **`rrf_neighbors_v1_20261122`**.

**Naturaleza:** sistema académico experimental; perfil calculado y mejora offline no equivalen a relevancia garantizada para todos los lectores.

## 1. Qué se entiende por «modelo» en el servicio

El servicio no contiene una única red que resuelva todas las tareas. Integra:

1. **Factorización matricial (MF):** aprende factores y sesgos de ratings históricos.
2. **TF‑IDF:** representa el contenido bibliográfico y permite similitud/perfiles textuales.
3. **Fold-in:** adapta vector y sesgo de una cuenta local con ítems MF congelados.
4. **Vecinos colaborativos:** índice disperso de preferencias positivas históricas.
5. **Política RRF:** combina rangos de MF, vecinos, contenido y popularidad.

La disponibilidad física se calcula en PostgreSQL. Ninguno de estos modelos sabe
por sí mismo si una copia está prestada o reservada.

```mermaid
flowchart TD
    A[Goodreads JSONL: seis subconjuntos y metadatos] --> B[Consolidación y auditoría Parquet V2]
    B --> C[EDA: calidad, distribuciones, actividad y fechas]
    C --> D[Ratings explícitos, resolución de pares y núcleo 5-5]
    D --> E[Train / validación / test y mappings]
    E --> F[MF V2: embeddings y sesgos]
    B --> G[Metadatos bibliográficos: TF-IDF V2]
    E --> H[Positivos de train: índice de vecinos]
    F --> I[Evaluación y selección solo con validación]
    G --> I
    H --> I
    I --> J[Test separado, criterio de aceptación y promoción RRF]
    J --> K[FastAPI de inferencia]
    L[Ratings de cuentas locales en PostgreSQL] --> M[Worker Go y fold-in versionado]
    F --> M
    M --> K
    K --> N[Go: identidad, exclusiones e inventario]
    N --> O[Frontend: resultados y estado interpretable]
```

## 2. Origen y evolución de los datos

Se utiliza **Goodreads Book Graph**, recopilado a finales de 2017. Se empezó con
poesía y cómics y se amplió a seis fuentes: `poetry`, `comics_graphic`,
`fantasy_paranormal`, `history_biography`, `mystery_thriller_crime` y `young_adult`.
Se añaden autores, géneros aproximados y obras globales relacionados con ese catálogo.

Los archivos `.json` son JSON Lines. Las fuentes se conservan inmutables y se leen
incrementalmente con DuckDB; no se cargan millones de objetos JSON en memoria.
Se preservan IDs originales como texto, las participaciones de autor con su rol y
la diferencia entre procedencia de un subconjunto y etiqueta temática.

| Indicador | V1 inicial | V2 utilizado |
|---|---:|---:|
| Libros únicos | 125.871 | 931.048 |
| Interacciones consolidadas | 10.075.726 | 136.268.667 |
| Ratings explícitos antes de resolver pares | 5.740.862 | 62.178.947 |
| Train colaborativo | 4.896.341 | 59.798.829 |
| Usuarios en train | 152.822 | 688.730 |
| Libros en train | 78.227 | 566.739 |

Fuentes: salidas guardadas del EDA V2 y
`data/reports_v2/v1_v2_training_comparison.csv`. El crecimiento de train fue 12,21
veces; eso no implica distribuciones equivalentes ni mejor ranking automáticamente.

El detalle de archivos, condiciones académicas de uso, diccionario y tamaños está
en [dataset_goodreads.md](dataset_goodreads.md). Los datos de biblioteca posteriores
—emails, credenciales, ejemplares, reservas y préstamos— no son el dataset histórico.

## 3. Consolidación y auditoría antes del modelado

`src/data/build_dataset.py` crea nueve tablas Parquet relacionales/auditadas:
libros, autores, obras, relaciones de autor/género, procedencia de libros,
interacciones, procedencia de interacciones y auditoría de duplicados.

Decisiones aplicadas:

- Una fila canónica por `book_id`, con selección determinista por fuente. No se
  fusionan ediciones por títulos parecidos. Los conflictos auditados de libro
  comprueban título y work_id, no todos los campos posibles.
- Réplicas de `review_id` se consolidan cuando coincide el payload normalizado;
  variantes contradictorias se preservan/auditan. La procedencia multigénero no se pierde.
- Números y fechas se convierten con manejo de errores/nulls; las fechas raw se
  conservan junto a UTC. `date_added` no se transforma en fecha de lectura.
- `rating=0` permanece como ausencia de valoración explícita; se añaden
  `has_explicit_rating` y `explicit_rating` nullable.
- Se comprueban referencias libro–interacción, libro–autor y libro–obra.
- Faltantes, baja popularidad e ISBN ausente no justifican descartes automáticos
  en esta capa. Se separa auditoría de filtros posteriores de entrenamiento.

La ejecución V2 consolidó 156.677.909 apariciones de interacción en 136.268.667
filas auditadas, deduplicando 20.409.242 réplicas normalizadas. Se registraron cero
grupos conflictivos de review_id y cero huérfanos bajo las comprobaciones aplicadas.
Los conteos proceden de `data/reports_v2/quality_summary.csv`; cero huérfanos no
significa información bibliográfica completa o infalible.

## 4. EDA realizado y decisiones derivadas

### 4.1. Evidencia de ejecución de los cuadernos

| Cuaderno V2 | Estado guardado auditado | Función |
|---|---|---|
| `notebooks/v2/01_EDA_Goodreads.ipynb` | 7 de 7 celdas de código con ejecución | Consultas agregadas, calidad, figuras e interpretación |
| `notebooks/v2/02_Entrenamiento_Colaborativo.ipynb` | 3 de 3 celdas con ejecución | Inspección de resultados persistidos del entrenamiento por CLI |
| `notebooks/v2/03_Contenido_Hibrido.ipynb` | 0 de 6 celdas con ejecución guardada | Cuaderno explicativo/de inspección; no se declara ejecutado completo |

La ausencia de ejecución guardada del último cuaderno no significa ausencia de
artefactos: TF‑IDF, configuraciones y métricas existen como salidas de scripts.
Esta documentación inspecciona esas evidencias; no afirma haber vuelto a ejecutar
el EDA completo o entrenado de nuevo durante su redacción.

### 4.2. Preguntas, métodos y hallazgos

| Pregunta | Método del EDA | Evidencia / decisión |
|---|---|---|
| ¿Qué cambia al ampliar géneros? | Comparación V1/V2, barras por procedencia y solapamiento | 931.048 ediciones y 136.268.667 interacciones; pertenencia multifuente conservada |
| ¿Faltan textos o idioma? | Conteos globales DuckDB y barras de idioma | Conservar libros; usar otros campos en contenido y declarar límites multilingües |
| ¿Hay años/páginas atípicos? | Conteos y distribución temporal | Marcar para revisión, sin excluir automáticamente valores altos |
| ¿Qué significa el 0? | Distribución de ratings frente a ausencia de rating | Solo 1–5 para MF explícito; no interpretar 0 como rechazo |
| ¿Está concentrada la actividad? | Medianas/percentiles aproximados y barras por orden de magnitud | Núcleo posterior auditable y baseline de popularidad obligatorio |
| ¿Cómo son las fechas? | Conteos por año UTC y revisión semántica | Partición por fecha añadida con limitación, no cronología de lectura demostrada |
| ¿Rating e indicador de lectura se asocian? | Muestra reservoir de 500.000 filas, semilla 2026 | Relación descriptiva muestral; sin conclusión causal |

Resultados bibliográficos globales guardados:

| Indicador | Conteo |
|---|---:|
| Sin descripción | 103.564 |
| Sin idioma | 366.529 |
| Sin año numérico | 209.702 |
| Sin número de páginas | 270.282 |
| Año marcado por el criterio exploratorio <1000 o >2026 | 324 |
| Páginas marcadas por ≤0 o >5000 | 4.066 |

Los umbrales exploratorios no equivalen a restricciones técnicas SQL. Por ejemplo,
el importador bibliográfico permite años 1–9999 y convierte páginas no positivas
a NULL; no elimina todas las observaciones que el EDA considera atípicas.

Distribución de las interacciones auditadas:

| Rating | Filas |
|---|---:|
| 1 | 1.106.679 |
| 2 | 3.457.617 |
| 3 | 13.578.326 |
| 4 | 22.507.750 |
| 5 | 21.528.575 |
| Sin rating explícito | 74.089.720 |

El EDA identifica 848.142 usuarios en todas las interacciones y 931.046 libros
interactuados. Reporta mediana aproximada 57 interacciones/usuario y 16/libro;
p99 aproximado 1.539 y 2.065. No son las medianas de train ni del subconjunto
explícito filtrado. Su cociente observaciones/(usuarios×libros) es aproximadamente
0,000173 —0,0173 %—, calculado sin matriz densa. Para ocupación binaria estricta
habría que usar pares distintos; no se presume unicidad de todas las filas implícitas.

Nueve figuras se guardaron en `data/reports_v2/figures/`: fuentes de libros e
interacciones, idiomas, publicación, géneros, ratings, órdenes de actividad,
fechas de interacción y relación rating/lectura muestral. La auditoría de este
documento comprobó su existencia; no recalculó sus distribuciones.

## 5. Dataset supervisado y particiones

`src/ml/prepare_training.py` transforma únicamente la capa auditada:

1. Selecciona ratings explícitos 1–5.
2. Resuelve pares usuario–libro por última fecha añadida, luego actualizada e
   interaction_id. En V2 quedaron las mismas 62.178.947 filas: no hubo pares
   repetidos eliminados en esta resolución.
3. Aplica núcleo iterativo **5–5** por usuario/libro: 61.176.289 observaciones,
   688.730 usuarios y 566.784 libros, después de seis iteraciones.
4. Retiene por usuario el último registro para test, el anterior para validación
   y el resto para train. El núcleo previo garantiza al menos tres registros de
   train por usuario, no cinco después del split.
5. Construye mappings desde train y retira objetivos de libros sin embedding
   entrenable: 69 filas de validación y 213 de test.

| Partición / entidad | Resultado final |
|---|---:|
| Train | 59.798.829 |
| Validación | 688.661 |
| Test | 688.517 |
| Usuarios train | 688.730 |
| Libros train | 566.739 |

Los IDs originales se relacionan con índices consecutivos mediante
`user_mapping.parquet` y `book_mapping.parquet`; los índices no se interpretan
por posición física del Parquet. Las fechas son UTC y conservan semántica de
incorporación. El núcleo conoce actividad futura para decidir elegibilidad, y
los usuarios/ítems nuevos no están representados en este protocolo: son límites
explícitos, no afirmaciones de evaluación libre de toda forma de fuga.

## 6. Entrenamiento global de factorización matricial

### 6.1. Arquitectura y objetivo

Implementación: [`src/ml/collaborative.py`](../src/ml/collaborative.py).

```text
rating_estimado(u,i) = media_train + sesgo_usuario[u] + sesgo_libro[i]
                    + vector_usuario[u] · vector_libro[i]
```

Los vectores tienen 32 factores latentes, no 32 géneros interpretables. El modelo
contiene **41.430.477 parámetros entrenables** de embeddings/sesgos; la media
global es un buffer fijo. Se optimiza **MSE** con Adam. No se implementó BPR ni
otra pérdida de ranking en este entrenamiento global.

### 6.2. Configuración ejecutada y recursos

| Parámetro | Valor registrado |
|---|---|
| Semilla | 2026 |
| Factores | 32 |
| Batch size | 65.536 |
| Learning rate | 0,005 |
| Weight decay | 0,00001 |
| Máximo de épocas | 12 |
| Paciencia configurada | 3 |
| Media train | 3,962159292450359 |
| Dispositivo de entrenamiento | CUDA; RTX 2060 de 6 GiB en el entorno de desarrollo |
| Carga de datos | PyArrow por row groups, `num_workers=0` |

`ParquetBatchDataset` permuta grupos de filas y filas reproduciblemente por época;
combina remanentes para formar batches y transfiere solo índices/rating a GPU.
El historial registra **913 batches y 59.798.829 filas por época**. Evita cargar
todo el dataset como objetos Python o duplicarlo en workers de carga.

### 6.3. Selección y curva observada

El checkpoint se seleccionó por menor **MSE de validación**, sin usar test para
elegir la época. Resumen de `training_history.csv`:

| Época | MSE train | MSE validación | RMSE validación |
|---:|---:|---:|---:|
| 1 | 0,870596 | 0,845655 | 0,919595 |
| 7 | 0,779108 | 0,830306 | 0,911211 |
| 10 —seleccionada— | 0,778247 | 0,830230 | 0,911169 |
| 12 | 0,777603 | 0,830556 | 0,911348 |

Se ejecutaron las 12 épocas; la razón de parada fue **`max_epochs_reached`**.
La paciencia estaba configurada, pero no produjo una parada anticipada efectiva.
La divergencia leve posterior a la época 10 justifica restaurar ese checkpoint,
no concluir que más épocas mejorarían el ranking.

Se registraron unos **213,77 s** de entrenamiento, RSS máximo cercano a 1,33 GB,
835.357.184 bytes máximos de VRAM asignada y hasta 2.060 MiB de memoria GPU
observada. Son medidas de aquella ejecución, no requisitos mínimos o tiempos
garantizados en otra máquina; las métricas de memoria tienen definiciones distintas.

La referencia de media global obtuvo MAE 0,748260 y RMSE 0,968903; MF obtuvo
0,720714 y 0,911169 en validación. La mejora de estrellas no certificó ranking
Top‑10: los evaluadores posteriores mostraron limitaciones frente a popularidad.

## 7. Construcción del recomendador de contenido

`src/ml/build_content.py` utiliza la composición de `src/ml/content.py`:

```text
documento = título + título + descripción + nombres_de_participantes
          + géneros_temáticos + idioma
```

El título se repite para reforzar su presencia cuando faltan descripciones. Con
TF sublineal y normalización eso no equivale a duplicar exactamente su contribución
final. Se usan los nombres disponibles de las participaciones, sin convertir por
esa razón a todos los participantes en autores principales.

Configuración: minúsculas, normalización de acentos Unicode, uni/bigramas,
`min_df=2`, `max_features=80000`, `sublinear_tf=True`, norma L2 y float32. Los campos
vacíos aportan texto vacío. No se incorporan `average_rating`, `ratings_count`,
`similar_books`, la procedencia de género ni estanterías de estado/propiedad.

Resultado persistido: **931.048 × 80.000**, **136.073.254** pesos no nulos y
**1.092.310.228 bytes** de buffers CSR. La construcción registró ~445,90 s y RSS
~5,58 GB. No se construye una matriz densa libro–libro. El vectorizador, matriz
comprimida y mapping de filas se guardan en `artifacts/v2/content_tfidf/`.

Un perfil de contenido se forma con el promedio de libros positivos y norma L2.
El producto punto entre vectores normalizados equivale a coseno. Para cuentas
locales todavía insuficientes para fold-in, el fallback actual utiliza géneros y
hasta 20 títulos positivos entre las primeras 100 valoraciones consultadas, una
aproximación diferente del perfil por vectores de un usuario adaptado.

## 8. Baselines e híbridos anteriores

Se evaluaron media global para ratings y popularidad de train para ranking. El
primer experimento híbrido con candidatos muestreados seleccionó 50/50 y registró
test; una calibración posterior sobre 100 usuarios de validación y catálogo
colaborativo completo seleccionó **30 % contenido / 70 % colaborativo**.

El primer piloto de fold-in seleccionó **90 % contenido / 10 % colaborativo**
con lambda 0,01; su híbrido no recuperó objetivos Top‑10 en sus muestras de test.
Cambiar la mezcla era un experimento independiente de aprender el vector local.
Esos resultados se conservan, con sus universos y pesos, como referencias.

Las tres mezclas no deben atribuirse a un único experimento o compararse entre
cohortes como si solo hubiera cambiado un parámetro. El [documento consolidado](baseline_evaluacion_y_riesgos.md)
contiene todas las tablas y su interpretación.

## 9. Fold-in automático de cuentas locales

`src/ml/fold_in.py` ajusta vector y sesgo propios con los vectores/sesgos de libros
congelados. Para cada rating se resta la media global y el sesgo del ítem y se
resuelve regresión regularizada en float64:

```text
minimizar sum_i (rating_i - media - sesgo_i - vector_usuario·vector_i - sesgo_usuario)^2
           + lambda * (||vector_usuario||² + sesgo_usuario²)
```

Se usa `numpy.linalg.solve`, sin épocas ni actualización de parámetros globales.
Los ratings bajos 1–3 también influyen. La política inicial exige cinco book_id
distintos con embedding y al menos un positivo con contenido no nulo; es una regla
experimental, no un umbral estadísticamente óptimo ni cinco obras independientes.

En PostgreSQL, guardar/editar/borrar ratings encola una revisión atómicamente.
Un worker Go consulta cada tres segundos, toma un snapshot, calcula vía FastAPI y
publica solo si revisión/token siguen vigentes. Lease de 60 s y reintentos de 30 s
permiten recuperación. Cambios de mapping/modelo compatible también invalidan
perfiles. Mientras no haya perfil válido se usa contenido.

Los parámetros quedan en JSONB privado, junto con firma del bundle y hash del
snapshot; se preservan IDs positivos y soporte completo para reproducir la
elegibilidad. La API pública solo expone estado/conteos/revisiones. Las cuentas
históricas de prueba conservan su embedding histórico y no se adaptan como locales.
Detalles: [fold_in_local.md](backend/fold_in_local.md).

## 10. Construcción de vecinos y selección del ranking vigente

### 10.1. Índice colaborativo positivo

`src/ml/neighborhood.py` recorre train por lotes Arrow y crea una CSR
688.730 × 566.739 con **42.324.053 pares positivos**. Cada par indica presencia
de rating ≥4; los demás no se convierten en rechazo implícito.

Ponderación de ítem y normalización:

```text
idf_i = log((N_usuarios + 1) / (usuarios_positivos_del_ítem_i + 1)) + 1
X_u   = normalización_L2(presencias_positivas_u * idf)
```

La consulta usa los positivos observados, calcula coseno, selecciona **100 vecinos**
y suma preferencias ponderadas por similitud al cuadrado. La CSR facilita filas
y una CSC facilita columnas; no se materializa similitud usuario–usuario densa.
Se excluye el propio usuario al evaluar y servir históricos. Una cuenta local
nueva no pertenece al índice. IDF y popularidad provienen exclusivamente de train.

### 10.2. Experimento congelado

`src/ml/ranking_experiment.py` evaluó seis fusiones predefinidas y controles:
popularidad, MF, contenido, híbridos heredados y vecinos solos. Seleccionó en
**500 usuarios de validación** —semilla 20261122— y comprobó en **otros 500 de
test** —20261123—. Los cuatro modos usan las mismas personas de cada cohorte:
histórico completo y local 5/10/20. Se exige historial train ≥20 y positivo entre
los últimos cinco; por tanto no representa todas las cuentas recién creadas.

Plan, hashes de datos/código y selección se congelan antes de test; se rechaza
el solapamiento de cohortes, objetivo conocido y soporte posterior al objetivo.
No se alteraron parámetros tras observar la prueba. Se midió por edición y obra,
con sus poblaciones explícitas, y se evitó dar crédito aleatorio a señales cero.

La política seleccionada entre híbridos combina **rangos** con RRF:

```text
score = 0,10/(60+rango_MF) + 0,60/(60+rango_vecinos)
      + 0,20/(60+rango_contenido) + 0,10/(60+rango_popularidad)
```

No son porcentajes de probabilidad ni el min-max 30/70 cambiado de nombre. El
componente MF de una cuenta local sí utiliza su vector fold-in; vecinos y
contenido usan positivos, mientras los ratings bajos influyen en MF y todos los
libros valorados se excluyen de las nuevas recomendaciones.

### 10.3. Aceptación, promoción y límites

El criterio previo exigía al menos 500 casos y límite inferior positivo del IC95 %
bootstrap pareado de delta NDCG@10 frente a híbrido heredado y popularidad, en los
cuatro modos. Se cumplió. `promote_ranking.py` copió a `artifacts/v3/ranking/` solo
tras comprobar selección/aceptación e integridad; no sobrescribe destinos con datos.

| Test por edición, 500 casos/modo | Recall anterior | Recall RRF | NDCG anterior | NDCG RRF |
|---|---:|---:|---:|---:|
| Histórico | 0,010 | 0,038 | 0,005226 | 0,018741 |
| Local 5 | 0,012 | 0,050 | 0,004678 | 0,025487 |
| Local 10 | 0 | 0,042 | 0 | 0,019500 |
| Local 20 | 0,002 | 0,034 | 0,000578 | 0,015166 |

La mejora proviene del índice de vecinos y la ordenación; **no se reentrenaron los
embeddings de libros MF ni TF‑IDF** en esta fase. Vecinos solos obtuvo valores
mayores que la fusión en varios escenarios. Por obra, local 5 perdió un acierto
de Recall. El test ya se había observado en estudios previos y los usuarios
contribuyeron al aprendizaje de ítems; no se presenta como cold start estricto
o evidencia poblacional concluyente. [Tablas completas y riesgos](baseline_evaluacion_y_riesgos.md#65-ranking-activo-vecinos-y-rrf-con-selección-congelada).

## 11. Del experimento al servicio de recomendación

FastAPI carga una sola instancia del motor y sus artefactos en lifespan. El
Compose utiliza CPU y un worker para no duplicar memoria. `ranking_policy` en la
respuesta distingue la ordenación de `model_version: v2`, que identifica la base.

| Situación | Flujo utilizado |
|---|---|
| Cuenta local sin señal útil | Solicitud de intereses o ausencia de coincidencias explicada |
| Cuenta local con perfil insuficiente/pendiente | Contenido por géneros/títulos positivos |
| Cuenta local con perfil listo | MF con su vector adaptado + vecinos + contenido + popularidad, fusionados por RRF |
| Cuenta histórica vinculada | MF histórico y positivos de train; RRF con el propio vecino excluido |
| Ficha «Libros similares» | Coseno TF‑IDF; excluye obra semilla y una edición por obra conocida |
| Libros sin embedding MF | Ranking de contenido separado, no score colaborativo inventado |

Go resuelve identidad autenticada, correspondencias Goodreads y disponibilidad.
Los libros valorados/prestados y exposiciones recientes se excluyen según cada
flujo. El historial reciente de 500 exposiciones permite nuevas tandas, pero no
es un registro completo de impresiones. Los GET no encolan ajustes ni escriben
circulación. Los componentes `content_score`, `collaborative_score`, `neighbor_score`
y `popularity_score` son reales, de escalas distintas, no confianza calibrada.

El modelo no acepta una reserva ni entrega un libro: esas decisiones y sus
validaciones pertenecen al backend/personal. Cambiar stock no reentrena el modelo.
El reentrenamiento global con actividad local continúa como proceso futuro
controlado, diferente del fold-in automático ya implementado.

## 12. Artefactos, versiones y pruebas

| Ubicación | Contenido |
|---|---|
| `data/processed_v2/` | Capa auditada, procedencia y metadatos |
| `data/ml_v2/` | Particiones, mappings y resumen de preparación |
| `artifacts/v2/collaborative_mf/` | Checkpoint, config, mappings, curva, historial y métricas |
| `artifacts/v2/content_tfidf/` | Vectorizador, CSR, mapping, config y recursos |
| `artifacts/v2/hybrid/` | Calibraciones/experimentos min-max históricos |
| `artifacts/experiments/ranking_20261122/` | Índice de estudio, cohortes privadas, plan, selección y aceptación |
| `artifacts/v3/ranking/` | Cinco archivos promovidos: política, CSR de vecinos, IDF, popularidad y config |
| `data/reports_fold_in/`, `data/reports_ranking_20261122/` | Métricas agregadas y reportes separados por protocolo |
| PostgreSQL `local_fold_in_profiles` | Parámetros privados por usuario, revisiones, firmas y estado |

Los modelos/datasets grandes están fuera de Git. Los manifiestos
[V2](artefactos_v2.sha256) y [ranking](artefactos_ranking_v3.sha256) permiten
comprobar copias exactas; no descargan archivos, no conceden derechos de uso y
no certifican relevancia. La firma del perfil incluye código y bundle para
impedir reutilizar parámetros con un modelo incompatible.

La entrega RRF pasó 27 pruebas Python API/inferencia/fold-in/ranking, 48 frontend,
typecheck, lint, Go/vet e integración PostgreSQL con race detector. Se probaron
exclusiones, identidades de obra, señales cero, paridad offline/runtime, checksums,
publicación por revisión y bloqueo de promoción sin aceptación. El smoke real
comprobó perfiles históricos/locales, cuatro componentes y dos tandas sin repetición.
No se atribuye a estas pruebas una validación de usuarios reales, carga o equidad;
el caso de catálogo completo en una base desechable se omitió.

## 13. Reproducción y evidencias

El [README](../README.md) es el manual paso a paso; la [guía del experimento](mejora_metricas_ranking.md)
contiene construcción de vecinos, selección, prueba y promoción. El modo `legacy`
conserva la posibilidad de comparar contra las mezclas anteriores. No reconstruir
sobre los artefactos read-only de una instalación activa ni ajustar pesos con test.

Fuentes de este documento, disponibles en la instalación de investigación:

- `data/reports_v2/quality_summary.csv`, `preprocessing_recommendations.md`, `training_recommendations.md` y figuras.
- `data/reports_v2/v1_v2_training_comparison.csv` y `data/ml_v2/training_summary.json`.
- Configuración, `training_history.csv` y `metrics.json` del colaborativo V2.
- Configuración y `summary.json` del TF‑IDF; calibraciones/métricas híbridas históricas.
- `src/ml/fold_in_policy.json`, reportes de fold-in y política/plan/reportes del ranking nuevo.
- Código `src/data/`, `src/ml/`, rutas FastAPI y módulos de recomendación/personalización del backend.

Estas evidencias permiten reconstruir qué se hizo y qué se midió. La calidad
restante requiere nuevos holdouts, más relevantes por usuario, pruebas de cold
start, análisis por grupos y aceptación real, además de la mejora offline ya obtenida.
