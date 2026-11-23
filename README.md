# AlejandrIA — manual de replicación

Biblioteca académica con catálogo, ejemplares, préstamos, reservas y recomendación de lecturas. Este documento explica **cómo levantar una réplica** y, opcionalmente, reconstruir los datos y modelos V2.

```text
Navegador → frontend React/Nginx → backend Go → PostgreSQL
                                      └────→ FastAPI / recomendadores V2
```

| Componente | Entorno de las imágenes |
|---|---|
| Interfaz | Node 24 para compilar; Nginx 1.28 para servir |
| Backend | Go 1.26 / Chi; Tern 2.4.1 |
| Base de datos | PostgreSQL 17; esquema actual **12** |
| Inferencia | Python 3.11, PyTorch CPU y versiones fijadas en `docker/requirements-recommendations.txt` |

**Ranking activo nuevo:** [vecinos + RRF, evaluación y límites](docs/mejora_metricas_ranking.md).
El MF y TF-IDF base siguen siendo V2; la ordenación se identifica como
`rrf_neighbors_v1_20261122`. Los pesos min-max anteriores se conservan para rollback.

## Elegir la ruta

- **Ruta A — levantar con artefactos existentes:** recomendada para instalar y demostrar el sistema sin entrenar nuevamente. Requiere recursos externos que no están en Git.
- **Ruta B — reconstruir desde Goodreads:** genera Parquet, particiones, checkpoint y TF‑IDF en un clon limpio; después continúa con la instalación de la ruta A.
- **Conservar exactamente cuentas y circulación de otra instalación:** además de los artefactos, restaurar un respaldo autorizado de PostgreSQL; ver la sección de respaldos.

**Clonar Git no descarga los datasets ni los modelos.** No existe en este repositorio un enlace de release que los suministre automáticamente. Obtenerlos por un canal autorizado o construirlos mediante la ruta B. El proveedor limita Goodreads a uso académico, sin redistribución ni uso comercial: [documentación del dataset](docs/dataset_goodreads.md).

## Requisitos

Los comandos siguientes están escritos para **Linux/Bash**, desde la raíz del repositorio salvo indicación. En Windows, preparar un entorno equivalente con WSL2/Docker Desktop.

- Git, Docker Engine/Desktop y plugin Docker Compose con `--wait` y `config --format json`.
- Acceso a Internet para descargar imágenes/dependencias y acceso a los datos autorizados.
- Python 3 para las comprobaciones y el bootstrap; **Conda/Miniconda** para importar Parquet o reconstruir ML.
- Para pruebas fuera de contenedores: Go 1.26, Node 24/npm y compilador C para `go test -race`.

| Uso | Dimensionamiento orientativo, no prueba de capacidad |
|---|---|
| Inferencia + biblioteca | **16 GiB RAM, 4 vCPU y 50 GiB SSD** como punto de partida cómodo para una demo pequeña; CPU suficiente, GPU no obligatoria |
| Reconstrucción completa | Preferible 32 GiB RAM y cientos de GiB libres para raw, Parquet, staging y spill; GPU CUDA compatible acelera el entrenamiento |

El snapshot V2 de 13 archivos ocupa **2,76 GiB**; el ranking nuevo añade cinco archivos y **0,24 GiB**, unos **3,00 GiB de inferencia** en total. Los raw descomprimidos ocupan **54,74 GiB** y los nueve Parquet procesados **15,50 GiB**. El constructor verifica una reserva conservadora de espacio temporal. La base operativa medida ocupa unos 2,1 GiB, más WAL/backups. Estos valores no incluyen imágenes, cachés de compilación ni crecimiento.

# Ruta A — instalación con artefactos V2

## A1. Obtener el código y registrar la revisión

```bash
git clone https://github.com/JuD4Mo/AlejandrIA.git
cd AlejandrIA
git rev-parse HEAD
docker --version
docker compose version
```

Conservar la revisión para asociar código, datos y resultados. Las rutas V1 históricas (`data/processed/`, `data/ml/`, `artifacts/` sin `v2`) no sustituyen las rutas V2 de este manual.

## A2. Colocar los recursos externos

Obtener el snapshot autorizado o generar estos archivos con la ruta B. Mantener nombres y ubicaciones:

