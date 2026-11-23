# AlejandrIA — baseline, evaluación y riesgos

**Corte documental:** 22 de noviembre de 2026.

**Propósito:** base para el documento académico de baseline de IA, modelo, evaluación, análisis de errores y riesgos.

**Alcance:** resultados históricos V2, primer piloto de fold-in y experimento de vecinos/RRF con 500 usuarios de validación y otros 500 de test. La documentación consolida evidencia existente; esta actualización no ejecuta entrenamientos nuevos ni certifica calidad de producción.

**Estado vigente:** MF y TF‑IDF base **V2**, con política de ordenación
**`rrf_neighbors_v1_20261122`** desplegada. La sección **6.5** contiene la comparación
que justifica ese cambio. Las secciones 6.1–6.4 conservan los antecedentes y no
deben confundirse con el ranking activo. [Proceso de EDA y entrenamiento](documentacion_modelo.md).

## 1. Problema y unidades de análisis

El recomendador ordena lecturas potencialmente relevantes. La aplicación bibliotecaria añade identidad local, permisos, inventario y circulación. Se distinguen:

- **Obra:** lectura abstracta, identificada por `work_id`.
- **Edición/libro:** registro con `book_id`, ISBN, año, idioma y formato.
- **Ejemplar:** activo físico registrado en PostgreSQL.
- **Usuario histórico:** identificador seudonimizado de Goodreads.
- **Usuario local:** cuenta de AlejandrIA con credenciales y actividad propia.

Las métricas guardadas se calcularon principalmente **por edición**. Una edición distinta de una obra relevante puede contarse como fallo; varias ediciones de la misma obra pueden ocupar resultados diferentes. No se deben interpretar esos valores automáticamente como descubrimiento de obras nuevas.

## 2. Baselines implementados

### 2.1. Media global para predicción de estrellas

Referencia constante: predecir la media de ratings de **train** para cualquier usuario/libro. No utiliza validación ni prueba para calcular esa media.

La media registrada en V2 es `3.962159292450359`. Permite determinar si la factorización mejora la predicción de ratings, no si produce un mejor Top‑K.

### 2.2. Popularidad para ranking

Se cuenta el número de ratings explícitos de entrenamiento por libro y se ordenan candidatos por ese conteo. Se usan todos los ratings 1–5 para el conteo, no únicamente positivos. Algunos evaluadores aplican `log1p`, transformación que conserva el orden de popularidad.

```text
popularidad(libro) = número de filas de train asociadas al libro
```

No se utilizan `ratings_count` o `average_rating` globales de Goodreads como sustitutos de esta estadística. Un candidato sin observaciones de train tiene conteo cero. Los empates se resuelven de forma determinista por índice de libro en los evaluadores.

El baseline existe como **referencia offline de evaluación**. No es el fallback personal actualmente expuesto por el frontend: ese fallback utiliza contenido.

El RRF actual también utiliza popularidad como una señal con peso 0,10. La fila
«popularidad» de una tabla de resultados sigue siendo el ranking independiente,
no el rendimiento aislado de ese componente dentro de la fusión.

Implementación: [`src/ml/recommendation.py`](../src/ml/recommendation.py), [`evaluate_hybrid.py`](../src/ml/evaluate_hybrid.py), [`validate_full_catalog.py`](../src/ml/validate_full_catalog.py) y [`evaluate_fold_in.py`](../src/ml/evaluate_fold_in.py).

## 3. Métodos comparados y configuración

| Método | Información utilizada | Particularidad |
|---|---|---|
| Popularidad | Conteos exclusivamente de train | Referencia sencilla y fuerte ante concentración de lecturas |
| Factorización matricial | Ratings explícitos; embeddings y sesgos | Optimiza error de estrellas con MSE, no directamente ranking |
| Contenido | TF‑IDF y perfil de libros positivos | Similitud léxica; perfiles históricos solo con positivos de train |
| Híbrido histórico heredado | Contenido y colaborativo normalizados | Referencia 30 % contenido / 70 % colaborativo; recuperable con `legacy` |
| Fold-in colaborativo | Ratings locales y vectores de ítems congelados | Ajusta vector y sesgo del nuevo usuario |
| Híbrido local heredado | Fold-in más perfil TF‑IDF positivo | Referencia 90 % contenido / 10 % colaborativo; no es requisito del fold-in |
| Vecinos colaborativos | 42.324.053 pares positivos de train; coseno con IDF | 100 vecinos; se excluye al propio usuario histórico en evaluación/inferencia |
| Ranking RRF activo, experimental | MF/fold-in, vecinos, contenido y popularidad | Fusión de rangos con pesos 0,10 / 0,60 / 0,20 / 0,10 y constante 60 |

