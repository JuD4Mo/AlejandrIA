# AlejandrIA: formulación del proyecto y backlog de requisitos

**Naturaleza:** proyecto académico de biblioteca inteligente y recomendación de lecturas.

**Base:** documentación del repositorio y reglas operativas descritas en los contratos del backend.

**Propósito:** presentar una formulación y un backlog verificable que sirvan para la entrega académica y la planificación del producto.

> El backlog describe necesidades y criterios de aceptación; su prioridad expresa importancia para el producto, no demuestra por sí sola que una historia esté terminada. La verificación de cada historia requiere ejecutar sus pruebas sobre la versión desplegada.

## 1. Formulación

### 1.1. Problema

Una biblioteca necesita administrar de forma coherente su catálogo, los ejemplares físicos y las operaciones de sus lectores. Cuando esta información está dispersa o se gestiona manualmente, resulta más difícil conocer la disponibilidad de un ejemplar, conservar el historial de circulación y atender solicitudes y reservas en orden justo.

Al mismo tiempo, un catálogo amplio dificulta que los lectores descubran libros acordes con sus intereses. Una lista general de títulos no aprovecha sus preferencias y calificaciones, y recomendar un libro presente en una fuente bibliográfica no garantiza que exista un ejemplar en la biblioteca.

**Problema central:** ¿cómo integrar la gestión bibliotecaria y la recomendación personalizada de lecturas, conservando la consistencia de la circulación y distinguiendo los datos bibliográficos de la disponibilidad física real?

### 1.2. Propuesta de solución

AlejandrIA es una aplicación web que reúne gestión de usuarios, catálogo, inventario y circulación con un servicio de recomendaciones. La aplicación almacena la información operativa en PostgreSQL; el backend en Go aplica reglas de negocio y consulta un servicio de inferencia en Python para obtener recomendaciones.

La recomendación puede utilizar contenido bibliográfico, señales colaborativas e integración híbrida según el perfil y el flujo disponibles. La disponibilidad de los resultados locales se obtiene del inventario y la circulación de la biblioteca, no de la fuente bibliográfica ni del motor de recomendación.

### 1.3. Usuarios y actores

| Actor | Necesidad principal | Funciones relevantes |
|---|---|---|
| **Lector** | Encontrar libros y administrar su actividad personal. | Consultar catálogo, solicitar préstamos, reservar, pedir renovaciones, valorar libros y recibir recomendaciones. |
| **Bibliotecario** | Mantener la información bibliográfica y atender la circulación. | Gestionar catálogo y ejemplares; entregar y recibir préstamos; decidir solicitudes y renovaciones; atender reservas. |
| **Administrador** | Administrar cuentas y supervisar la operación. | Consultar usuarios, modificar roles y activar o desactivar cuentas; también puede operar como lector y personal. |
| **Responsable técnico o de investigación** | Desplegar, mantener y evaluar el sistema. | Aplicar migraciones, operar los servicios y evaluar las recomendaciones mediante protocolos reproducibles. |
| **Servicio de recomendaciones** | Proporcionar inferencia al backend. | Actor técnico interno que procesa señales y devuelve recomendaciones; no representa a un usuario final. |

Un mismo usuario puede tener varios roles. El bibliotecario necesita además el rol de lector si desea usar funciones personales de lectura; el administrador puede acceder a las funciones de lector según los permisos documentados.

### 1.4. Objetivos

#### Objetivo general

Desarrollar e integrar una biblioteca inteligente que administre recursos bibliográficos y circulación, y facilite el descubrimiento de lecturas mediante recomendaciones personalizadas evaluables.

#### Objetivos específicos

1. Gestionar cuentas y permisos para lectores, bibliotecarios y administradores.
2. Organizar un catálogo de obras, libros o ediciones, autores y géneros, separado del inventario de ejemplares físicos.
3. Registrar solicitudes, préstamos, devoluciones, renovaciones y reservas con reglas de disponibilidad y consistencia transaccional.
4. Permitir que el lector registre preferencias, calificaciones e interacciones para personalizar su experiencia.
5. Integrar recomendaciones por contenido y, cuando corresponda, colaborativas o híbridas, sin confundir los identificadores locales con los externos.
6. Evaluar los métodos de recomendación con datos y protocolos reproducibles, incluyendo métricas de ranking y comparación con un baseline.
7. Facilitar un despliegue reproducible mediante servicios separados, configuración explícita y persistencia en PostgreSQL.

### 1.5. Alcance