```text
artifacts/v2/
├── collaborative_mf/
│   ├── config.json
│   ├── best_model.pt
│   ├── user_mapping.parquet
│   └── book_mapping.parquet
├── content_tfidf/
│   ├── tfidf_vectorizer.joblib
│   ├── book_tfidf.npz
│   └── content_book_mapping.parquet
└── hybrid/
    └── config.json
data/
├── processed_v2/
│   ├── books.parquet
│   ├── authors.parquet
│   ├── book_authors.parquet
│   ├── book_genres.parquet
│   ├── works.parquet
│   └── book_source_genres.parquet
└── ml_v2/
    └── train.parquet
```

Los primeros cuatro Parquet bibliográficos y `train.parquet` se montan para inferencia. `works.parquet` y `book_source_genres.parquet` son adicionales para importar el catálogo. No se necesita todo `interactions.parquet` ni los JSONL para esta ruta.

La configuración Compose actual requiere además el ranking evaluado:

```text
artifacts/v3/ranking/
├── policy.json
├── positive_users.npz
├── item_idf.npy
├── train_popularity.npy
└── config.json
```

Se obtiene por canal autorizado o se construye/promueve con el [experimento reproducible](docs/mejora_metricas_ranking.md). No se distribuye la matriz de historiales en Git.

Este paquete permite servir e importar; para repetir la **evaluación offline** con esos mismos pesos hacen falta además las particiones compatibles `data/ml_v2/valid.parquet` y `test.parquet`, y conviene conservar los reportes originales. La ruta B las reconstruye.

Para el **snapshot original** de esta entrega:

```bash
sha256sum -c docs/artefactos_v2.sha256
sha256sum -c docs/artefactos_ranking_v3.sha256
```

Esperado: **20 verificaciones OK** entre ambos manifiestos. Un archivo ausente o diferente exige revisar la copia y su versión. Un entrenamiento nuevo puede producir otros hashes: registrar su propio manifiesto, no reemplazar archivos para aparentar coincidencia. Los artefactos deben ser legibles por el usuario del contenedor de inferencia (UID 10001).

## A3. Configurar el entorno local

Crear `.env` solo si todavía no existe:

```bash
test -f .env || cp .env.example .env
```

Editar `.env` y configurar como mínimo:

- `POSTGRES_DB`, `POSTGRES_USER`, **`POSTGRES_PASSWORD` propia**.
- **`APP_AUTH_SECRET` aleatorio de al menos 32 bytes**; no usar el placeholder.
- `POSTGRES_PORT=5432`, `BACKEND_PORT=8080`, `FRONTEND_PORT=3000`, o puertos libres elegidos.
- `RECOMMENDER_MEMORY_LIMIT=8g` y `FOLD_IN_ENABLED=true` para la política experimental actual.
- `RANKING_POLICY=rrf_neighbors_v1` para el ranking evaluado; `legacy` recupera las mezclas min-max anteriores. El Compose mantiene los mounts adicionales, por lo que los archivos deben conservarse también al desactivar la política.

Ejemplo para generar un secreto, sin guardarlo en código:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
docker compose config --quiet
```

`.env.example` es una plantilla, no una cuenta predeterminada ni configuración de producción. Con un volumen existente, conservar sus credenciales: cambiar una variable no cambia automáticamente la contraseña del rol PostgreSQL.

## A4. Construir imágenes e inicializar el esquema

```bash
docker compose build backend recommendations frontend
docker compose up -d --wait postgres
docker compose run --rm --no-deps --entrypoint /app/tern backend migrate
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version FROM schema_version;"'
```

Esperado: versión **12**. Tern aplica las migraciones pendientes; el backend no migra al arrancar. Este paso crea tablas y roles, no importa libros ni crea cuentas o ejemplares.

## A5. Importar el catálogo desde el host

Preparar Python para el ETL:

```bash
conda env create -f environment.yml
conda activate goodreads-eda
```

Si el entorno ya existe, usar `conda env update -n goodreads-eda -f environment.yml` en lugar de crearlo nuevamente.

Configurar conexión al PostgreSQL publicado en loopback. Ajustar nombres y puerto a `.env`; el ETL **no carga `.env` automáticamente**:

```bash
export PGHOST=127.0.0.1 PGPORT=5432 PGUSER=alejandria PGDATABASE=alejandria
export PGSSLMODE=disable PGTZ=UTC
read -rs -p 'Contraseña PostgreSQL: ' PGPASSWORD
export PGPASSWORD
unset CATALOG_DATABASE_URL
python src/data/import_catalog.py \
  --processed-dir data/processed_v2 --batch-size 5000 \
  --state-file data/reports_import/replica_state.json \
  --report data/reports_import/replica_complete.json
