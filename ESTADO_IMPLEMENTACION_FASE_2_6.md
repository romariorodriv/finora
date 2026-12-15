# Estado de implementación de Sarela · Fases 2 y 6

## Hito 1 · Persistencia

**Completado el 11 de diciembre de 2026.** Spring Boot conserva las tareas, los intentos y el historial de eventos en PostgreSQL. La migración sigue la convención SQL manual de `backend/sql` y se aplica antes de iniciar el backend con Hibernate en modo `validate`.

- `backend/sql/V2_9__agent_tasks.sql` crea `agent_tasks`, `agent_task_runs` y `agent_task_events`, con índices, restricciones de estado e integridad referencial.
- `backend/src/main/java/com/finora/app/agents/tasks/` contiene tres entidades JPA, sus repositorios, el estado del ciclo de vida y el servicio transaccional. El historial se consulta por propietario y con paginación.
- `backend/sql/verify_agent_tasks.sql`, `AgentTaskServiceTest.java` y `AccountDeletionIntegrationTest.java` verifican la migración, el aislamiento, el historial, las transiciones concurrentes y el borrado.

El servicio toma la identidad del principal numérico que utiliza Spring Security. Las operaciones aplican el filtro de propietario en los repositorios. Las tareas de otro usuario devuelven la misma respuesta que un identificador inexistente, incluso para un administrador. PostgreSQL exige que una tarea relacionada comparta propietario y que cualquier intento asociado a un evento pertenezca a la misma tarea.

Una transición escribe el estado, el intento correspondiente y el evento en una sola transacción. El bloqueo de la fila serializa transiciones concurrentes y un índice único parcial protege el intento activo. El estado operativo y el resultado se conservan por separado, de modo que una tarea completada puede guardar un resultado parcial. Las claves foráneas eliminan tareas, intentos y eventos al eliminar la cuenta. La creación usa el mismo bloqueo de usuario que el servicio de eliminación.

El Hito 1 dejó listo el servicio interno de persistencia. Las políticas de retención por antigüedad quedan pendientes de definición para el historial activo.

## Verificación

- `mvn -B -o verify` en `backend` con el entorno de pruebas H2. 168 pruebas aprobadas y JAR generado.
- `psql -X -d <base_local_vacía> -f backend/sql/verify_agent_tasks.sql` en PostgreSQL 17.4. La prueba aplica dos veces la migración y comprueba restricciones y borrado en cascada.
- `AgentTaskServiceTest` en PostgreSQL 17.4 con la migración aplicada y `spring.jpa.hibernate.ddl-auto=validate`. Cuatro pruebas de servicio, incluidas dos transiciones simultáneas sobre la misma tarea.

Para repetir la prueba del servicio, utilizar una base desechable con el esquema del backend y aplicar `backend/sql/V2_9__agent_tasks.sql` mediante `psql`. Desde `backend` ejecutar:

```sh
mvn -B test -Dtest=AgentTaskServiceTest \
  -Dspring.datasource.url=jdbc:postgresql://127.0.0.1:5432/sarela_pruebas \
  -Dspring.datasource.username=sarela_test \
  -Dspring.jpa.hibernate.ddl-auto=validate
```

Para preparar el esquema de una base vacía de pruebas, ejecutar la misma prueba una vez con `ddl-auto=create`. En esa base desechable, eliminar las tres tablas generadas para el hito en orden de dependencias, aplicar la migración de verdad y repetir la prueba con `validate`.

## Hito 2 · Ejecución durable

Spring Boot registra las solicitudes de Credit y Debt en las tablas del Hito 1. FastAPI arranca el worker al iniciar el servicio y despacha cada intento a un especialista registrado. El trabajo continúa independientemente de la petición HTTP del usuario. Se conservan las rutas públicas de inicio y consulta, los identificadores de 32 caracteres y los estados que usa el cliente.