#### Incluido

- Registro e inicio de sesión; consulta del perfil y administración de usuarios y roles.
- Consulta y gestión del catálogo bibliográfico: libros, obras, autores y géneros.
- Registro y consulta de ejemplares, su condición y su disponibilidad calculada.
- Solicitudes de préstamo, entrega, devolución, renovación y reservas ordenadas FIFO.
- Preferencias temáticas, valoraciones explícitas e interacciones locales del lector.
- Recomendaciones personales, renovación de resultados y consulta de libros similares.
- Información de disponibilidad local asociada a resultados que tengan correspondencia en el catálogo.
- Procesamiento y evaluación académica del recomendador, incluyendo preparación de datos, particiones y comparación de modelos.
- Interfaz web y operación local mediante frontend, backend Go, PostgreSQL y servicio de recomendaciones FastAPI.

#### Fuera del alcance actual o sujeto a trabajo posterior

- Administración de multas, pagos o cobros.
- Recuperación de contraseña, refresh tokens y revocación individual de tokens de sesión.
- Servicios de notificación o integración con proveedores externos para avisos de reservas.
- Despliegue público listo para producción y garantías de capacidad o disponibilidad bajo carga no medida.
- Un ranking optimizado exclusivamente sobre ejemplares locales disponibles: la integración actual puede devolver resultados externos o sin disponibilidad.
- Reentrenamiento automático del modelo global a partir de cada acción del lector.

### 1.6. Restricciones y reglas del dominio

#### Operativas y funcionales

- Una **obra**, una **edición o libro** y un **ejemplar físico** representan conceptos distintos. La existencia de un libro en el catálogo no implica que haya ejemplares disponibles.
- Solicitar o reservar exige que el libro tenga al menos un ejemplar físico registrado. Una copia prestada puede dar lugar a una reserva en espera.
- Un lector puede tener como máximo **dos préstamos activos**; un préstamo vencido impide solicitar o recibir otro según las reglas de circulación documentadas.
- La entrega inicial se registra por **30 días en UTC**. Una renovación aprobada añade otros 30 días al vencimiento anterior; se permite como máximo una renovación aprobada por préstamo.
- Las reservas se asignan por orden de creación y, ante empate, por identificador. Los lectores inactivos no bloquean la asignación a lectores activos.
- Una reserva lista para recogida mantiene el ejemplar durante **72 horas**. Su expiración y reasignación se realizan mediante el worker o una operación de circulación; no se asume una ejecución exacta al segundo.
- La disponibilidad se calcula a partir de la condición del ejemplar, los préstamos activos y las reservas listas; no debe inferirse de Goodreads.

#### Técnicas y de datos

- El backend de negocio utiliza Go y PostgreSQL; el frontend se comunica con el backend y este consulta el motor de inferencia FastAPI.
- Las migraciones de la base de datos se ejecutan explícitamente; el inicio del backend no las aplica automáticamente.
- Los identificadores externos se conservan como texto y no equivalen a los identificadores locales de PostgreSQL.
- En los datos históricos, un rating `0` significa ausencia de calificación explícita. Las valoraciones locales admitidas son enteros de **1 a 5**.
- El acceso a las operaciones personales se limita al usuario autenticado y los permisos se comprueban según los roles vigentes.
- Una caída o carga inicial del motor de recomendaciones puede impedir obtener recomendaciones, pero no debe impedir por sí misma el funcionamiento del catálogo y la circulación.
- El cálculo local híbrido mediante *fold-in* es **experimental**: un perfil calculado no demuestra calidad de recomendación. Si no está listo o no cumple la política, se utiliza la alternativa por contenido documentada.
- Las estadísticas globales y los datos posteriores al corte de evaluación no deben usarse como características de entrenamiento sin analizar fuga de información. La popularidad del baseline se calcula con entrenamiento.

### 1.7. Criterios de éxito del proyecto

Los siguientes criterios son **metas de aceptación**, no afirmaciones de que una prueba específica se haya ejecutado en este documento.