```

Esperado en una base inicialmente vacía y con el snapshot original: **931.046 libros, 268.308 autores, 458.726 obras y diez géneros**. Se omiten dos libros sin título. El comando preserva datos curados y confirma por lotes.

Si se interrumpe, repetir con los mismos archivos/base/lote/checkpoint. Un checkpoint de otra máquina/base no es intercambiable: usar uno nuevo para la réplica. `--restart` revisita fases con UPSERT; no vacía tablas. [Detalle del ETL](docs/database/importacion_goodreads.md).

## A6. Registrar inventario inicial, explícitamente

Con las mismas variables PG*:

```bash
python src/data/initialize_inventory.py --batch-size 5000 \
  --report data/reports_inventory/replica_initial.json
```

Esperado: objetivo de **1–3 ejemplares por libro**, `under_target=0`; repetir no debe duplicar stock. La instalación de referencia registró 1.861.535 ejemplares. El conteo exacto depende de IDs locales y copias preexistentes; no es una garantía de stock físico derivada de Goodreads. [Regla e idempotencia](docs/database/inventario_inicial.md).

## A7. Crear el primer administrador

Ejecutar solo si no existe otro administrador. Este comando solicita datos propios; la contraseña no se pone en argumentos ni se versiona:

```bash
python -c 'import getpass,json,sys; print("Correo del administrador:",file=sys.stderr); email=input(); print("Nombre visible:",file=sys.stderr); name=input(); password=getpass.getpass("Contraseña nueva (12 caracteres mínimo, 72 bytes máximo): "); print(json.dumps({"email":email,"display_name":name,"password":password}))' | \
  docker compose run --rm --no-deps -T --entrypoint /app/admin backend