### 3.1. Modelo colaborativo V2

Configuración registrada en `artifacts/v2/collaborative_mf/config.json`:

- Semilla: **2026**.
- Usuarios entrenados: **688.730**; libros con embedding: **566.739**.
- Factores: **32**, más sesgos de usuario/libro y media global.
- Train: **59.798.829** ratings; batch size **65.536**.
- Adam: learning rate **0,005**, weight decay **0,00001**; MSE.
- Máximo **12 épocas**, patience configurada **3**, mejor época **10**.
- Se ejecutaron 12 épocas y la razón registrada de parada es `max_epochs_reached`, no una parada anticipada efectiva.
- Entrenamiento registrado en CUDA; la inferencia desplegada utiliza CPU.

Checkpoint, mappings, configuración, historial y métricas están en `artifacts/v2/collaborative_mf/`. El código de adaptación local no modifica ese checkpoint.

### 3.2. Contenido y combinaciones

TF‑IDF V2 representa **931.048 libros** con un vocabulario máximo de **80.000 términos**, uni/bigramas, normalización L2 y pesos float32. Utiliza título, descripción, autores, géneros temáticos e idioma. La procedencia del subconjunto y las estanterías de estado no se incorporan como señal temática en V2.

Los híbridos **heredados** aplican min-max y combinan scores:

```text
score_híbrido = peso_contenido * contenido_normalizado
             + (1 - peso_contenido) * colaborativo_normalizado
```

No es una probabilidad de satisfacción. Cambiar el universo de candidatos puede cambiar la normalización y el significado de la mezcla. Los **364.309 libros sin embedding** tienen un ranking de contenido separado; no se les inventa score colaborativo.

La política activa combina rangos mediante RRF, no esos scores min-max. Se
identifica por separado de `model_version: v2`, conserva los componentes reales
y no convierte los pesos en probabilidades. Contenido y vecinos sin señal positiva
aportan cero. El fallback por contenido y «Libros similares» no se sustituyeron
por esta política de ranking personal.

## 4. Preparación y separación de datos

Fuente de conteos: `data/ml_v2/training_summary.json`.

1. Se seleccionan ratings explícitos 1–5; el 0 se conserva en datos auditados como ausencia de valoración.
2. Para conflictos usuario–libro, la regla es última `date_added_utc`, después `date_updated_utc` e `interaction_id`. En esta ejecución no se eliminaron pares repetidos: las 62.178.947 filas explícitas ya eran únicas según la resolución aplicada.
3. Se aplica núcleo iterativo mínimo 5 interacciones por usuario y por ítem: quedan **61.176.289 filas**, tras seis iteraciones.
4. Por usuario se retiene la observación más reciente para test, la anterior para validación y las restantes para train.
5. Los mappings se construyen con train; se omiten 69 observaciones de validación y 213 de prueba con libros desconocidos en train.

| Partición final | Filas |
|---|---:|
| Train | 59.798.829 |
| Validación | 688.661 |
| Prueba | 688.517 |

**Límites del protocolo:** `date_added` es incorporación a Goodreads, no lectura. El núcleo se calcula antes del split y conoce actividad futura al decidir elegibilidad. Se evalúa una población filtrada, no todos los lectores ni cold start estricto. La construcción de TF‑IDF con metadatos del catálogo completo es un enfoque transductivo de ítems; no modela la aparición histórica de cada libro.

## 5. Métricas e interpretación

Se considera relevante un rating retenido **≥4**. Los evaluadores actuales seleccionan un objetivo positivo por usuario; los candidatos muestreados no observados no son rechazos demostrados.

```text
Precision@K = relevantes recuperados entre K / K
Recall@K    = relevantes recuperados / relevantes reservados
```

NDCG@K mide el orden: premia ubicar relevantes al principio y normaliza contra el orden ideal. Con el único objetivo binario utilizado aquí:

```text
NDCG@K = 1 / log2(posición + 1), si posición ≤ K; en otro caso 0
```

| Posición del objetivo | NDCG@10 |
|---:|---:|
| 1 | 1,000 |
| 2 | 0,631 |
| 5 | 0,387 |
| 10 | 0,289 |
| Fuera del Top‑10 | 0 |