- `backend/sql/V2_10__agent_task_queue.sql` incorpora la disponibilidad programada, los leases y las claves de idempotencia al esquema existente.
- `DurableTaskQueue.java` y `AgentTaskWorkerController.java` implementan adquisición, heartbeat, finalización y cancelación. En PostgreSQL una transacción coordina admisión global y por usuario, con `FOR UPDATE SKIP LOCKED` y un bloqueo consultivo para los cupos.
- `agent_service/core/worker.py` consume la cola mediante HTTP interno y ejecuta los agentes existentes. El worker confirma su lease antes de empezar y cancela la ejecución al perderlo. El servicio de tareas en RAM se retiró.
- Los controladores públicos gestionan la propiedad y permiten cancelar con `DELETE /api/v1/agents/{credit|debt}/jobs/{id}`. `Idempotency-Key` permite repetir un alta y recuperar su ID, incluso después de finalizar. Una solicitud sin clave devuelve la misma tarea activa si coincide el objetivo.
- Un lease vencido cierra el intento anterior y permite reintentar con otro ID de ejecución. Cada escritura comprueba el intento, el worker y la vigencia. Una finalización ya aceptada puede reenviarse con el mismo cuerpo y conserva un solo resultado y evento.
- El motor de búsqueda y el navegador conservan el flujo de la Fase 1.2. La ruta pública `application-execute` devuelve `EXECUTION_DISABLED`.

El worker ejecuta con semántica de **al menos una vez**. Una lectura externa que ya empezó puede terminar mientras se detecta una interrupción. El backend rechaza los intentos de publicar cambios con un lease expirado, cancelado o reemplazado. El progreso disponible durante la ejecución es la actividad del intento. Tras un reinicio la investigación vuelve a ejecutar el objetivo completo. La persistencia y recuperación de etapas corresponde al Hito 3. Las investigaciones que estaban únicamente en la RAM del servicio anterior deben terminar antes del cambio de versión si se desean conservar.

### Pruebas del Hito 2

- Java con `mvn -B -o verify`. 173 pruebas de la suite y JAR del backend.
- PostgreSQL 17.4 desechable con V2_9 y V2_10 aplicadas y `ddl-auto=validate`. Nueve pruebas de `AgentTaskServiceTest` y `DurableTaskQueueTest` verifican intentos concurrentes, cupos, expiración, reintentos, cancelación, aislamiento e idempotencia. V2_10 se aplicó dos veces.
- Python con `python -B -m unittest discover -t . -s agent_service`. 59 pruebas que incluyen pérdida de lease y reenvío de la finalización.
- Angular con 75 pruebas en ChromeHeadless y compilación de producción con prerender.
- `python -B frontend/scripts/test-credit-integration.py` en Chromium y con `--webkit` en WebKit móvil. La prueba conecta Angular, Spring Boot y FastAPI con páginas y modelo sintéticos. El escenario de Debt cierra la solicitud, interrumpe el primer worker tras la adquisición y verifica que otro worker completa la tarea.

### Configuración y entrega manual

1. En staging, respaldar la base y aplicar `backend/sql/V2_10__agent_task_queue.sql` después de V2_9. Arrancar Spring Boot con `ddl-auto=validate`.
2. Configurar `SARELA_TASK_WORKER_KEY` con el mismo secreto dedicado en Java y Python. Configurar en Python `SARELA_TASK_BACKEND_URL` con el origen interno de Spring Boot. Se admite HTTP en loopback y HTTPS para los demás orígenes. La clave existente `SARELA_AGENT_INTERNAL_KEY` sigue protegiendo las llamadas de Java a FastAPI.
3. Ajustar, si corresponde, `SARELA_TASK_GLOBAL_CONCURRENCY` y `SARELA_TASK_USER_CONCURRENCY` en Java. Los valores iniciales son 1 y 1. `SARELA_TASK_WORKER_SLOTS` en Python comienza en 1 por proceso.
4. El lease inicial dura 30 segundos y se renueva aproximadamente cada 10. `SARELA_TASK_LEASE_SECONDS`, `SARELA_TASK_MAX_ATTEMPTS`, `SARELA_TASK_RETRY_SECONDS` y `SARELA_TASK_MAX_RETRY_SECONDS` se configuran en Java. Los valores iniciales son 30 segundos, 3 intentos, 5 segundos de espera inicial y 60 segundos de tope.
5. Validar una tarea real de solo lectura en staging y verificar una cancelación. Para revertir, usar las versiones anteriores compatibles de Java y Python juntas y conservar las tablas aditivas. Mantener el contrato del worker en la red de servicio.