| ID | Criterio de éxito | Evidencia o forma de verificación |
|---|---|---|
| CE-01 | Un lector puede registrarse, autenticarse y consultar su identidad; las operaciones de personal y administración rechazan usuarios sin permisos. | Pruebas de API con credenciales válidas e inválidas y roles diferentes. |
| CE-02 | El personal puede crear o actualizar un libro y registrar un ejemplar; el catálogo diferencia un registro bibliográfico de una copia física disponible. | Escenario de catálogo e inventario con libro sin copias, copia disponible y copia ocupada. |
| CE-03 | El flujo solicitud → entrega → devolución conserva el historial y evita que un mismo ejemplar tenga dos préstamos activos. | Pruebas funcionales y concurrentes contra PostgreSQL. |
| CE-04 | Las reservas elegibles se atienden en orden FIFO; al cancelar, devolver o procesar un vencimiento se puede reasignar la copia conforme a las reglas. | Escenario con al menos dos lectores, una copia y verificación de estados y orden. |
| CE-05 | El lector puede guardar intereses y valoraciones propias y obtener recomendaciones o una explicación cuando no haya señales suficientes. | Pruebas autenticadas con y sin preferencias o ratings utilizables. |
| CE-06 | Los resultados distinguen disponibilidad local conocida de resultados externos y no presentan Goodreads como inventario físico. | Respuestas comprobadas para libro local disponible, local sin copias y resultado externo. |
| CE-07 | Las funciones bibliotecarias principales siguen operativas cuando el servicio de recomendaciones está indisponible. | Deshabilitar o simular la falla de inferencia; comprobar error controlado en recomendaciones y consulta operativa del catálogo. |
| CE-08 | La evaluación compara los métodos con un baseline bajo un mismo protocolo y reporta al menos Precision@K, Recall@K y NDCG@K, indicando candidatos y limitaciones. | Informe o notebook reproducible con configuración, particiones, métricas y resultados. No se fija aquí un umbral de calidad no acordado. |
| CE-09 | El proyecto puede levantarse siguiendo la documentación con configuración, migraciones y artefactos necesarios explícitos. | Ejecución documentada en un entorno preparado y verificación de salud de los servicios. |

## 2. Requisitos: backlog de historias de usuario

### 2.1. Convenciones de priorización

Se emplea **MoSCoW**:

- **Must:** imprescindible para una versión funcional de la biblioteca.
- **Should:** importante para la experiencia o calidad, pero posterior al núcleo imprescindible.
- **Could:** mejora deseable que puede planificarse después.

El orden dentro de una misma prioridad es orientativo. Las historias se redactan desde el valor para el usuario; la implementación puede requerir varias tareas técnicas y pruebas.

### 2.2. Resumen del backlog

| ID | Historia | Actor | Prioridad |
|---|---|---|---|
| HU-01 | Registrarse como lector | Visitante | Must |
| HU-02 | Iniciar sesión y consultar la identidad | Usuario | Must |
| HU-03 | Administrar roles y estado de cuentas | Administrador | Must |
| HU-04 | Buscar y consultar el catálogo | Usuario autenticado | Must |
| HU-05 | Gestionar información bibliográfica | Bibliotecario | Must |
| HU-06 | Gestionar ejemplares y consultar disponibilidad | Bibliotecario | Must |
| HU-07 | Solicitar un préstamo | Lector | Must |
| HU-08 | Decidir solicitudes y entregar ejemplares | Bibliotecario | Must |
| HU-09 | Registrar una devolución | Bibliotecario | Must |
| HU-10 | Reservar un libro y respetar la cola | Lector | Must |
| HU-11 | Recoger una reserva asignada | Bibliotecario | Must |
| HU-12 | Solicitar y decidir una renovación | Lector y bibliotecario | Should |
| HU-13 | Consultar el historial de circulación | Lector | Should |
| HU-14 | Gestionar preferencias temáticas | Lector | Should |
| HU-15 | Valorar libros | Lector | Should |
| HU-16 | Recibir recomendaciones personales | Lector | Should |
| HU-17 | Generar otra tanda de recomendaciones | Lector | Should |
| HU-18 | Consultar libros similares | Usuario autenticado | Should |
| HU-19 | Registrar y consultar interacciones | Lector | Could |
| HU-20 | Evaluar y comparar recomendaciones | Responsable de investigación | Should |
| HU-21 | Operar y desplegar el sistema | Responsable técnico | Should |

### 2.3. Historias y criterios de aceptación

#### HU-01 — Registro de lector · Must

**Como** visitante, **quiero** crear una cuenta de lector, **para** utilizar las funciones personales de la biblioteca.

**Criterios de aceptación:**

- Dado un correo, nombre y contraseña válidos, cuando envío el registro, se crea una cuenta con rol lector.
- Dado un correo ya registrado, cuando intento registrarlo de nuevo, se rechaza la operación sin crear otra cuenta.
- La contraseña se almacena como hash y no se devuelve en la respuesta. El registro público no permite elegir roles ni un ID de usuario.