```

Esperado: `first administrator created`. Si ya existe, el bootstrap rechaza crear otro; usar esa cuenta o el procedimiento administrativo correspondiente. No hay credenciales universales incluidas en Git. También se admite JSON por stdin desde un archivo local protegido fuera del repositorio: [contrato](docs/backend/api.md).

## A8. Levantar y comprobar los cuatro servicios

```bash
docker compose up -d --no-build --wait --wait-timeout 600
docker compose ps
curl --fail http://127.0.0.1:8080/health/ready
docker compose exec -T recommendations python -c 'import json,urllib.request; r=json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health/ready")); assert r["ready"]; print(r)'
```

Esperado: cuatro servicios **healthy**, Go `ready` y FastAPI `ready: true`. El arranque de inferencia puede requerir unos minutos. Su health HTTP puede devolver 200 con `ready:false`: comprobar el JSON, no solamente `curl --fail`.

Abrir **http://127.0.0.1:3000** o el `FRONTEND_PORT` elegido. Frontend y API comparten origen mediante Nginx; el navegador no usa los nombres Docker. PostgreSQL/Go están publicados solo en loopback; FastAPI 8000 es interno. Los detalles de puertos y operación están en [Docker Compose](docs/docker-compose.md).

## A9. Registrar lectores, asignar bibliotecario y probar

1. Entrar con el administrador creado.
2. En una ventana privada independiente, registrar otra cuenta mediante `/register` —se crea como lector—. Volver a la sesión del administrador para gestionar sus roles en `/admin/users`.
3. Asignar `bibliotecario` a la cuenta del personal. Si también va a utilizar funciones personales, conservar además `lector`.
4. Como lector, configurar intereses, buscar un libro con copias y solicitar/reservar.
5. Como bibliotecario, entrar en `/staff/requests`, entregar un ejemplar y registrar su devolución; revisar reservas y renovaciones.
6. Como lector, revisar `/me/circulation`, `/me/ratings`, Inicio y la ficha de un libro.

Las migraciones y el importador **no crean** las cuentas de demostración, los vínculos históricos ni el historial de préstamos de la instalación de origen. Para copiarlos exactamente se necesita restaurar su base; para recrearlos manualmente usar las acciones anteriores. Los IDs locales pueden variar: buscar por título/identificador externo, no suponer el mismo ID numérico.

### Comprobar el fold-in local

Con `FOLD_IN_ENABLED=true`, valorar al menos cinco libros con embedding y uno positivo con contenido utilizable. El worker adapta vector/sesgo en segundo plano; la interfaz indica conteos compatibles, estado pendiente y luego **Híbrida local experimental**. Guardar/editar/borrar ratings encola revisiones; una eliminación por debajo de la política restaura contenido. Las cuentas de simulación Goodreads permanecen fijas.

La firma del modelo y del snapshot de ratings protege la compatibilidad; el estado `ready` no certifica calidad. Las mezclas 30/70 histórica y 90/10 local son las referencias heredadas. El ranking activo usa RRF sobre MF, vecinos, contenido y popularidad, y lo identifica en la respuesta y la interfaz. [Funcionamiento](docs/backend/fold_in_local.md), [evaluación anterior](docs/baseline_evaluacion_y_riesgos.md) y [mejora medida](docs/mejora_metricas_ranking.md).

# Ruta B — reconstruir datos y modelos

Ejecutar **en un clon limpio o con directorios de salida nuevos**, no sobre los Parquet/checkpoints utilizados por un servicio activo. Esta ruta puede consumir mucho espacio y tiempo; no es necesaria para levantar un snapshot autorizado de la ruta A.

## B1. Descargar y organizar las fuentes

Obtener directamente del proveedor los **12 archivos por género y tres metadatos**, descomprimirlos y ubicarlos según [dataset_goodreads.md](docs/dataset_goodreads.md). No hace falta descargar el corpus completo ni archivos independientes de reseñas/series.

Crear/activar el entorno con `environment.yml`. Este archivo fija mínimos, no un lock exacto. Antes de construir los artefactos serializados para las imágenes actuales, alinear sus dependencias:

```bash
python -m pip install -r docker/requirements-recommendations.txt
```

La imagen utiliza PyTorch CPU 2.14.1. Para entrenamiento CUDA, instalar una variante compatible con el hardware y registrar versión/driver; un entorno diferente no garantiza identidad binaria. No se presenta `environment.yml` como un lock de investigación completo.

## B2. Consolidar los seis subconjuntos en Parquet

```bash
python src/data/build_dataset.py --raw-dir data/raw \
  --genres poetry comics_graphic fantasy_paranormal history_biography mystery_thriller_crime young_adult \
  --output-dir data/processed_v2 --report-dir data/reports_v2 \
  --temp-dir data/duckdb_tmp_v2 --memory-limit 16GB --threads 4 \
  --interaction-buckets 256
```

Esperado con las fuentes de referencia: **931.048 libros únicos y 136.268.667 interacciones consolidadas**. Revisar `quality_summary.csv` y `metadata_conflicts.csv`; no asumir igualdad por terminar sin error.

Para una comprobación pequeña previa, usar los mismos seis géneros con `--sample-rows-per-source 1000`, salidas `data/processed_replica_smoke` / `data/reports_replica_smoke`, `--memory-limit 2GB` y `--output-reserve-gib 1`. Ese smoke no reproduce tamaños ni sirve como evaluación del modelo; aun así el programa exige reserva conservadora de disco.

## B3. Revisar EDA y calidad

```bash
jupyter lab
```

Abrir `notebooks/v2/01_EDA_Goodreads.ipynb` y comprobar sus rutas V2 antes de ejecutar. Los notebooks raíz conservan experimentos V1 y no reemplazan automáticamente los V2. Las interpretaciones deben corresponder a los datos efectivamente calculados, distinguiendo muestras del conjunto completo.

## B4. Generar particiones y mappings

```bash
python src/ml/prepare_training.py \
  --processed-dir data/processed_v2 --output-dir data/ml_v2 \
  --min-user-interactions 5 --min-item-interactions 5 --seed 2026 \
  --memory-limit 16GB --threads 4 --temp-dir data/duckdb_ml_tmp