Hitos completados · 1 y 2. Base del Hito 2 · `52e6b80`. El SHA de esta entrega se obtiene con `git log -1 --format=%h -- ESTADO_IMPLEMENTACION_FASE_2_6.md`.

## Hito 3 · Checkpoints y presupuestos persistentes

La migración `backend/sql/V2_11__agent_task_checkpoints.sql` añade un estado versionado a los intentos existentes. Spring Boot confirma escrituras bajo el bloqueo de la tarea y comprueba el worker, el intento, la vigencia del lease y la revisión. Un reenvío de la última escritura con el mismo identificador y contenido se confirma sin incrementar la revisión. El siguiente intento recibe el último estado confirmado junto con el objetivo original y el tiempo acumulado de ejecución. El esquema admite tareas anteriores a esta migración con estado de investigación vacío.

Credit guarda las consultas y referencias por tanda, los candidatos antes de navegar, la evidencia y los formularios después de cada inspección, y el resultado antes de finalizar la tarea. El plan conserva las acciones pendientes y los datos ya revisados. Si se interrumpe una tanda de búsqueda o una inspección antes de su confirmación, esa unidad de trabajo puede repetirse. El navegador abre contextos nuevos para las inspecciones pendientes. Los checkpoints contienen datos JSON y se eliminan con su tarea mediante las claves foráneas existentes. Debt continúa usando la misma cola persistente y `application-execute` sigue deshabilitado.

FastAPI confirma la reserva antes de cada llamada al proveedor y registra el consumo al terminar. En un intento de reemplazo, las reservas pendientes se convierten en llamadas interrumpidas y su estimación se descuenta del presupuesto. El límite de llamadas y los límites operativos de tokens, búsquedas y tiempo se conservan. El saldo de tokens utiliza las cifras reportadas cuando existen y las reservas en los demás casos. El proveedor puede reportar más tokens que los estimados. El costo se estima con tarifas configuradas y figura como no disponible cuando hay consumo incierto o faltan tarifas o dimensiones de uso. El tiempo incluye los intervalos de ejecución hasta el fin de cada intento o la expiración de su lease y excluye la espera en cola. La recuperación sigue sujeta al máximo de intentos.

### Verificación local

- Python con `python -B -m unittest discover -t . -s agent_service`. 63 pruebas que incluyen reservas concurrentes, pérdida de respuesta, recuperación de evidencia, consumo pendiente y reenvío del resultado.
- Java con `mvn -B -o verify`. 174 pruebas y JAR generado.
- PostgreSQL 17.4 desechable con V2_9, V2_10 y V2_11 aplicadas y `ddl-auto=validate`. 10 pruebas de `AgentTaskServiceTest` y `DurableTaskQueueTest`. V2_11 se aplicó dos veces y se comprobó la recuperación de estado, el rechazo de escrituras de intentos vencidos y cancelados y la idempotencia.
- Angular con 75 pruebas en Chrome Headless, compilación de producción y validaciones de SEO y prerender.
- `python -B frontend/scripts/test-credit-integration.py` en Chromium y con `--webkit` en WebKit móvil. El escenario de Credit interrumpe FastAPI tras confirmar una inspección y una reserva. El intento siguiente conserva esa evidencia y contabiliza la reserva sin repetir la búsqueda ni la inspección confirmada.

### Aplicación en staging y rollback

1. Respaldar PostgreSQL antes de migrar, por ejemplo con `pg_dump --format=custom --file=sarela-pre-hito3.dump` usando la conexión de staging. Verificar que el respaldo se puede leer con `pg_restore --list sarela-pre-hito3.dump`.
2. Dejar terminar el trabajo activo antes de detener los workers de FastAPI. Aplicar V2_11 después de V2_10 con `psql -X -v ON_ERROR_STOP=1 -f backend/sql/V2_11__agent_task_checkpoints.sql`. Iniciar Spring Boot con `ddl-auto=validate` y después FastAPI con la misma credencial interna del Hito 2.
3. Validar en staging que el resultado de Credit se guarda después de reiniciar un worker y comprobar la cancelación. Los parámetros de Lightsail y la configuración de Angular, S3 y CloudFront pueden conservarse para este hito.
4. Para revertir, detener los workers y volver a desplegar juntos Spring Boot y FastAPI del Hito 2. Conservar las columnas aditivas. La pareja del Hito 2 volverá a investigar desde el objetivo cuando recupere una tarea. Reservar la restauración del respaldo para una recuperación de base de datos, ya que revertiría también escrituras posteriores al respaldo.