#### HU-02 — Inicio de sesión e identidad · Must

**Como** usuario, **quiero** iniciar sesión y consultar mi identidad, **para** acceder a las funciones autorizadas para mi cuenta.

**Criterios de aceptación:**

- Con credenciales válidas de una cuenta activa se obtiene un token de acceso.
- Con credenciales incorrectas o una cuenta desactivada se rechaza el acceso.
- Con un token válido se puede consultar el perfil propio sin recibir el hash de la contraseña.

#### HU-03 — Administración de cuentas · Must

**Como** administrador, **quiero** consultar usuarios y gestionar sus roles y estado, **para** controlar el acceso a la biblioteca.

**Criterios de aceptación:**

- Un administrador puede consultar la lista paginada de usuarios, reemplazar los roles de una cuenta y cambiar su estado activo.
- Un lector o bibliotecario sin rol de administrador no puede realizar estas operaciones.
- Al desactivar una cuenta, las peticiones autenticadas posteriores de esa cuenta son rechazadas.

#### HU-04 — Consulta del catálogo · Must

**Como** usuario autenticado, **quiero** buscar y consultar libros, **para** identificar lecturas de mi interés.

**Criterios de aceptación:**

- La consulta permite listar libros de forma paginada y filtrar por título, autor o género.
- El detalle muestra la información bibliográfica disponible y sus relaciones con autores y géneros.
- El resultado distingue el libro del número de ejemplares y su disponibilidad local.

#### HU-05 — Gestión bibliográfica · Must

**Como** bibliotecario, **quiero** crear y mantener libros, obras, autores y géneros, **para** conservar actualizado el catálogo.

**Criterios de aceptación:**

- El personal puede crear y actualizar un libro y sus relaciones con autores y géneros.
- El rol de participación de un autor se conserva; no se asume que todas las personas relacionadas sean autores principales.
- Una eliminación que contradiga las referencias o el historial existente se rechaza; un lector sin permisos no puede modificar el catálogo.

#### HU-06 — Ejemplares y disponibilidad · Must

**Como** bibliotecario, **quiero** gestionar ejemplares físicos, **para** conocer cuáles pueden circular.

**Criterios de aceptación:**

- El personal puede registrar y actualizar la condición, el código de inventario y la ubicación de una copia.
- La consulta distingue ejemplares disponibles, prestados, reservados y no circulantes según la información operativa.
- No se permite retirar de circulación un ejemplar ocupado mediante una actualización incompatible.

#### HU-07 — Solicitud de préstamo · Must

**Como** lector, **quiero** solicitar un libro, **para** que el personal gestione su entrega.

**Criterios de aceptación:**

- Un lector activo y elegible puede crear una solicitud pendiente para un libro con ejemplares registrados.
- La solicitud pendiente no asigna una copia ni crea todavía un préstamo activo.
- Se rechaza una solicitud pendiente duplicada para la misma cuenta y libro, así como una solicitud que incumpla las reglas de elegibilidad.

#### HU-08 — Decisión y entrega de préstamo · Must

**Como** bibliotecario, **quiero** rechazar una solicitud o entregar una copia elegible, **para** gestionar la circulación con control de disponibilidad.

**Criterios de aceptación:**

- El personal puede rechazar una solicitud pendiente proporcionando el motivo requerido.
- Al entregar una copia válida, la solicitud se aprueba y se crea el préstamo en una transacción, con plazo inicial de 30 días.
- La entrega se rechaza si la copia no corresponde al libro, no es elegible o el lector incumple las reglas; un mismo ejemplar no queda en dos préstamos activos.

#### HU-09 — Devolución · Must

**Como** bibliotecario, **quiero** registrar la devolución de un ejemplar, **para** conservar el historial y permitir su siguiente uso.

**Criterios de aceptación:**

- El personal puede registrar la recepción de un préstamo activo con fecha y usuario responsable.
- El préstamo devuelto deja de contar como activo y permanece en el historial.
- Si hay una reserva elegible en espera, la devolución desencadena la reconciliación y asignación según FIFO.

#### HU-10 — Reserva y cola FIFO · Must

**Como** lector, **quiero** reservar un libro con ejemplares, **para** esperar mi turno cuando no pueda obtener una copia inmediatamente.

**Criterios de aceptación:**