Con un objetivo, Recall es 0 o 1 por caso; su media es la tasa de recuperación de ese objetivo. Precision@10 tiene un máximo de 0,1 por caso. Un fallo no demuestra que los otros diez libros sean malos: la relevancia observada es incompleta. MRR, utilizado también en el piloto, premia el inverso del rango y permite observar objetivos fuera del Top‑10.

## 6. Resultados registrados: separar protocolos y versiones

Todos los valores siguientes están en escala **0–1**. No se comparan directamente experimentos con candidatos, muestras o pesos diferentes.

### 6.1. Predicción de ratings — validación V2

Fuente: `artifacts/v2/collaborative_mf/metrics.json`.

| Método | MAE | RMSE |
|---|---:|---:|
| Media global de train | 0,748260 | 0,968903 |
| Factorización matricial | 0,720714 | 0,911169 |

La factorización mejora el error de estrellas en esta validación. Eso no prueba mejor recuperación Top‑K. El historial registra aumento de MSE de validación después de la mejor época.

### 6.2. Ranking histórico: test con candidatos muestreados

Fuente: `artifacts/v2/hybrid/metrics.csv`; configuración de 5.000 usuarios y hasta 1.000 candidatos no observados más el objetivo, K=10.

| Método | Precision@10 | Recall@10 | NDCG@10 |
|---|---:|---:|---:|
| Popularidad | 0,04590 | 0,45900 | 0,319098 |
| Colaborativo | 0,02400 | 0,24000 | 0,143767 |
| Contenido | 0,02220 | 0,22200 | 0,137508 |
| Híbrido **50/50** histórico | 0,03410 | 0,34100 | 0,213751 |

Popularidad supera a los modelos en este protocolo. El híbrido supera a sus componentes individuales, pero no al baseline. Estos resultados corresponden a **50/50**, no al 30/70 heredado ni al RRF activo.

### 6.3. Calibración histórica heredada: validación sobre catálogo completo

Fuente: `artifacts/v2/hybrid/validation_catalog_universes.csv`; muestra de 100 usuarios, catálogo colaborativo elegible, K=10.

| Método | Precision@10 | Recall@10 | NDCG@10 |
|---|---:|---:|---:|
| Popularidad | 0,004 | 0,04 | 0,024923 |
| Colaborativo | 0,001 | 0,01 | 0,010000 |
| Contenido | 0,003 | 0,03 | 0,019464 |
| Híbrido **30 % contenido / 70 % colaborativo** | 0,003 | 0,03 | 0,020178 |

Se seleccionó 0,30 como peso de contenido usando validación. El universo colaborativo representa el 60,87 % del catálogo TF‑IDF. Contenido evaluado sobre su catálogo completo tuvo Recall@10=0,03 y NDCG@10=0,018155; ese universo no es idéntico al de la tabla.

**Ese paquete histórico de 100 usuarios no documentaba un test equivalente para el peso 0,30.** El CSV antiguo sí tiene test de catálogo completo con 100 usuarios y peso 0,50: popularidad P@10=0,005, R@10=0,05, NDCG=0,026186 y los otros tres métodos en cero. No se deben atribuir esos ceros al 30/70 como si fuese el mismo experimento. La sección 6.5 incorpora posteriormente el 30/70 como control, con una cohorte nueva de 500 casos.

El campo heredado `test_used` de la configuración refleja evaluaciones anteriores; `test_used_for_selection=false` documenta la selección numérica en validación. El test ya fue inspeccionado durante el desarrollo: no debe convertirse en un objetivo de ajuste repetitivo. Una mejora posterior requiere un protocolo congelado y, preferiblemente, un nuevo holdout final.

### 6.4. Primer piloto de fold-in local con mezcla min-max

Fuentes: `src/ml/fold_in_policy.json`, `data/reports_fold_in/metrics.csv` y `evaluation.json`.

Se simulan usuarios locales con sus últimas 5/10/20 valoraciones de train; se evalúa un objetivo positivo de validación o test sobre todo el catálogo colaborativo menos el soporte. Los ítems están congelados. Se probaron regularizaciones 0,01/0,1/1/10/100 y pesos de contenido 0/0,1/0,3/0,5/0,7/0,9/1.