Hitos completados · 1, 2 y 3. Base del Hito 3 · `a2032b1`. El SHA de la entrega se obtiene con `git log -1 --format=%h -- ESTADO_IMPLEMENTACION_FASE_2_6.md`. Queda pendiente la validación en staging sobre PostgreSQL 16 y el despliegue del Hito 3.

## Hito 4 · Motor de memoria y recuperación contextual

La base del Hito 4 es el commit local `04e210e`. Se verificó el almacenamiento y la recuperación de checkpoints y presupuestos del Hito 3. Los avances se recuperan por unidad confirmada y una operación interrumpida puede volver a ejecutarse. El historial remoto consultado conserva los hitos 1 y 2 y la validación de staging sigue pendiente.

La migración `backend/sql/V2_12__agent_memory.sql` añade preferencias explícitas con borrado por cuenta, conocimiento público versionado e índices de recuperación. La memoria operativa lee el checkpoint y presupuesto del último intento. La memoria episódica consulta tareas, resultados y eventos existentes. La recuperación limita los registros y el tamaño del contexto y devuelve candidatos cuando varias investigaciones coinciden.

Credit consulta el contexto mediante el lease y conserva el descubrimiento dinámico. Puede reutilizar evidencia vigente, vuelve a verificar fuentes cuando corresponde y vincula una nueva tarea a la investigación seleccionada por el usuario. Las preferencias pueden guardarse, actualizarse y eliminarse por API. Debt conserva su ejecución y puede consultar su propio historial a través del contrato compartido. Los resultados individuales, las conversaciones y los perfiles financieros quedan en sus estructuras de origen. La coordinación conversacional y la interfaz de memoria pertenecen a hitos posteriores. `application-execute` sigue deshabilitado.

Las instrucciones de integración, vigencia y rollback están en [Motor de memoria de Sarela](docs/AGENT_MEMORY.md).

### Verificación del Hito 4

- Java con `mvn -B -o verify`. 179 pruebas y JAR generado.
- PostgreSQL 16.16 y 17.4 desechables con V2_9 a V2_12 y `ddl-auto=validate`. 15 pruebas de integración por versión. V2_12 se aplicó dos veces.
- Python con `python -B -m unittest discover -t . -s agent_service`. 64 pruebas.
- Angular con 75 pruebas en Chrome Headless. Las pruebas de navegador en Chromium y WebKit verifican Credit, Debt y recuperación tras la interrupción de FastAPI.
- El escenario `--memory-postgres` en PostgreSQL 16.16 recuperó el resultado histórico y el presupuesto después de reiniciar Spring Boot y FastAPI, conservó el objetivo anterior al vincular otro y reutilizó evidencia pública entre dos cuentas aisladas.

Quedan pendientes staging y despliegue. El SHA de la entrega local se obtiene con `git log -1 --format=%h -- ESTADO_IMPLEMENTACION_FASE_2_6.md`.

## Hito 5 · Coordinación y persistencia
Base e41ef05. Implementados agent_service/core/brain.py, registro de especialistas, API interna, BrainController, BrainActions, BrainInterpreter, BrainConversation, ActivityController y V2_13. Se reutilizan la cola, los leases y el contexto del Hito 4. No se cambió producción.
Pasaron 68 pruebas Python, tres de BrainIntegrationTest sobre PostgreSQL 16.16 y el escenario --memory-postgres con dos cuentas, reinicio, cambio de monto y Debt. Siguiente paso, verificar las suites completas y documentar antes del commit de H5.
Cierre H5. mvn -B -o verify con JDK 25 y destino 21, 182 pruebas aprobadas. Python 68 aprobadas. Sin bloqueos locales. Siguiente acción, integrar el dashboard Angular. Obtener el SHA con git log -1 --format=%h -- REPORTE_HITO_5_SARELA_BRAIN.md.

