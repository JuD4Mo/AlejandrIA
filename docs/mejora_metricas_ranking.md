# Mejora de ranking: vecinos colaborativos y RRF — 2026-11-22

## Resultado y alcance

Se comparó el recomendador existente contra un índice de vecinos entrenado solo
con ratings positivos de train y una fusión por rangos. La selección se congeló
en validación antes de evaluar test. Se preservan checkpoint MF V2, TF-IDF, datos
raw/procesados, pesos heredados y reportes anteriores.

El cambio mejora las métricas **por edición** frente al ranking activo anterior y
popularidad en la muestra de prueba. No establece calidad de producción ni una
mejora uniforme por obra. El índice de vecinos solo es un baseline nuevo fuerte:
en varios escenarios obtiene mejores valores que la fusión seleccionada.

## Protocolo reproducible

- Train: 59.798.829 ratings; índice construido con **42.324.053 pares positivos**
  (rating ≥4). Nunca utiliza valid/test para vecinos, IDF o popularidad.
- Cohorte de validación: 500 usuarios con ≥20 ratings train y positivo entre sus
  últimos cinco. Semilla 20261122. Objetivo positivo de `valid.parquet`.
- Cohorte de prueba: otros 500 usuarios, disjuntos de la cohorte anterior; semilla
  20261123. Solo se abre `test.parquet` en la segunda ejecución.
- Mismos 500 usuarios por cohorte para modos histórico y local 5/10/20; así el
  cambio de tamaño de soporte no cambia simultáneamente las personas evaluadas.
- Perfil histórico: todo train del usuario y su embedding MF existente. Local:
  últimas 5/10/20 observaciones train, adaptadas con ridge lambda 0,01 existente.
- Catálogo completo de 566.739 ítems con embedding; exclusión del historial
  observado de cada modo. Todos los objetivos fueron elegibles; se rechaza fuga
  objetivo-soporte y fechas posteriores al objetivo.
- Métricas @1/5/10/50/100 por edición y obra. Por obra se excluyen obras conocidas,
  se usa máximo score de sus ediciones y se informa otra cantidad de casos.
- Ceros de contenido/vecinos no reciben crédito por un desempate arbitrario: sin
  señal el rango es infinito, Recall/NDCG/MRR cero; no se elimina el caso.
- No se publican IDs ni historiales individuales en reportes. Las cohortes quedan
  en artefactos privados ignorados por Git.

Límites: el archivo test ya había sido inspeccionado en estudios anteriores;
semilla/cohorte nueva no equivalen a datos vírgenes. Los usuarios históricos
contribuyeron al entrenamiento de ítems: no es cold start estricto. Hay un solo
objetivo y relevancia incompleta. Son cohortes con historial suficiente, no toda
la población local ni todos los libros posibles.

## Nuevo colaborativo y fusión

`src/ml/neighborhood.py` construye una CSR usuario–ítem positiva, pondera ítems
por `log((usuarios+1)/(usuarios_positivos_del_ítem+1))+1` y normaliza usuarios L2.
La consulta calcula coseno con el soporte positivo, selecciona 100 vecinos y
agrega sus preferencias con similitud al cuadrado. En evaluación e inferencia
histórica se excluye explícitamente al propio usuario. Una cuenta local nueva
no pertenece a esa matriz. No se materializa una matriz densa usuario–usuario.

Se compararon popularidad, MF, contenido, híbridos existentes (30/70 histórico;
90/10 local), vecinos y seis políticas híbridas predefinidas. Las políticas usan
Reciprocal Rank Fusion con constante 60:

```text
score = suma_s (peso_s / (60 + rango_s))
```

Contenido y vecinos sin señal positiva aportan cero. Los pesos son sobre
**rangos**, no probabilidades, estrellas ni la anterior combinación min-max.
Se eligió por NDCG@10 por edición, después Recall y MRR, exclusivamente en
validación. La misma política ganó entre los híbridos en los cuatro modos:

| Señal | Peso RRF |
|---|---:|
| MF / vector del usuario (fold-in en cuentas locales) | 0,10 |
| Vecinos colaborativos | 0,60 |
| Contenido TF-IDF | 0,20 |
| Popularidad de train | 0,10 |

Identificador: **`rrf_neighbors_v1_20261122`**. No se modificó `content_weight`
en la configuración histórica ni en la política ridge heredada; el ranking nuevo
es una capa identificada separadamente. El fit sigue considerando ratings bajos.
La mejora no se atribuye a haber mejorado mágicamente el vector MF: la señal de
vecinos es el componente nuevo que más aporta en este experimento.

## Resultados de test por edición — 500 casos por modo

| Modo | Método | Precision@10 | Recall@10 | NDCG@10 |
|---|---|---:|---:|---:|
| Histórico | Híbrido anterior | 0,0010 | 0,010 | 0,005226 |
| Histórico | Popularidad | 0,0014 | 0,014 | 0,007117 |
| Histórico | Vecinos solos | 0,0042 | 0,042 | 0,024137 |
| Histórico | Nueva fusión RRF | 0,0038 | 0,038 | 0,018741 |
| Local 5 | Híbrido anterior | 0,0012 | 0,012 | 0,004678 |
| Local 5 | Popularidad | 0,0010 | 0,010 | 0,004017 |
| Local 5 | Vecinos solos | 0,0052 | 0,052 | 0,027899 |
| Local 5 | Nueva fusión RRF | 0,0050 | 0,050 | 0,025487 |
| Local 10 | Híbrido anterior | 0 | 0 | 0 |
| Local 10 | Popularidad | 0,0012 | 0,012 | 0,004619 |
| Local 10 | Vecinos solos | 0,0048 | 0,048 | 0,024792 |
| Local 10 | Nueva fusión RRF | 0,0042 | 0,042 | 0,019500 |
| Local 20 | Híbrido anterior | 0,0002 | 0,002 | 0,000578 |
| Local 20 | Popularidad | 0,0012 | 0,012 | 0,004819 |
| Local 20 | Vecinos solos | 0,0048 | 0,048 | 0,023302 |
| Local 20 | Nueva fusión RRF | 0,0034 | 0,034 | 0,015166 |

La promoción exigía ≥500 casos y límite inferior del intervalo bootstrap pareado
95 % de la diferencia NDCG@10 **positivo contra ambos controles en los cuatro
modos**, no simplemente mejorar un promedio elegido después de test.

| Modo | Delta NDCG vs anterior | IC95 % | Delta vs popularidad | IC95 % |
|---|---:|---|---:|---|
| Histórico | 0,013515 | [0,004114; 0,023853] | 0,011624 | [0,001767; 0,022136] |
| Local 5 | 0,020809 | [0,012216; 0,030251] | 0,021470 | [0,011138; 0,032340] |
| Local 10 | 0,019500 | [0,010990; 0,028383] | 0,014881 | [0,005657; 0,024060] |
| Local 20 | 0,014588 | [0,008238; 0,022455] | 0,010346 | [0,002500; 0,019047] |

Son intervalos descriptivos del piloto; no una garantía poblacional ni un nuevo
test intacto. Se mantuvieron parámetros después de observar prueba.

## Por obra y diagnóstico

En local 5 hay 498 casos elegibles por obra: Recall@10 anterior 0,058233 frente
a 0,056225 nuevo, y NDCG 0,027430 frente a 0,027616. Por tanto, **no mejoraron todas
las métricas por obra**. Histórico tuvo 495 casos; local 10/20, 497. Comparar obras
con ediciones sin informar sus poblaciones sería engañoso.

En validación todos los objetivos eran elegibles. Para local 5, el Top‑10 de
contenido tenía mediana de apenas 24 ratings train por libro, frente a 915,5 del
objetivo. El MF histórico también recuperó pocos objetivos: cambiar el volumen
global no era la única cuestión. Vecinos depende de coincidencias: entre 55–60 %
de objetivos de validación no recibió score positivo de este componente. La
popularidad y las otras señales permiten ordenar esos casos, pero no son prueba
de gusto individual.