La selección de una mezcla híbrida verdadera se limitó a pesos interiores. Usó medias entre tamaños de soporte de NDCG, Recall y MRR, solo en validación. Eligió **lambda=0,01 y 90 % contenido / 10 % colaborativo**. Esa media no equivale a agrupar todas las personas: los escenarios tienen diferente número de casos elegibles.

| Validación: configuración resumida | NDCG@10 medio | Recall@10 medio |
|---|---:|---:|
| Local 30/70 con lambda 0,01 | 0,008284 | 0,015545 |
| Local 90/10 con lambda 0,01 | 0,012840 | 0,027740 |
| Contenido solo | 0,012840 | 0,027740 |

90/10 prácticamente igualó a contenido en Top‑10. **No es una consecuencia necesaria del fold-in ni evidencia de superioridad del híbrido.** La mezcla histórica 30/70 se conserva como una referencia que debe compararse bajo el mismo protocolo local.

Resultados de test, sin retocar parámetros después de observarlos:

| Soporte | Casos | Método | Precision@10 | Recall@10 | NDCG@10 |
|---:|---:|---|---:|---:|---:|
| 5 | 87 | Popularidad | 0,001149 | 0,011494 | 0,004094 |
| 5 | 87 | Fold-in colaborativo | 0,004598 | 0,045977 | 0,033701 |
| 5 | 87 | Híbrido local 90/10 | 0 | 0 | 0 |
| 10 | 77 | Popularidad | 0,003896 | 0,038961 | 0,012134 |
| 10 | 77 | Fold-in colaborativo | 0,003896 | 0,038961 | 0,016574 |
| 10 | 77 | Híbrido local 90/10 | 0 | 0 | 0 |
| 20 | 64 | Popularidad | 0,003125 | 0,031250 | 0,013378 |
| 20 | 64 | Fold-in colaborativo | 0 | 0 | 0 |
| 20 | 64 | Híbrido local 90/10 | 0 | 0 | 0 |

Contenido solo también obtuvo cero Top‑10 en estos escenarios de test. Se solicitaron 100 usuarios por split; se omiten casos sin soporte suficiente o sin positivos. Los usuarios históricos contribuyeron al aprendizaje de ítems: **no es una evaluación estricta de personas completamente nuevas**.

**Conclusión de este primer piloto:** el ajuste local funciona, pero el híbrido 90/10 no demostró mejora de relevancia. Los ceros se conservan como evidencia, no se reemplazan con resultados de otro protocolo. `ready` significa perfil calculado y compatible, no calidad validada. La mejora posterior de la sección 6.5 mantiene el ajuste ridge y añade otra señal colaborativa y otra ordenación.

### 6.5. Ranking activo: vecinos y RRF con selección congelada

Fuentes: `data/reports_ranking_20261122/{validation_metrics,test_metrics,test_paired_comparisons}.csv`,
los reportes JSON y `artifacts/experiments/ranking_20261122/run/{plan,selection,acceptance}.json`.
La política promovida está en `artifacts/v3/ranking/policy.json`.

#### Protocolo y diagnóstico

- 500 usuarios de validación (semilla 20261122) y otros 500 de test (20261123), **disjuntos**.
- Elegibilidad decidida con train: al menos 20 ratings y un positivo entre los últimos cinco. Los mismos usuarios se usan en los cuatro escenarios: histórico completo y soportes locales 5/10/20.
- Objetivo positivo de la partición correspondiente; 566.739 candidatos potenciales con embedding, excluyendo el soporte conocido de cada modo. Todos los objetivos por edición fueron elegibles.
- Se comprueba que el objetivo no esté en train/soporte y que las fechas del soporte no sean posteriores al objetivo.
- Se comparan popularidad, MF, contenido, híbrido heredado, vecinos solos y seis fusiones RRF predefinidas. La selección entre híbridos se congela por NDCG@10 por edición, después Recall y MRR, solo con validación.
- Los vecinos usan exclusivamente **42.324.053 pares positivos de train**. Se excluye al propio usuario histórico; una cuenta local nueva no pertenece al índice histórico.
- Se reportan métricas @1/5/10/50/100 por edición y obra. Si no hay score positivo de contenido/vecinos, el objetivo se cuenta como no recuperado, no se elimina de la muestra.

El diagnóstico no encontró objetivos ausentes por edición. En local 5 de validación,
el Top‑10 de contenido tuvo mediana de 24 ratings train por libro frente a 915,5
del objetivo. Esto es evidencia descriptiva de la ordenación, no una demostración
causal de por qué falla. Vecinos dejó sin score positivo entre 55–60 % de objetivos
de validación: aporta señal útil pero no cubre todos los casos.