## Hito 6 · Dashboard integrado
Base local 4c79705. Se integraron workspace.component, brain/, icon.component y test-credit-integration.py. El historial y la actividad usan las API de H5. El primer build y las pruebas integradas de Chromium y WebKit pasaron. Una prueba de navegación de Angular detectó que el acceso a Credit debía abrir directamente el especialista. Se corrigió conservando la prueba. Siguiente acción, verificar el índice aislado sin los dos archivos locales de Credit y ejecutar QA pública.

### Cierre local del Hito 6

Entrega aislada con git checkout-index. Se aprobaron 81 pruebas Angular, build, QA de dominio, legal, marca, SEO, prerender, páginas públicas y navegador. Chromium y WebKit móvil verificaron conversación, recarga y resultado en Credit. PostgreSQL 16.16 pasó 18 pruebas de tareas, memoria, cola y Brain con validate y el escenario --memory-postgres. Instancia desechable detenida. Capturas en docs/hito6 y resultados en REPORTE_HITO_6_DASHBOARD_GENERAL.md.
Mis finanzas queda visible. Gmail conserva la bandera previa. Sin errores bloqueantes conocidos en estas pruebas. Faltan staging, validación con proveedores reales, OAuth, teclado físico/virtual, carga y comprobaciones de recuperación, aislamiento y costes en producción.
Último commit anterior 4c79705. Identificar el cierre exacto mediante git log -1 --format=%H -- REPORTE_HITO_6_DASHBOARD_GENERAL.md. Siguiente acción, revisar la entrega y preparar staging con DESPLIEGUE_SARELA_H5_H6.md cuando se autorice. No se publicó ni se inició el Hito 7.

## Evolución local desde 0a7bfae

| Hito | Resultado y alcance comprobable |
| --- | --- |
| 5 | Contexto limitado y generación condicionada al proveedor. Faltan evaluación conversacional real y cobertura completa de herramientas. |
| 6.1 | Debt deshabilitado por defecto en los accesos públicos. Se preservan código, pruebas y datos. |
| 7.1 | Rangos y evidencias visibles, información secundaria plegable y capturas reales de la aplicación con datos de prueba. Queda validar con usuarios. |
| 7.2 | Requisitos de formularios web y respuesta laboral cifrada. Faltan otros tipos de requisitos y canales verificados. |
| 8 | Alcance individual, caducidad, revocación y controles de propietario en simulación. Pendientes revisión jurídica y políticas para datos reales. |
| 8.1 | Cola durable y formulario con receptor local. Sin proveedor real autorizado. Correo, WhatsApp y API solo tienen pruebas de contrato con transporte simulado. |
| 8.1.1 | [Parte 1](AVANCE_HITO_8_1_1_PARTE_1.md) y [Parte 2](REPORTE_HITO_8_1_1_ESTABILIZACION.md) validadas localmente. Abierto para evaluación real de OpenAI, réplica y auditoría independiente de producción. 8.2 sin iniciar. |

Las migraciones V2_14 a V2_16 se ejecutaron en bases desechables PostgreSQL 16.16 y 18.6. El ejercicio de DDL usó un esquema mínimo con app_users y migraciones de tareas y conversaciones. El escenario integral utilizó otra base con esquema generado por Hibernate. No demuestra la actualización de una réplica completa de producción.

El flujo --actions pasó en ambos motores con dos turnos de Brain, investigación sintética, requisito laboral guardado y recuperado, decisión autenticada, formulario local, referencia y visualización en Chromium y WebKit móvil. La prueba autoriza desde la API. Falta validar todo el recorrido por clics y la recuperación ante todos los puntos de caída.

Ver [informe de ejecución](REPORTE_HITO_8_1_ACTION_ENGINE.md) y [despliegue](DESPLIEGUE_SARELA_H5_H8_1.md). No se realizó push, publicación ni despliegue.