```

Referencia: train **59.798.829**, valid **688.661**, test **688.517**; **688.730 usuarios** y **566.739 libros** de train. Revisar `training_summary.json`. La temporalidad utiliza fecha añadida, no lectura; el núcleo previo al split condiciona la población evaluada.

## B5. Entrenar el colaborativo y construir TF‑IDF

```bash
python src/ml/train_collaborative.py --mode train \
  --ml-dir data/ml_v2 --output-dir artifacts/v2/collaborative_mf \
  --factors 32 --batch-size 65536 --learning-rate 0.005 \
  --weight-decay 0.00001 --max-epochs 12 --patience 3 --seed 2026
python src/ml/build_content.py \
  --processed-dir data/processed_v2 --output-dir artifacts/v2/content_tfidf
```

`--mode train` es necesario: el modo por defecto es piloto. El entrenador utiliza CUDA si está disponible o CPU; los tiempos no son equivalentes. Revisar checkpoint, config, mappings, historial y métricas. TF‑IDF de referencia: matriz **931.048 × 80.000**, **136.073.254** pesos no nulos.

## B6. Ejecutar baselines y evaluación

```bash
python src/ml/evaluate_hybrid.py --ml-dir data/ml_v2 \
  --collab-dir artifacts/v2/collaborative_mf --content-dir artifacts/v2/content_tfidf \
  --output-dir artifacts/v2/hybrid --max-users 5000 --negatives 1000 --full-catalog-users 100