#### Configuración seleccionada

```text
score_RRF(libro) = suma_s peso_s / (60 + rango_s(libro))
```

| Señal | Peso sobre rangos |
|---|---:|
| MF histórico o vector local adaptado por fold-in | 0,10 |
| Vecinos colaborativos | 0,60 |
| Contenido | 0,20 |
| Popularidad de train | 0,10 |

Estos porcentajes **no son** el 30/70 o el 90/10 min-max con otros nombres. Son una
fusión de cuatro señales cuya escala de scores es distinta. La misma política
ganó entre los híbridos en los cuatro modos. Los vectores base MF, el TF‑IDF y los
pesos heredados no se reentrenaron/cambiaron para obtener estos resultados.

#### Test por edición: 500 casos por escenario

| Modo | Método | Precision@10 | Recall@10 | NDCG@10 |
|---|---|---:|---:|---:|
| Histórico | Híbrido heredado 30/70 | 0,0010 | 0,010 | 0,005226 |
| Histórico | Popularidad | 0,0014 | 0,014 | 0,007117 |
| Histórico | Vecinos solos | 0,0042 | 0,042 | 0,024137 |
| Histórico | RRF activo | 0,0038 | 0,038 | 0,018741 |
| Local 5 | Híbrido heredado 90/10 | 0,0012 | 0,012 | 0,004678 |
| Local 5 | Popularidad | 0,0010 | 0,010 | 0,004017 |
| Local 5 | Vecinos solos | 0,0052 | 0,052 | 0,027899 |
| Local 5 | RRF activo | 0,0050 | 0,050 | 0,025487 |
| Local 10 | Híbrido heredado 90/10 | 0 | 0 | 0 |
| Local 10 | Popularidad | 0,0012 | 0,012 | 0,004619 |
| Local 10 | Vecinos solos | 0,0048 | 0,048 | 0,024792 |
| Local 10 | RRF activo | 0,0042 | 0,042 | 0,019500 |
| Local 20 | Híbrido heredado 90/10 | 0,0002 | 0,002 | 0,000578 |
| Local 20 | Popularidad | 0,0012 | 0,012 | 0,004819 |
| Local 20 | Vecinos solos | 0,0048 | 0,048 | 0,023302 |
| Local 20 | RRF activo | 0,0034 | 0,034 | 0,015166 |

Hay mejoras por edición sobre la aplicación anterior y popularidad en los cuatro
escenarios. Por ejemplo, local 5 pasa de 6 a 25 objetivos recuperados sobre 500.
**Vecinos solos supera a RRF en varios escenarios:** no se presenta la fusión
como el mejor método posible ni se atribuye la mejora al vector MF por sí solo.

#### Incertidumbre y criterio de promoción

Se exigieron al menos 500 casos y límite inferior positivo del IC bootstrap pareado
95 % de la diferencia de NDCG@10 contra **ambos controles en los cuatro modos**.
No bastaba elegir una métrica favorable después de observar test.

| Modo | Delta vs híbrido heredado | IC95 % | Delta vs popularidad | IC95 % |
|---|---:|---|---:|---|
| Histórico | 0,013515 | [0,004114; 0,023853] | 0,011624 | [0,001767; 0,022136] |
| Local 5 | 0,020809 | [0,012216; 0,030251] | 0,021470 | [0,011138; 0,032340] |
| Local 10 | 0,019500 | [0,010990; 0,028383] | 0,014881 | [0,005657; 0,024060] |
| Local 20 | 0,014588 | [0,008238; 0,022455] | 0,010346 | [0,002500; 0,019047] |

La política cumplió ese criterio y se promovió versionada. Son intervalos
descriptivos de la muestra, no garantías de mejora para cada lector ni de calidad
en una población distinta.

#### Test por obra: población diferente y mejora no uniforme

Se agrupan ediciones por work_id con máximo score y se excluyen obras ya conocidas.
Los objetivos cuya obra ya era conocida no forman parte de esta métrica. Se
preservan IDs de texto y obras desconocidas no se fusionan por título.

| Modo | Casos | Recall heredado | Recall RRF | NDCG heredado | NDCG RRF |
|---|---:|---:|---:|---:|---:|
| Histórico | 495 | 0,020202 | 0,042424 | 0,010021 | 0,022099 |
| Local 5 | 498 | 0,058233 | 0,056225 | 0,027430 | 0,027616 |
| Local 10 | 497 | 0,036217 | 0,048290 | 0,018361 | 0,023265 |
| Local 20 | 497 | 0,028169 | 0,042254 | 0,012580 | 0,019430 |