- La reserva queda en espera o lista según exista una copia elegible y se respeten las reservas anteriores.
- El sistema atiende a los lectores activos por fecha de creación e ID; no permite reservas activas duplicadas de la misma cuenta y libro.
- Una reserva lista tiene un plazo de recogida de 72 horas; su cancelación o expiración permite reconciliar y reasignar la copia.

#### HU-11 — Recogida de reserva · Must

**Como** bibliotecario, **quiero** entregar una reserva lista, **para** convertirla en un préstamo del lector correspondiente.

**Criterios de aceptación:**

- Solo el personal puede registrar la recogida de una reserva lista y vigente con ejemplar coincidente.
- La recogida crea o reutiliza la solicitud correspondiente, genera el préstamo y marca la reserva como cumplida en una misma transacción.
- Si el plazo expiró o la copia ya no es elegible, se rechaza la entrega y no se crea un préstamo parcial.

#### HU-12 — Renovación de préstamo · Should

**Como** lector, **quiero** solicitar una renovación y que el personal la decida, **para** ampliar el tiempo de lectura cuando las reglas lo permitan.

**Criterios de aceptación:**

- El propietario puede solicitar la renovación antes del vencimiento; crearla no cambia inmediatamente la fecha de entrega.
- Si el personal la aprueba y se cumplen las reglas, el vencimiento aumenta 30 días desde la fecha anterior; el rechazo conserva el vencimiento.
- Se impide aprobar una segunda renovación o una renovación incompatible con reservas de otros lectores o con préstamos vencidos del solicitante.

#### HU-13 — Historial de circulación · Should

**Como** lector, **quiero** consultar mis solicitudes, préstamos, renovaciones y reservas, **para** conocer su estado e historial.

**Criterios de aceptación:**

- El lector autenticado puede consultar sus propios registros de circulación de forma paginada.
- Un lector no puede consultar los registros privados de otro lector; el personal puede consultar los registros autorizados para su operación.
- Las consultas no cambian estados ni ejecutan la expiración o asignación de reservas.

#### HU-14 — Preferencias temáticas · Should

**Como** lector, **quiero** seleccionar o retirar géneros de interés, **para** proporcionar señales al recomendador.

**Criterios de aceptación:**

- El lector puede consultar, reemplazar o vaciar sus propias preferencias.
- Se rechazan géneros inexistentes y entradas duplicadas; no se permite cambiar preferencias de otra cuenta.
- Las preferencias guardadas quedan disponibles para una solicitud posterior de recomendaciones.

#### HU-15 — Valoración de libros · Should

**Como** lector, **quiero** crear, modificar o eliminar mi calificación de un libro, **para** expresar mis gustos.

**Criterios de aceptación:**

- Solo se aceptan valoraciones enteras de 1 a 5 para un libro existente.
- Existe como máximo una valoración vigente por usuario y libro; actualizarla conserva su fecha de creación y actualiza su modificación.
- El lector solo puede gestionar sus propias valoraciones. Un préstamo, clic o favorito no se convierte automáticamente en estrellas.

#### HU-16 — Recomendaciones personales · Should

**Como** lector, **quiero** recibir recomendaciones basadas en mis señales disponibles, **para** descubrir libros relevantes para mí.

**Criterios de aceptación:**

- Con señales utilizables y el motor disponible se devuelve una lista de hasta el límite solicitado, con sus metadatos y método o procedencia según el contrato.
- Si faltan señales utilizables o coincidencias positivas, se muestra un estado explicativo en lugar de fingir personalización.
- Para resultados locales se muestra la disponibilidad calculada; para resultados externos no se inventa disponibilidad.
- Si el perfil híbrido local no está listo o no es aplicable, se usa la alternativa documentada basada en contenido. El híbrido local se identifica como experimental.

#### HU-17 — Renovación de recomendaciones · Should

**Como** lector, **quiero** pedir otra tanda de recomendaciones, **para** explorar alternativas sin repetir inmediatamente las ya mostradas.

**Criterios de aceptación:**

- La generación de una nueva tanda excluye las valoraciones locales, los libros prestados al usuario y las exposiciones recientes según la política vigente.
- El historial de exposiciones se conserva por cuenta y solo se actualiza tras una generación exitosa.
- Si no quedan coincidencias positivas elegibles, se informa el agotamiento sin rellenar con resultados arbitrarios; ante un error se conserva una respuesta controlada.

#### HU-18 — Libros similares · Should

**Como** usuario autenticado, **quiero** consultar libros similares a uno del catálogo, **para** explorar lecturas relacionadas.

