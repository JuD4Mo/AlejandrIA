# AlejandrIA — documentación del dataset Goodreads V2

**Corte documental:** 22 de noviembre de 2026.

**Versión de trabajo:** seis subconjuntos Goodreads consolidados en `data/processed_v2/`.

**Fuentes de cifras:** reportes locales de calidad, resumen de entrenamiento, metadatos Parquet y archivos de configuración. No es una descripción de todos los datos posibles de Goodreads.

## 1. Procedencia, contexto y derechos de uso

El proyecto utiliza **Goodreads Book Graph**, recopilado a finales de **2017** a partir de estanterías públicas de Goodreads. El proveedor informa que los IDs de usuarios y reseñas están anonimizados; por prudencia se tratan como identificadores seudonimizados, no como garantía de irreidentificabilidad.

Fuentes oficiales:

- [Página actual del dataset en UCSD](https://cseweb.ucsd.edu/~jmcauley/datasets/goodreads.html).
- [Repositorio y ejemplos del proveedor](https://github.com/MengtingWan/goodreads).
- [Página histórica de Mengting Wan](https://mengtingwan.github.io/data/goodreads.html), que remite a UCSD.

**Condiciones informadas por el proveedor:** uso académico; solicita no redistribuir los datos ni utilizarlos comercialmente. No se declara una licencia abierta distinta ni que los derivados/modelos estén automáticamente libres de restricciones. Obtener datos directamente de la fuente autorizada y revisar las condiciones antes de distribuir procesados, pesos o publicar un servicio.

El corpus completo oficial contiene 2.360.655 libros y 228.648.342 interacciones; **esas cifras no son el tamaño del subconjunto usado aquí**. Tampoco representa disponibilidad física ni gustos actuales de todos los lectores.

Citas solicitadas por el proveedor:

1. Wan, M. y McAuley, J. (2018). *Item Recommendation on Monotonic Behavior Chains*. RecSys.
2. Wan, M., Misra, R., Nakashole, N. y McAuley, J. (2019). *Fine-Grained Spoiler Detection from Large-Scale Review Corpora*. ACL.

## 2. Subconjuntos efectivamente utilizados

El trabajo comenzó con poesía y cómics. V2 utiliza estas seis fuentes, cuyos libros e interacciones **se solapan**:

| Subconjunto / argumento `--genres` | Carpeta real | Libros fuente | Interacciones fuente |
|---|---|---:|---:|
| `comics_graphic` | `data/raw/comics/` | 89.411 | 7.347.630 |
| `fantasy_paranormal` | `data/raw/fantasyAndParanormal/` | 258.585 | 55.397.550 |
| `history_biography` | `data/raw/historyAndBiography/` | 302.935 | 31.479.229 |
| `mystery_thriller_crime` | `data/raw/mysteryThrillerAndCrime/` | 219.235 | 24.799.896 |
| `poetry` | `data/raw/poetry/` | 36.514 | 2.734.350 |
| `young_adult` | `data/raw/youngAdult/` | 93.398 | 34.919.254 |
| **Suma antes de consolidar** | | **1.000.078** | **156.677.909** |

Los conteos fuente coinciden con la publicación y los reportes de esta ejecución. No sumar membresías para afirmar libros únicos.

No se descargaron como fuentes independientes `children` ni `romance`. Sí pueden aparecer como **etiquetas temáticas** de los libros seleccionados. Las seis procedencias no equivalen a una taxonomía de seis géneros.

## 3. Archivos de entrada y obtención

Cada carpeta de la tabla contiene:

```text
goodreads_books_<subconjunto>.json
goodreads_interactions_<subconjunto>.json
```

Metadatos globales usados:

```text
data/raw/metadata/goodreads_book_authors.json
data/raw/metadata/goodreads_book_genres_initial.json
data/raw/metadata/goodreads_book_works.json
```

Son **15 archivos**. El archivo global de series no está presente y no se requiere. Tampoco se usan como entrada los CSV completos ni los archivos independientes `goodreads_reviews_*.json.gz`.

El proveedor publica las versiones comprimidas `.json.gz` enlazadas en las secciones **By Genre** y **Meta-Data of Books** de UCSD. Ejemplo de URL oficial:

```text
https://mcauleylab.ucsd.edu/public_datasets/gdrive/goodreads/byGenre/goodreads_books_poetry.json.gz
https://mcauleylab.ucsd.edu/public_datasets/gdrive/goodreads/goodreads_book_authors.json.gz
```

Descargar el par books/interactions de cada uno de los seis slugs y los tres metadatos; descomprimirlos y colocarlos en las rutas anteriores. Ejemplo, después de descargar el archivo a su carpeta:

```bash
gzip -dk data/raw/poetry/goodreads_books_poetry.json.gz
```

El pipeline busca por nombre de archivo de forma recursiva: exige exactamente una coincidencia para cada entrada. La extensión esperada es `.json` **descomprimida**; mantener el `.gz` no crea otra coincidencia. No duplicar los `.json` en carpetas diferentes ni sobrescribir fuentes originales.

## 4. Formato y unidades de análisis

Todos los archivos locales anteriores son **JSON Lines**: un objeto JSON independiente por línea, no un único array. Durante esta auditoría se inspeccionó la primera línea de cada archivo sin cargarlo completo; el ETL utiliza lectura incremental/fuera de memoria.

### 4.1. Libros o ediciones

| Campo raw | Significado / tratamiento |
|---|---|
| `book_id` | Identidad de edición, siempre texto; no es ISBN ni ID local |
| `work_id` | Obra abstracta compartida por ediciones; no intercambiable con book_id |
| `title`, `title_without_series`, `description` | Texto bibliográfico con posibles ausencias y variantes |
| `authors` | Lista de participaciones con author_id y role; conservar traductores/narradores y roles desconocidos |
| `popular_shelves` | Estanterías temáticas, personales y de estado; no todas son géneros |
| `language_code`, ISBN, formato y publicación | Metadatos incompletos; muchos números llegan como cadenas |
| `average_rating`, `ratings_count`, `similar_books` | Agregados/relaciones globales; persistir no implica permiso para usarlos sin analizar fuga |

El índice de contenido V2 no utiliza esos agregados globales ni `similar_books` como características. Distintas ediciones no se fusionan por título. La biblioteca añade un nivel separado de ejemplares físicos.

### 4.2. Interacciones históricas

| Campo raw | Semántica |
|---|---|
| `user_id`, `book_id`, `review_id` | Identificadores externos de texto; usuarios/reviews seudonimizados |
| `rating` | 1–5 es explícito; **0 significa ausencia de valoración**, no desagrado |
| `is_read` | Estado declarado; false no implica preferencia negativa |
| `date_added` | Incorporación a estantería de Goodreads, no fecha efectiva de lectura |
| `date_updated`, `read_at`, `started_at` | Fechas con ausencias y zonas horarias; no sustituir unas por otras |
| `review_text_incomplete` | Puede existir texto parcial; no se usa para entrenar estos recomendadores ni se importa al catálogo SQL |

En Parquet se conservan fechas raw y se generan columnas UTC con parsing tolerante a errores/nulls. El campo `rating` crudo conserva el 0; `has_explicit_rating` y **`explicit_rating` nullable** representan su significado para análisis y entrenamiento.

### 4.3. Autores, obras y géneros

- Autores: author_id, nombre y agregados. Un nombre no es una identidad única.
- Obras: work_id, best_book_id, título original, publicación y agregados; no son ediciones ni ejemplares.
- Géneros: etiquetas aproximadas obtenidas de estanterías mediante coincidencia de palabras. Una obra/edición puede tener varias.
- `book_source_genres` conserva membresía al subconjunto descargado, independiente de `book_genres`.

Las diez etiquetas temáticas observadas son: children; comics, graphic; fantasy, paranormal; fiction; history, historical fiction, biography; mystery, thriller, crime; non-fiction; poetry; romance; young-adult. Las comas dentro de una etiqueta no se dividen para inventar nuevas clases.

## 5. Consolidación V2 y reglas de calidad

Implementación: [`src/data/build_dataset.py`](../src/data/build_dataset.py).

1. DuckDB lee las seis fuentes, registra archivo/procedencia y normaliza tipos.
2. Se conserva una fila por book_id, con selección determinista por source_genre/source_file. La auditoría de conflictos de libro comprueba **título y work_id**, no garantiza identidad de todos los metadatos posibles.
3. Se crean relaciones libro–autor con role y libro–género con peso/fuente.
4. Autores y obras globales se filtran a los identificadores seleccionados.
5. Interacciones se normalizan por fuente y buckets de review_id. Se deduplican réplicas del **payload normalizado**; el texto parcial de reseña no es una característica gestionada por ese payload.
6. Conflictos de review_id con contenidos distintos se conservan y auditan, en lugar de resolverlos silenciosamente. La procedencia de cada interacción se conserva por separado.
7. Sin descripción, ISBN o pocas valoraciones no se descarta automáticamente un libro. Los filtros de entrenamiento se aplican en otra capa.

### Resultados registrados

| Indicador | Resultado |
|---|---:|
| Libros únicos | 931.048 |
| Réplicas de libros entre fuentes | 69.030 filas por encima de los únicos |
| Interacciones consolidadas | 136.268.667 |
| Réplicas exactas normalizadas deduplicadas | 20.409.242 |
| Interacciones sin rating explícito | 74.089.720 |
| Interacciones explícitas | 62.178.947 |
| Libros con descripción | 827.484 |
| Libros sin descripción | 103.564 |
| Libros con idioma | 564.519 |
| Libros con autor relacionado | 931.046 |
| Conflictos de título/work_id registrados | 0 |
| Grupos conflictivos de review_id registrados | 0 |
| Huérfanos interacción–libro / libro–autor / libro–obra reportados | 0 / 0 / 0 |

Son métricas de los datos seleccionados bajo las comprobaciones implementadas; cero huérfanos no implica metadatos completos o taxonomía perfecta.

## 6. Tablas procesadas y tamaño

Conteos de los footers Parquet comprobados en esta auditoría:

| Archivo en `data/processed_v2/` | Filas | Unidad / columnas principales |
|---|---:|---|
| `books.parquet` | 931.048 | Edición; book_id, work_id, textos, ISBN, idioma, publicación, agregados |
| `authors.parquet` | 268.309 | Autor; author_id, name |
| `works.parquet` | 468.761 | Obra; work_id, best_book_id, original_title |
| `book_authors.parquet` | 1.350.696 | Participación; book_id, author_id, role |
| `book_genres.parquet` | 2.917.477 | Etiqueta; book_id, genre, genre_weight, source |
| `book_source_genres.parquet` | 1.000.078 | Procedencia; book_id, source_genre, source_file |
| `interactions.parquet` | 136.268.667 | Interacción auditada; IDs, flags, ratings y fechas raw/UTC |
| `interaction_source_genres.parquet` | 156.677.909 | Procedencia de cada aparición de interacción |
| `duplicate_audit.parquet` | 20.366.549 | Grupo de review_id auditado; filas, payloads y clase |

Unidades de almacenamiento verificadas:

- Los 15 JSONL descomprimidos ocupan **58.778.570.301 bytes ≈54,74 GiB**; no incluye los `.gz` si se conservan.
- Los nueve Parquet de V2 suman aproximadamente **15,50 GiB**.
- Los 13 archivos montados para inferencia suman **2.959.294.273 bytes ≈2,76 GiB**. No hace falta montar los JSONL ni todo `interactions.parquet` para servir recomendaciones.
- Para importar catálogo desde cero se necesitan además `works.parquet` y `book_source_genres.parquet`.

Los tamaños no incluyen Docker, PostgreSQL, backups, staging o spill. El manifiesto [artefactos_v2.sha256](artefactos_v2.sha256) identifica el snapshot disponible para inferencia/importación; un nuevo entrenamiento puede producir otros hashes.

## 7. Dataset de entrenamiento

`src/ml/prepare_training.py` utiliza únicamente ratings explícitos de la capa procesada. Resuelve pares por última fecha añadida/actualizada/interaction_id, aplica núcleo 5–5 y divide temporalmente por usuario.

| Etapa | Filas |
|---|---:|
| Explícitas antes/después de resolver pares | 62.178.947 / 62.178.947 |
| Tras núcleo iterativo, seis iteraciones | 61.176.289 |
| Train | 59.798.829 |
| Validación final | 688.661 |
| Test final | 688.517 |

Train contiene **688.730 usuarios y 566.739 libros**. Se retiraron 69 objetivos de validación y 213 de test sin libro conocido en train. Los archivos `data/ml_v2/{train,valid,test}.parquet` contienen user_idx, book_idx, rating, interaction_id y date_added_utc; los índices se resuelven mediante mappings explícitos, nunca por posición física de filas.

La selección previa al split conoce actividad futura para decidir elegibilidad. El protocolo temporal no modela lectura efectiva ni usuarios completamente nuevos. El entrenamiento no utiliza los ratings 0 ni convierte eventos de estantería en rechazos. Ver [evaluación y riesgos](baseline_evaluacion_y_riesgos.md).

## 8. Diferencia con PostgreSQL y actividad local

El importador lee metadatos Parquet, **no importa usuarios, reviews ni interacciones históricas**. El catálogo SQL vacío cargado con estas fuentes produjo 931.046 libros: se omitieron dos títulos ausentes. Quedaron 268.308 autores, 458.726 obras, diez géneros, 1.350.694 relaciones de autor y 2.917.475 de género.

12.142 libros quedaron sin obra SQL recuperable por falta de título utilizable del metadato, sin inventar obras. El importador convierte páginas no positivas y años fuera de rango en NULL y roles vacíos en `unspecified`; preserva registros curados. Los Parquet originales no se modifican. [Mapeo y auditoría completos](database/importacion_goodreads.md).

Los ejemplares 1–3 por libro fueron una **configuración explícita del operador**, no información de stock obtenida de Goodreads. Las cuentas locales, emails, hashes de contraseña, reservas, préstamos y ratings posteriores son datos operativos de AlejandrIA. Los datos generados para la demostración deben separarse de uso real antes de evaluar aceptación o reentrenar.

El fold-in adapta únicamente parámetros del usuario local con sus ratings actuales, conserva la firma del modelo base y no cambia el dataset histórico. Las cuentas vinculadas a Goodreads simulan un perfil existente y mantienen ambas identidades separadas.

## 9. Obtención, reproducción y ampliación

El [README](../README.md) contiene los pasos completos. Para V2 se deben pasar explícitamente los seis slugs: el valor por defecto del constructor solo incluye poesía y cómics. Un muestreo `--sample-rows-per-source` es un smoke determinista por filas, no una muestra representativa ni un protocolo de conectividad para entrenar.

Para un nuevo género, obtener el par oficial `goodreads_books_<slug>.json` / `goodreads_interactions_<slug>.json`, mantener su procedencia, ampliar `--genres` y generar una nueva salida versionada. Recalcular calidad, particiones y artefactos compatibles antes de usarlos en inferencia. No concatenar millones de objetos Python ni reconstruir una matriz densa usuario–libro.

No se garantiza que el acceso a los enlaces del proveedor o la disponibilidad de recursos externos permanezcan invariables. La entrega reproducible debe identificar revisión del código, versiones del entorno, hashes autorizados, argumentos y reportes. `environment.yml` fija mínimos; los Dockerfiles/requirements fijan versiones de servicio, y no existe un lock completo de todos los entornos de investigación.