En local 5 disminuye Recall por obra —29 a 28 objetivos— aunque NDCG cambia
ligeramente a favor. No es correcto afirmar mejora general de descubrimiento de
obras ni comparar estos denominadores con 500 ediciones sin aclaración.

#### Límites y conclusión vigente

El archivo test fue observado en experimentos anteriores; cohorte nueva no es
dataset virgen. Los usuarios históricos participaron en el aprendizaje de ítems,
por lo que no se evalúa cold start estricto. La cohorte exige historial suficiente,
hay un solo objetivo y relevancia incompleta. El Recall absoluto sigue siendo
modesto. No se calculó aceptación online, equidad ni capacidad bajo carga.

**Conclusión actual:** se comprobó una mejora de ranking por edición en este
experimento congelado y se desplegó RRF como política experimental. El fold-in
sigue adaptando vector/sesgo y aporta la señal MF local; la nueva evidencia fuerte
proviene del colaborativo de vecinos. Se necesita continuar evaluando relevancia
por obra, usuarios nuevos y comparación con vecinos solos.

## 7. Evaluación funcional y operacional

Hay evidencias distintas de las métricas offline:

- Autenticación y roles, FK/restricciones, transacciones y concurrencia sobre PostgreSQL.
- Recorrido lector → solicitud/reserva → bibliotecario → entrega/devolución, con máximo dos préstamos, 30 días, una renovación y recogida en 72 horas.
- Integración Nginx → Go → FastAPI con disponibilidad local y errores controlados.
- Nuevas tandas sin repetición inmediata; historial de exposición limitado a 500 libros por cuenta.
- Simulaciones históricas identificadas y separadas de las cuentas locales.
- Fold-in: cinco ratings compatibles produjeron 32 factores, una modificación cambió vector/hash y la eliminación por debajo del mínimo restauró contenido. La firma global no cambió.
- Pruebas de revisiones, leases, reintentos, modelo incompatible y ausencia de vectores privados en respuestas públicas.

La primera entrega fold-in pasó 47 pruebas frontend y 20 del subconjunto Python.
La entrega de ranking RRF pasó **48 pruebas frontend y 27 Python** de API,
inferencia, fold-in y ranking, además de Go/vet/integración con race detector.
Las cuentas históricas y una local devolvieron política versionada, cuatro
componentes reales y nuevas tandas sin repetición. No significa que toda prueba
imaginable o una prueba visual automatizada de navegador se haya ejecutado; la
integración que necesita catálogo completo en base desechable se omitió.

Los registros de circulación generados para la demostración prueban transiciones y pantallas. **No son un estudio de usuarios ni una medida de aceptación real.**

### 7.1. Circulación y aceptación: qué medir y qué falta

| Indicador | Definición propuesta | Estado |
|---|---|---|
| Solicitudes entregadas | Entregadas / solicitudes elegibles, en periodo definido | Estados consultables; sin informe longitudinal de uso real |
| Atención de reservas | Recogidas / reservas asignadas, distinguiendo canceladas/expiradas | Persistencia disponible; no estimada como efectividad real |
| Espera | Tiempo de creación a asignación/recogida, por disponibilidad | Fechas disponibles; no se reporta una media no calculada |
| Aceptación de recomendaciones | Impresiones con clic, reserva o solicitud atribuida dentro de una ventana / impresiones válidas | Pendiente de instrumentación completa y protocolo |

Aceptar una **reserva** como bibliotecario no equivale a aceptar una **recomendación**. La tabla de exposiciones actual conserva una ventana con UPSERT por usuario/libro, no todos los eventos de impresión. El GET inicial tampoco registra exposición completa. Los eventos `recommendation_click` no bastan por sí solos para construir un denominador fiable o atribuir causalidad.

Se necesita un ID de inferencia/impresión, versión/firma, método/pesos, fecha y atribución de eventos. La versión aparece en respuestas y perfiles fold-in, pero **no existe una auditoría completa e inmutable de cada inferencia entregada**.

## 8. Análisis de errores y casos límite

