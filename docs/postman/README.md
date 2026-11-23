# Colección Postman de AlejandrIA

`Alejandria.postman_collection.json` es una colección Postman v2.1 generada a
partir de los routers actuales de Go y FastAPI. Contiene solicitudes agrupadas
por dominio, scripts de prueba y un recorrido encadenado de circulación. Se
puede importar desde **Postman → Import** o utilizar la copia publicada en el
workspace personal, cuando esté disponible.

## Antes de ejecutar

1. Use una **base PostgreSQL desechable** con las migraciones aplicadas y un
   backend Go apuntando a esa base. Las pruebas crean usuarios, obras, autores,
   géneros, libros, ejemplares e historial; algunos registros no se pueden borrar
   por las restricciones de integridad. No apuntar las escrituras a la biblioteca
   de trabajo.
2. Configure en un entorno Postman nuevo `base_url` con la URL de ese backend y
   `admin_email` y `admin_password` con un administrador **de esa base de prueba**.
   El primer administrador se crea mediante `/app/admin`, no por HTTP; véase
   [backend/api.md](../backend/api.md#primer-administrador). No guarde claves
   reales en Git ni persista tokens de prueba en valores compartidos.
3. Establezca `allow_mutations=true` **solo para esa base desechable**. El valor
   inicial es `false`; cuando no se cumplen las condiciones o faltan variables
   necesarias, Postman omite la solicitud mediante `pm.execution.skipRequest()`.
   Una solicitud omitida **no es una prueba aprobada**.
4. Ejecute en orden las carpetas **01 a 06** con Collection Runner. El registro
   crea lectores con correos únicos, obtiene sus tokens y captura los IDs de los
   recursos de prueba en variables de colección. El orden es importante: por
   ejemplo, la recogida depende de una reserva creada y luego asignada.
5. La carpeta **08** es opcional: `historical_reader_token` debe pertenecer a un
   lector de prueba con vínculo histórico V2 y `indexed_local_book_id` debe ser un
   libro local con correspondencia indexada. Sin ellos las solicitudes se omiten.

Use un entorno limpio: las variables de entorno tienen precedencia sobre las de
colección y un entorno con IDs o tokens anteriores podría interferir con los datos
generados. El inicio del flujo borra sus IDs y tokens anteriores **de colección**.

## FastAPI interno: carpeta 07

Está desactivada por defecto (`run_internal=false`). Para probarla desde el host,
publique temporalmente el puerto de depuración siguiendo
[Docker Compose](../docker-compose.md#inicio) y configure:

| Variable | Uso |
|---|---|
| `run_internal` | `true` para ejecutar las pruebas directas de FastAPI. |
| `recommendation_url` | Por defecto `http://127.0.0.1:8000`. |
| `goodreads_book_id` | ID externo indexado para la prueba positiva de similares. |
| `goodreads_user_id` | ID histórico presente en el modelo V2 para los endpoints históricos positivos. |

Estas rutas son internas y no sustituyen la autenticación del backend Go. Las
pruebas fold-in comprueban explícitamente el rechazo de firmas incompatibles;
no prueban el cálculo exitoso de un perfil. Las pruebas históricas y de similares
requieren artefactos compatibles y se omiten si falta el ID correspondiente.

## Variables principales

| Variable | Valor inicial | Significado |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | Origen del backend Go; cámbielo a la instancia desechable. |
| `allow_mutations` | `false` | Habilita peticiones que escriben, incluyendo pruebas de escritura inválida. |
| `admin_email`, `admin_password` | Vacíos | Credenciales de un administrador de la base desechable. |
| `run_internal` | `false` | Habilita las peticiones directas de FastAPI. |
| `reader_token`, `reader2_token`, `admin_token` | Generados | Tokens capturados durante la ejecución; no distribuirlos. |
| `book_id`, `copy_id`, `request_id`, etc. | Generados | Identificadores de fixtures capturados por los tests. |

La protección de escrituras utiliza `pm.execution.skipRequest()`, soportado por
Postman y Postman CLI. En Newman esta función puede no estar disponible; no se
debe confiar en Newman para omitir peticiones condicionadas. Para una ejecución
Newman seleccione solo carpetas cuyos requisitos estén satisfechos y active las
escrituras únicamente contra una base desechable.

## Regeneración y alcance

Desde la raíz del repositorio:

```bash
python scripts/generate_postman_collection.py
```

El generador sobrescribe el JSON de la colección. Si se actualizan routers o
contratos, actualice el generador, regenere el archivo y vuelva a publicar o
importar la colección. Los cambios realizados solo en Postman no se incorporan
automáticamente al generador.

Las rutas Go de negocio, salud, los endpoints explícitos de inferencia y las
vistas OpenAPI están representados. Esto no implica cobertura exhaustiva de todos
los estados, errores, intercalaciones concurrentes ni propiedades del modelo;
las suites del repositorio siguen siendo necesarias para esa validación.