python src/ml/validate_full_catalog.py --users 100
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python src/ml/evaluate_fold_in.py --users 100 --seed 2026 --output-dir data/reports_fold_in
```

El primer script reproduce el protocolo histórico muestreado; el segundo selecciona el peso histórico solo en validación de catálogo completo. El tercero evalúa adaptación local sin modificar por defecto la política activa. No retocar parámetros con test. Versionar una propuesta si se cambia `src/ml/fold_in_policy.json`, en lugar de asumir que otro entrenamiento conserva su calibración.

La referencia histórica obtuvo peso de contenido 0,30; la política local experimental usa 0,90 y lambda 0,01. Popularidad sigue siendo un baseline obligatorio. Nuevos resultados no deben presentarse como los de las tablas históricas: [baseline, evaluación y riesgos](docs/baseline_evaluacion_y_riesgos.md).

## B7. Desplegar los artefactos nuevos

Conservar código/entorno/semillas/reportes y generar un manifiesto propio de hashes. La semilla no garantiza archivos o métricas idénticos entre versiones/hardware. Continuar con **A3–A9**, comprobando que todos los archivos de A2 existen; el manifiesto original de A2 solo corresponde al snapshot original.

Para servir RRF con artefactos reconstruidos, ejecutar además construcción,
validación, test y promoción del [ranking nuevo](docs/mejora_metricas_ranking.md).
Sus hashes deben corresponder al nuevo checkpoint/train. No reutilizar un índice
de vecinos de otra versión solo porque las dimensiones coinciden.

# Pruebas de la réplica

## Pruebas locales de código

```bash
python -m pytest -q
go -C alejandria-backend test ./...
go -C alejandria-backend vet ./...
npm --prefix alejandria-frontend ci
npm --prefix alejandria-frontend test
npm --prefix alejandria-frontend run typecheck
npm --prefix alejandria-frontend run lint
```

Sin variables de conexión de prueba, los casos PostgreSQL se omiten. Un resultado satisfactorio con skips no equivale a ejecutar integración. La validación registrada del fold-in incluyó 47 pruebas frontend y 20 del subconjunto Python API/inferencia/fold-in; no son necesariamente el total de `pytest -q`.

## Integración Go en base desechable

Con las variables PG* de A5 configuradas y compilador C disponible:

```bash
docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" test_replica_go'
docker compose run --rm --no-deps -e PGDATABASE=test_replica_go --entrypoint /app/tern backend migrate
export TEST_DATABASE_URL="host=$PGHOST port=$PGPORT user=$PGUSER dbname=test_replica_go sslmode=disable"
go -C alejandria-backend test -race -tags=integration ./internal/integration -count=1 -v
```

Las fixtures rechazan bases sin prefijo `test_`. El caso que exige un catálogo completo importado se omite si no está configurado; indicarlo en el informe. Para Python ETL/inventario usar **otras bases vacías**, no la ya poblada por Go: `CATALOG_TEST_DATABASE_URL` e `INVENTORY_TEST_DATABASE_URL`. Ver [ETL](docs/database/importacion_goodreads.md) e [inventario](docs/database/inventario_inicial.md).

# Reinicio, actualización y respaldo

```bash
docker compose stop
docker compose start
# Incorporar código nuevo, tras revisar sus migraciones:
docker compose build backend recommendations frontend
docker compose run --rm --no-deps --entrypoint /app/tern backend migrate
docker compose up -d --no-build --wait --wait-timeout 600
```

El volumen `postgres_data` conserva cuentas, circulación y perfiles. Los mounts de artefactos son read-only. `down` conserva el volumen nombrado; `down --volumes` elimina la base de trabajo y no forma parte del reinicio normal.

Para trasladar **también la actividad** de una instalación, generar un respaldo autorizado fuera de Git (la carpeta destino debe existir):

```bash
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges -Fc' > /ruta/privada/alejandria.dump
```

En un destino nuevo con `.env` y recursos A2 preparados: levantar **solo PostgreSQL** y restaurar sobre su base vacía **antes** de aplicar migraciones o importar catálogo:

```bash
docker compose build backend recommendations frontend
docker compose up -d --wait postgres
docker compose exec -T postgres sh -c 'pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /ruta/privada/alejandria.dump
docker compose run --rm --no-deps --entrypoint /app/tern backend migrate
docker compose up -d --no-build --wait --wait-timeout 600
```

Esta ruta sustituye la inicialización del esquema/importación/bootstrap de A4–A7: no volver a crear el primer administrador ni restaurar encima de una base ya poblada. El respaldo contiene datos personales y hashes de contraseña; protegerlo y no publicarlo. Los usuarios existentes conservan sus credenciales; cambiar el secreto JWT invalida sesiones, no cambia contraseñas.

# Diagnóstico rápido

| Síntoma | Comprobación |
|---|---|
| Falta un bind mount | Revisar rutas A2, checksum y permisos UID 10001; el Compose no crea archivos sustitutos |
| Modelo no está listo | `docker compose logs recommendations`; esperar carga y comprobar JSON ready |
| Catálogo vacío | A4 no importa datos: ejecutar A5 o restaurar un respaldo |
| No se puede solicitar/reservar | Comprobar ejemplares A6, préstamos activos/vencidos y estados de reserva |
| Error de password PostgreSQL | Revisar credenciales del volumen; editar `.env` no actualiza el rol existente |
| No aparecen cambios de interfaz | Reconstruir `frontend` y recargar; las imágenes no tienen HMR |
| Fold-in sigue en contenido | Ver conteos compatibles y señal positiva; A/B históricos no son cuentas locales adaptativas |
| Puerto ocupado | Cambiar puertos del host en `.env`, sin cambiar destinos internos `postgres:5432` / `backend:8080` |

## Documentos de entrega

- **[Baseline, evaluación y riesgos](docs/baseline_evaluacion_y_riesgos.md):** resultados, protocolos, análisis de errores, limitaciones y relación con la rúbrica.
- **[Dataset utilizado](docs/dataset_goodreads.md):** fuente, condiciones, archivos, diccionario, calidad y tamaños.
- **[Documentación del modelo](docs/documentacion_modelo.md):** proceso de EDA, decisiones de datos, entrenamiento MF/TF‑IDF, fold-in y ranking RRF desplegado.
- **[Operación y despliegue local](docs/docker-compose.md):** servicios, puertos, healthchecks, migraciones y proxy Nginx.
- [API y roles](docs/backend/api.md), [modelo relacional](docs/database/modelo_relacional.md), [Docker detallado](docs/docker-compose.md), [fold-in](docs/backend/fold_in_local.md).

**Alcance de verificación de este manual:** comandos contrastados con código y ayudas CLI, esquema 12 y servicios comprobados en la instalación existente, y manifiesto verificado. La auditoría documental no volvió a descargar 54,74 GiB ni a ejecutar la reconstrucción completa o una instalación desde cero en otra máquina. La calidad de ranking continúa siendo experimental.