| Caso observado o comprobado | Explicación / respuesta actual | Mejora pendiente |
|---|---|---|
| Muchas ediciones del mismo Harry Potter | TF‑IDF encuentra descripciones casi idénticas; similares ahora excluye obra semilla y agrupa por work_id | Diversidad entre sagas/autores; guías/colecciones pueden tener otros work_id |
| Ratings faltantes o 0 | Ausencia de calificación, no rechazo | Evaluación de señales implícitas separada |
| Perfil sin intereses ni positivos | Se pide configurar intereses | Evaluar cold start real y onboarding |
| Cinco ratings, solo cuatro embeddings | Contenido; el mínimo cuenta compatibilidad, no filas totales | Mejor cobertura y política sustentada en evaluación |
| Ratings bajos | Ajustan fold-in si es elegible; el fallback textual no aprende aversión a temas | Analizar señales negativas y estabilidad |
| Libro local sin mapping o sin embedding | No se inventa representación colaborativa | Reconstrucción/versionado de modelos con nuevos ítems |
| Resultado sin ejemplares disponibles | Se informa disponibilidad de SQL; el ranking no se optimiza exclusivamente sobre stock | Evaluar candidatos locales elegibles sin filtrar solo Top‑K |
| Modelo caído o cargando | Error controlado en recomendaciones; catálogo/circulación continúan | Medir disponibilidad, latencia y recuperación bajo carga |
| Rating cambia durante el ajuste | Revisión/token impiden publicar un vector obsoleto | Pruebas de carga y observabilidad operacional |

## 9. Matriz de riesgos y supervisión humana

| Riesgo | Evidencia / impacto | Control existente | Acción pendiente |
|---|---|---|---|
| Privacidad y reidentificación | Historial de lectura y reseñas pueden revelar gustos sensibles; seudonimización no elimina riesgo | Reportes agregados, separación de cuentas, respuestas sin vector privado | Retención/borrado, control de acceso a backups y evaluación formal de privacidad |
| Uso de datos y derechos | El proveedor limita el dataset a investigación académica sin redistribución ni uso comercial | Datos y modelos grandes fuera de Git | Verificar condiciones antes de publicar un servicio o compartir derivados |
| Sesgo de popularidad y selección | Baseline fuerte; núcleo elimina cola larga y usuarios de poca actividad | Reporte explícito de cohortes/cobertura | Métricas por actividad, idioma, género y popularidad; políticas de exposición |
| Fuga temporal/transductiva | Núcleo previo al split, metadatos globales y fecha añadida | Estadísticas de popularidad solo con train; selección numérica en validación | Protocolo por cortes históricos y usuarios/ítems retenidos completos |
| Sobreajuste al proceso experimental | Test ya inspeccionado, muestra pequeña y diferencias mínimas | Pesos y resultados diferenciados por protocolo | Congelar plan, aumentar muestras, intervalos y nuevo holdout final |
| Calidad y generalización | El 90/10 heredado falló; RRF mejora por edición pero conserva Recall absoluto bajo y no domina a vecinos solos | Comparación congelada con dos controles, intervalos y política versionada experimental | Holdout nuevo, mayor cobertura de usuarios y selección entre alternativas sin ajustar a test |
| Objetivo por edición frente a obra | RRF mejora por edición; local 5 baja un acierto por obra | Métricas separadas y denominadores explícitos | Evaluación de descubrimiento/diversidad con relevancia por obra y usuarios reales |
| Dependencia de vecinos | Requiere coincidencias con preferencias históricas; puede reforzar gustos mayoritarios | IDF, normalización y exclusión del propio vecino | Medir cobertura, cola larga, grupos e idiomas; no inferir identidad de personas por cercanía |
| Credenciales y sesiones | JWT de una hora; no hay refresh ni recuperación; secretos de demostración no son producción | bcrypt, autorización y estado leídos desde SQL, configuración por entorno | HTTPS, rotación de credenciales, rate limiting, revocación y recuperación |
| Consistencia de circulación | Entrega doble, cola injusta o disponibilidad obsoleta | Locks, transacciones, índices únicos y auditoría; GET no escribe | Supervisión de expiraciones, alertas y pruebas de carga |
| Trazabilidad insuficiente de inferencias | `model_version` y `ranking_policy` en respuesta/perfil, no historial completo de eventos de inferencia | Hashes de artefactos/ratings, plan congelado, revisiones y exposiciones recientes | Registro versionado de inferencias/impresiones y atribución |
| Contaminación por datos de prueba | Cuentas de prueba y actividad generada pueden parecer uso real | Vínculos históricos marcados; procedimientos explícitos | Marcar origen de eventos/cuentas y excluirlos de métricas/reentrenamiento real |
| Explicabilidad limitada | Factores latentes no son géneros interpretables; score no es confianza | Etiquetas de método/origen y metadatos | Explicaciones por señal y validación de comprensión con lectores |
| Reproducibilidad/operación | Artefactos no están en Git; Conda tiene mínimos, no lock exacto; arranque pesado | Docker con versiones, mounts read-only, migraciones y manifiesto SHA‑256 | Registro de artefactos autorizado, imágenes por digest, CI y restore ensayado |
| Compatibilidad de ensamblado | MF V2, índice de vecinos y política pueden mezclarse incorrectamente | Checksums, dimensiones, firmas en perfiles y promoción condicionada a aceptación | Distribuir paquetes coherentes y ensayar rollback; conservar soporte privado para elegibilidad |

