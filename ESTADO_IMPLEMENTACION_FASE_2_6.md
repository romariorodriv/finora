# Estado de implementación de Sarela · Fases 2 y 6

## Hito 1 · Persistencia

**Completado el 11 de diciembre de 2026.** Spring Boot conserva las tareas, los intentos y el historial de eventos en PostgreSQL. La migración sigue la convención SQL manual de `backend/sql` y se aplica antes de iniciar el backend con Hibernate en modo `validate`.

- `backend/sql/V2_9__agent_tasks.sql` crea `agent_tasks`, `agent_task_runs` y `agent_task_events`, con índices, restricciones de estado e integridad referencial.
- `backend/src/main/java/com/finora/app/agents/tasks/` contiene tres entidades JPA, sus repositorios, el estado del ciclo de vida y el servicio transaccional. El historial se consulta por propietario y con paginación.
- `backend/sql/verify_agent_tasks.sql`, `AgentTaskServiceTest.java` y `AccountDeletionIntegrationTest.java` verifican la migración, el aislamiento, el historial, las transiciones concurrentes y el borrado.

El servicio toma la identidad del principal numérico que utiliza Spring Security. Las operaciones aplican el filtro de propietario en los repositorios. Las tareas de otro usuario devuelven la misma respuesta que un identificador inexistente, incluso para un administrador. PostgreSQL exige que una tarea relacionada comparta propietario y que cualquier intento asociado a un evento pertenezca a la misma tarea.

Una transición escribe el estado, el intento correspondiente y el evento en una sola transacción. El bloqueo de la fila serializa transiciones concurrentes y un índice único parcial protege el intento activo. El estado operativo y el resultado se conservan por separado, de modo que una tarea completada puede guardar un resultado parcial. Las claves foráneas eliminan tareas, intentos y eventos al eliminar la cuenta. La creación usa el mismo bloqueo de usuario que el servicio de eliminación.

El Hito 1 deja listo el servicio interno de persistencia. La integración con el flujo operativo actual comienza en el Hito 2. Las políticas de retención por antigüedad quedan pendientes de definición para el historial activo.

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

## Entrega y reanudación

- Hitos completados en el plan maestro actual · Hito 1.
- Bloqueos del Hito 1 · ninguno.
- Entrega manual futura · respaldar PostgreSQL, aplicar primero la migración en staging y verificar el arranque con `validate`. Para revertir el backend, volver al artefacto anterior y conservar las tablas aditivas.
- Commit del hito · `feat: persist agent tasks in PostgreSQL`. Consultar el SHA con `git log -1 --format=%h -- ESTADO_IMPLEMENTACION_FASE_2_6.md`. Base de trabajo anterior · `0b85ebf`.
- Siguiente acción, cuando se solicite el Hito 2 · conectar la ejecución durable con el servicio de tareas y probar adquisición, interrupción y recuperación.