## Comandos y trazabilidad

Desde raíz, con el entorno de investigación y salidas nuevas:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
python src/ml/neighborhood.py --output-dir artifacts/experiments/ranking_20261122/neighborhood
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
python src/ml/ranking_experiment.py --phase validation \
  --run-dir artifacts/experiments/ranking_20261122/run \
  --report-dir data/reports_ranking_20261122 \
  --neighborhood-dir artifacts/experiments/ranking_20261122/neighborhood \
  --users 500 --seed 20261122 --workers 2
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
python src/ml/ranking_experiment.py --phase test \
  --run-dir artifacts/experiments/ranking_20261122/run \
  --report-dir data/reports_ranking_20261122 \
  --neighborhood-dir artifacts/experiments/ranking_20261122/neighborhood \
  --users 500 --seed 20261122 --workers 2
PYTHONPATH=src python -m ml.promote_ranking \
  --run-dir artifacts/experiments/ranking_20261122/run \
  --neighborhood-dir artifacts/experiments/ranking_20261122/neighborhood \
  --destination artifacts/v3/ranking
```

Los destinos existentes no se sobrescriben. La selección guarda un hash del plan,
datos y código; test rechaza cambios y una segunda ejecución sobre su mismo reporte.
Tiempo medido: índice ~16 s, validación ~873 s, test ~819 s. Reportes agregados en
`data/reports_ranking_20261122/`; planes/cohortes/aceptación en el directorio de
experimento. Los índices y artefactos siguen fuera de Git.

## Inferencia, fold-in y rollback

`RECOMMENDER_RANKING_POLICY=rrf_neighbors_v1` activa los cinco archivos de
`artifacts/v3/ranking/`; `legacy` recupera el ranking anterior. Compose lo controla
con `RANKING_POLICY`. El MF continúa en V2 y la respuesta añade `ranking_policy`
para identificar la ordenación nueva, más `neighbor_score` / `popularity_score`.
Esos componentes también se validan en Go y se muestra un aviso en Inicio.

Los perfiles fold-in guardan ahora el soporte completo de IDs valorados, además
de positivos, para reproducir la elegibilidad del RRF. Es privado; no se expone
al navegador. La firma incorpora política, índice y código; el worker reconstruye
perfiles incompatibles. No cambian roles, ratings, préstamos ni reglas de stock.
Las exclusiones operativas de exposiciones/préstamos se aplican después de la
fusión, manteniendo scores base estables entre tandas del mismo perfil.

Para servir el nuevo ranking, obtener los cinco artefactos autorizados y verificar
[artefactos_ranking_v3.sha256](artefactos_ranking_v3.sha256), además del manifiesto
V2. No hace falta volver a generar los JSONL. La política sigue siendo experimental:
hay ganancias medidas por edición y límites abiertos por obra, cold start y uso real.

## Verificación de integración

Se construyeron y desplegaron las tres imágenes. Las cuentas históricas A/B y la
cuenta local Lucía devolvieron la nueva política, cuatro componentes reales y dos
tandas de seis sin IDs repetidos entre ambas. Lucía conservó `local_fold_in` y
estado ready tras la reconstrucción automática del perfil; las históricas
conservaron `goodreads_test`. Los recorridos completos de dos peticiones tardaron
aproximadamente 1,8–2,4 s en esta comprobación, no son un benchmark de carga.

Pasaron 27 pruebas Python API/inferencia/fold-in/ranking, 48 pruebas frontend,
typecheck, lint, `go test ./...`, `go vet ./...` y la suite PostgreSQL con race
detector. La prueba que requiere catálogo completo en base desechable se omitió.
Los tests verifican identidad de obras, señal cero, exclusión del propio vecino,
paridad del núcleo offline/runtime, integridad de artefactos y promoción bloqueada
cuando no hay aceptación. El mensaje del ranking se comprobó en el bundle servido.
