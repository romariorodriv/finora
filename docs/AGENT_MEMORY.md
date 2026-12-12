# Motor de memoria de Sarela

Spring Boot autentica y selecciona el contexto. FastAPI lo recibe mediante el contrato interno del intento vigente. PostgreSQL conserva las preferencias autorizadas y la evidencia pública. El historial y la memoria operativa se leen de las tareas, intentos, eventos y checkpoints existentes.

## Contrato para los agentes y Sarela Brain

| Operación | Contrato |
| --- | --- |
| Seleccionar contexto | `POST /api/v1/agents/memory/context`. Requiere `agent` y admite `purpose`, `amount`, `text`, `from` y `to`. Propósito y monto precisos se admiten para Credit. El texto usa coincidencias deterministas sobre el objetivo. Las fechas son instantes ISO 8601. |
| Resolver ambigüedad | La respuesta devuelve `NONE`, `MATCH` o `AMBIGUOUS` y un máximo de seis candidatos. Una respuesta ambigua requiere selección del usuario antes de abrir o vincular una investigación. |
| Abrir una investigación anterior | `GET /api/v1/agents/memory/tasks/{id}`. Solo el dueño puede leer el objetivo, resultado, fechas, calidad, último intento y hasta 12 eventos recientes. |
| Consultar memoria operativa | `GET /api/v1/agents/memory/tasks/{id}/working`. Lee el objetivo, estado, revisión, checkpoint y presupuesto del último intento. Una tarea anterior al Hito 3 puede carecer de checkpoint. |
| Excluir una investigación de la memoria | `DELETE /api/v1/agents/memory/tasks/{id}`. La exclusión impide recuperarla por contexto, detalle de memoria o como origen de una nueva tarea vinculada. El trabajo histórico sigue en su ruta de tareas y su checkpoint sigue disponible para la ejecución durable. El borrado de cuenta sí elimina la fuente privada. |
| Guardar una preferencia | `PUT /api/v1/agents/memory/preferences/{scope}/{kind}`. Requiere `value`, `consent: true` y `version`. Usar `-1` para crear y la versión recibida para actualizar. |
| Consultar o eliminar preferencias | `GET /api/v1/agents/memory/preferences?scope=credit` incluye ese alcance y el común. `DELETE /api/v1/agents/memory/preferences/{scope}/{kind}` elimina el registro guardado. |
| Consultar una fuente pública | `GET /api/v1/agents/memory/public-source?url=...`. Devuelve la fecha de verificación, la vigencia y, cuando existe, la observación anterior. |
| Vincular objetivos en Credit | `POST /api/v1/agents/credit/jobs` admite `previous_task_id` de una investigación propia. Se crea una tarea con su propio objetivo y se conserva la relación. Los IDs aceptan el UUID completo o el formato de 32 caracteres de los trabajos. |

Los tipos de preferencia son `LANGUAGE` (`es`, `en`), `PRESENTATION` (`brief`, `detailed`, `table`), `INTERACTION` (`direct`, `step_by_step`) y `GOAL` (`research_credit`, `organize_debt`, `build_savings`). Los objetivos permanentes requieren alcance `shared`. El límite es 32 preferencias por cuenta. El perfil financiero anterior de Credit conserva su contrato y su ciclo de borrado propios. La memoria compartida recibe las preferencias mediante autorización explícita en la API.

Las consultas de contexto devuelven metadatos breves de las tareas. El resultado completo se abre individualmente tras comprobar la propiedad. Debt puede consultar su historial mediante el mismo contrato y sus datos privados permanecen en sus tareas. La asociación de conversaciones se definirá cuando exista el contrato conversacional de Sarela Brain. La API actual recibe criterios de búsqueda y el identificador de la tarea elegida.

## Evidencia pública y vigencia

