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

La siguiente acción, cuando se solicite el Hito 3, será incorporar checkpoints y presupuesto persistente al intento vigente.