El personal decide entregas, devoluciones y condiciones de ejemplares; el administrador gestiona permisos. La IA propone lecturas, no aprueba circulación ni certifica stock. La supervisión debe revisar resultados repetitivos/inadecuados y separar fallos de negocio de fallos de ranking.

## 10. Lectura de los puntos de la entrega

| Punto | Evidencia actual | Límite que debe declararse |
|---|---|---|
| 7. Baseline | Media global y popularidad; vecinos solos como comparador fuerte | Reportar cuándo cada baseline supera a una propuesta |
| 8. Modelo | MF/TF‑IDF V2, fold-in e índice de vecinos con política RRF promovida | Mejora piloto no equivale a modelo final validado para producción |
| 12. Integración | Cuatro servicios, versión en respuesta, perfiles con firma | Auditoría por inferencia/impresión aún parcial |
| 13. Testing | Unitarias, API, PostgreSQL, concurrencia y smoke real | No equivale a aceptación con usuarios independientes o carga medida |
| 14. DevOps | Git, contenedores, variables, migraciones explícitas | CI de producción y publicación de artefactos no se presumen completas |
| 15. Evaluación | Precision/Recall/NDCG por edición/obra, 500+500 disjuntos e intervalos; 30/70 como control nuevo | Falta aceptación real, cold start estricto y un holdout completamente nuevo |
| 16. Riesgos | Matriz y controles identificados | Acciones pendientes no se presentan como implementadas |

## 11. Trabajo realizado y siguientes validaciones

La sección 6.5 ya implementa plan congelado, cohortes disjuntas, soportes sobre
las mismas personas, edición/obra, cortes ampliados y comparación pareada. Sus
resultados no deben presentarse como tareas todavía inexistentes.

Para continuar:

1. Reservar un nuevo holdout antes de nuevas decisiones; para cold start estricto, retener usuarios completos fuera del entrenamiento de ítems.
2. Incorporar varios positivos retenidos, cohortes más amplias y análisis por idioma, actividad, popularidad y tipo de lectura.
3. Elegir criterios de descubrimiento por obra y diversidad antes de ajustar; una mejora por edición no los garantiza.
4. Comparar RRF con vecinos solos y pérdidas de ranking frente a MSE usando validación. La fusión no es superior por llamarse híbrida.
5. Revisar la política mínima de soporte, estabilidad y cobertura de ratings compatibles sin asumir que más filas siempre ayudan.
6. Instrumentar impresiones/aceptación, separar datos sintéticos y ejecutar estudios de usuarios/carga antes de generalizar.

## 12. Reproducción y fuentes

- [Manual de replicación](../README.md): instalación y generación de artefactos.
- [Dataset](dataset_goodreads.md): procedencia, semántica, transformaciones y derechos.
- [Documentación del modelo](documentacion_modelo.md): EDA, decisiones de preparación, entrenamiento, artefactos y servicio.
- [Experimento de mejora](mejora_metricas_ranking.md): comandos, plan de ranking y evidencias de promoción.
- [Fold-in local](backend/fold_in_local.md): cola, API privada, política y resultados.
- [Similares por obra](backend/similares_por_obra.md): caso de reediciones y alcance.
- [Contrato funcional](backend/api.md) y [auditoría postimportación](backend/validacion_post_importacion.md).

Los JSON/CSV de métricas citados son salidas locales ignoradas por Git. Para auditar la entrega deben conservarse junto con la revisión de código y los artefactos autorizados; las tablas de este documento transcriben sus valores, no reemplazan su procedencia.