El conocimiento de Credit se construye a partir del checkpoint final confirmado. Spring Boot selecciona datos de páginas inspeccionadas del mismo host, condiciones publicadas con formatos reconocidos, categorías de formularios, rutas y códigos de acceso conocidos. El registro público conserva la URL canónica, los datos observados y sus fechas. Los formularios representan observaciones públicas y mantienen la autorización de ejecución vacía. Se descartan URLs con parámetros, rutas de cuenta o credenciales, texto libre de páginas y datos del objetivo privado.

La clave de deduplicación combina URL y categoría. Si una condición cambia, se conserva la observación anterior y la nueva queda en `NEEDS_REVIEW` hasta corroborarla en una visita posterior. Si la página publica varias condiciones de la misma dimensión, el caso requiere revisión. Una fuente caducada se distingue con `EXPIRED`. Puede volver a ser candidata de navegación dentro de una investigación autorizada, y su evidencia requiere una nueva verificación antes de reutilizarse.

Credit siempre ejecuta el descubrimiento dinámico. Mantiene una primera inspección en vivo y puede reutilizar hasta dos citas vigentes que coincidan con los candidatos de la investigación. La vigencia y la procedencia se conservan en el resultado. El contexto privado y las citas reutilizadas se procesan de forma determinista y aportan cero tokens al contexto de OpenAI. La telemetría registra cantidad de candidatos históricos, bytes, tiempo de recuperación, citas reutilizadas y fuentes que requieren verificación.

| Configuración | Valor inicial |
| --- | --- |
| `SARELA_MEMORY_PREFERENCE_DAYS` | 365 días |
| `SARELA_MEMORY_GOAL_DAYS` | 90 días |
| `SARELA_MEMORY_RECALL_DAYS` | 180 días para búsquedas sin fecha inicial explícita |
| `SARELA_MEMORY_CONTEXT_BYTES` | 8 192 bytes por respuesta contextual |
| `SARELA_KNOWLEDGE_TERMS_HOURS` | 48 horas |
| `SARELA_KNOWLEDGE_FORMS_HOURS` | 24 horas |
| `SARELA_KNOWLEDGE_ROUTES_HOURS` | 12 horas |
| `SARELA_KNOWLEDGE_STALE_DAYS` | 30 días de consulta posterior a la expiración |

Las preferencias expiradas quedan fuera del contexto y siguen visibles para su dueño hasta que las actualice o elimine. El límite de antigüedad del historial controla la recuperación automática. El resultado y los checkpoints siguen la retención de su tarea. El conocimiento público fuera de vigencia se depura en tandas al publicar nuevas observaciones. No hay un proceso periódico de verificación externa.

El borrado de una cuenta elimina sus preferencias por clave foránea y sus tareas, checkpoints y eventos según las reglas existentes. El worker pierde acceso a los intentos borrados y carece de una ruta para guardar preferencias. La evidencia pública independiente del usuario puede conservarse.

## Validación y despliegue

Aplicar `backend/sql/V2_12__agent_memory.sql` después de V2_11 y arrancar Spring Boot con `spring.jpa.hibernate.ddl-auto=validate`. Reiniciar FastAPI después del backend. El contrato interno de contexto usa la credencial del worker y valida la tarea, el intento y el lease. Angular conserva sus rutas y su interfaz.

Para reproducir las pruebas Java en una base desechable con las migraciones aplicadas, usar `AgentMemoryIntegrationTest,AgentTaskServiceTest,DurableTaskQueueTest` con el perfil PostgreSQL y `ddl-auto=validate`. Para el escenario de reinicio completo, crear una base desechable local llamada `sarela_memory_e2e` con el esquema del backend, definir `SARELA_QA_DATABASE_URL` y ejecutar `python -B frontend/scripts/test-credit-integration.py --memory-postgres` con el JAR compilado. El script usa dos cuentas sintéticas y proveedores simulados.

En staging, respaldar PostgreSQL, verificar la lectura del respaldo y dejar terminar los trabajos activos antes de migrar. Validar una recuperación histórica, una investigación vinculada y una exclusión de memoria. Para revertir, detener los workers y volver a desplegar Spring Boot y FastAPI del Hito 3 juntos, conservando los cambios aditivos de V2_12.