**Criterios de aceptación:**

- La consulta parte de un libro local y utiliza su identificador externo exacto cuando existe.
- Los resultados muestran datos bibliográficos y, cuando haya correspondencia local, información de disponibilidad.
- Si el libro no existe o no tiene correspondencia compatible, se informa el error correspondiente en lugar de buscarlo por título como sustituto.

#### HU-19 — Interacciones personales · Could

**Como** lector, **quiero** registrar y consultar acciones sobre libros, **para** conservar mi actividad y facilitar funciones como favoritos.

**Criterios de aceptación:**

- El lector puede registrar tipos de interacción permitidos sobre libros existentes y consultar sus propios eventos paginados.
- Los eventos pertenecen a la identidad autenticada; no se permite escoger otra cuenta en el cuerpo de la petición.
- Interacciones repetidas se conservan como eventos separados; no se presentan como valoraciones explícitas.

#### HU-20 — Evaluación del recomendador · Should

**Como** responsable de investigación, **quiero** evaluar los métodos frente a un baseline, **para** interpretar su calidad y limitaciones.

**Criterios de aceptación:**

- Los métodos comparados utilizan el mismo protocolo, usuarios, candidatos, definición de relevancia y exclusiones para cada comparación.
- Se reportan Precision@K, Recall@K y NDCG@K, junto con configuración, particiones y tamaño o universo de candidatos.
- Los parámetros se seleccionan con validación y el conjunto de prueba se reserva para la evaluación final; se documentan limitaciones y posibles fugas.
- No se afirma superioridad del híbrido local experimental sin evidencia. El primer piloto min-max no demostró una mejora en prueba; la [evaluación posterior de vecinos + RRF](mejora_metricas_ranking.md) mejoró el Top-10 por edición bajo su protocolo y documenta los límites de ese resultado.

#### HU-21 — Despliegue reproducible · Should

**Como** responsable técnico, **quiero** instalar y verificar los servicios con instrucciones reproducibles, **para** operar la aplicación en un entorno preparado.

**Criterios de aceptación:**

- La documentación identifica variables de configuración, artefactos necesarios y los servicios frontend, backend, base de datos y recomendaciones.
- En una base nueva, las migraciones se ejecutan mediante un paso explícito y el backend no las ejecuta automáticamente al arrancar.
- Se dispone de verificaciones de salud para los servicios; la falta del motor se informa sin presentar como fallida toda la gestión bibliotecaria.

### 2.4. Dependencias entre historias

- **Identidad y permisos:** HU-01 y HU-02 habilitan las operaciones personales; HU-03 gestiona permisos administrativos.
- **Catálogo e inventario:** HU-05 precede a la creación de ejemplares de HU-06; HU-04 permite consultarlos.
- **Circulación:** HU-07 y HU-06 habilitan la entrega de HU-08; la devolución HU-09 y las reservas HU-10 alimentan la reasignación y recogida HU-11. HU-12 y HU-13 complementan el flujo.
- **Personalización:** HU-14 y HU-15 aportan señales a HU-16; HU-17 amplía la experiencia de recomendaciones y HU-18 consulta similitud para un libro.
- **Evaluación y operación:** HU-20 verifica la calidad bajo un protocolo explícito; HU-21 prepara el entorno necesario para operar los servicios.

## 3. Fuentes consultadas

- [README principal](../README.md): visión general, componentes y estado académico del proyecto.
- [Contrato funcional del backend](backend/api.md): roles, endpoints, circulación, estados y concurrencia.
- [Modelo relacional](database/modelo_relacional.md): entidades, integridad y reglas de circulación.
- [Componentes del backend](backend/componentes_c3.md): responsabilidades de controladores, servicios y repositorios.
- [Integración de recomendaciones](backend/recomendaciones.md): correspondencias bibliográficas, disponibilidad y límites de integración.
- [Renovación de recomendaciones](backend/renovacion_recomendaciones.md): exclusiones y persistencia de exposiciones.
- [Fold-in local experimental](backend/fold_in_local.md): política, procesamiento y limitaciones de evaluación más recientes para cuentas locales.
- [Despliegue con Docker Compose](docker-compose.md) y [frontend](../alejandria-frontend/README.md): operación y rutas de la aplicación.

Algunas páginas de integración describen iteraciones anteriores; para la renovación y el *fold-in* se priorizan sus documentos específicos, más recientes. Los criterios académicos propuestos deben acordarse y verificarse con los interesados antes de declararlos cumplidos.
