# Guía del desarrollador de Sarela

## Cómo funciona Brain

Un turno es una pregunta y su respuesta. Spring valida al dueño y conserva el turno. FastAPI interpreta la intención. La cola durable ejecuta la investigación fuera de la petición de chat. Si cierras el navegador, el worker sigue trabajando.

Ejemplo con «Necesito un préstamo personal de S/ 5,000 a 12 meses».

1. En `backend/src/main/java/com/finora/app/agents/tasks/BrainController.java`, Angular llama primero a POST /api/v1/brain/conversations. Con el UUID devuelto manda a POST /api/v1/brain/chat los campos conversationId, requestId y message. Puede añadir taskId al elegir una tarea. Spring toma el propietario de la sesión y busca el turno por conversación y requestId. Un reintento idéntico devuelve el turno original.
2. En el mismo paquete, `BrainInterpreter.java` envía el mensaje y, si se estaba aclarando un objetivo, el identificador del especialista anterior. Usa la clave interna y el encabezado de propietario. Nunca envía la lista de conversaciones.
3. `agent_service/main.py` autentica POST /internal/v1/brain, aplica la cuota y llama a `agent_service/core/brain.py`. La función interpret usa el registro de `agent_service/runtime.py` y el extractor existente de Credit. En el ejemplo devuelve CREATE, credit, 5000, 12 y personal. Para frases difíciles puede pedir una clasificación a OpenAI mediante `core/llm.py`. El contrato Suggestion limita esa respuesta a orientación y lecturas. El modelo no genera IDs ni cancela trabajos.
4. `BrainActions.java` recibe la decisión validada. Para un objetivo nuevo crea el JSON de investigación y pide a `DurableTaskQueue.enqueue` un trabajo con clave de idempotencia. Para «¿Qué encontraste?» consulta el episodio de la tarea enlazada o pide candidatos a `AgentMemoryService.retrieve`. Si hay varias coincidencias, devuelve referencias para elegir. Un cambio a S/ 8000 sobre una investigación terminada crea otra con parentTaskId. Nunca reemplaza los resultados previos.
5. `BrainConversation.java` define la conversación, el turno y las consultas por dueño. El bloqueo de usuario y la transacción abarcan el alta del trabajo y del turno. La comunicación HTTP ocurre antes del bloqueo. La respuesta contiene reply, operation, agent y taskIds. Los resultados permanecen en agent_tasks.
6. `agent_service/core/worker.py` obtiene el intento con el mecanismo de H2. Credit usa el contexto de H4 y los checkpoints de H3. Debt analiza saldos declarados sin remitirlos a entidades. `ActivityController.java` devuelve las tarjetas desde GET /api/v1/agents/tasks y el resultado actual al añadir /{id}. Así un mensaje antiguo abre el resultado vigente.

## Añadir un especialista

Crear la implementación en agent_service/agents, declarar Agent con nombre, descripción, capacidades, requisitos y disponibilidad en specialist.py y registrarlo en runtime.py. Añadir el esquema de entrada autorizado y la validación correspondiente en Spring, actualizar el encaminamiento de objetivos y probar ejecución, rechazo de entradas inválidas y aislamiento. El registro por sí solo no da permiso para ejecutar una operación.

## Cómo llega el resultado a la pantalla

Todos estos archivos están bajo frontend/src/app.

| Archivo | Quién lo usa y qué ocurre |
|---|---|
| workspace.component.ts y .html | AppComponent lo monta con una sesión. Proporciona BrainState para esa sesión, recibe selecciones de navegación y abre el resultado en Credit mediante showCredit. |
| brain/brain-api.service.ts | BrainState llama a las operaciones HTTP tipadas. Recibe IDs, texto o filtros y devuelve observables de Conversation, Turn o Task usando environment.apiBaseUrl. |
| brain/brain-state.service.ts | El workspace llama a init con userId. Recupera historial, el chat elegido y actividad. send genera requestId, reutiliza el ID en un reintento y bloquea el envío simultáneo. Guarda las tarjetas en cards por id. watch programa la consulta de trabajos activos. |
| brain/brain.component.ts y .html | Workspace indica si se presenta Inicio o Actividad. El formulario entrega el mensaje a BrainState.send. Por cada taskId de la respuesta crea una tarjeta. Enter envía y Mayús con Enter inserta un salto. |
| brain/task-card.component.ts y .html | Recibe el UUID. Lee la tarjeta compartida y pide detalle al expandir. La acción emitida vuelve a BrainComponent.act. Ver en Credit envía el resultado a WorkspaceComponent. |
| brain/shell.css y los CSS de cada componente | Definen la navegación del área privada, el campo de mensaje, las tarjetas y el modo móvil. shared/icon.component.ts reúne los iconos. |
| brain/brain.component.spec.ts | Prueba el flujo HTTP simulado y la interacción con tiempos controlados. frontend/scripts/test-credit-integration.py verifica el recorrido con servicios reales locales. |

Para seguir el ejemplo de S/ 5000, busca primero el POST de chat y su lista taskIds. Después revisa GET /api/v1/agents/tasks/{id}. COMPLETED describe la ejecución. Si quality vale PARTIAL, el usuario verá también «Resultado parcial». Esa distinción permite identificar que el proceso terminó aunque la evidencia sea incompleta.

## Credit y autorizaciones

Spring resuelve los objetivos del propietario y solo transmite a Brain cuatro intercambios, las preferencias de estilo, monto, plazo, estado y conteo de referencias. FastAPI devuelve una decisión y puede incluir reply. El modelo solo propone lecturas o conversación. Las acciones externas se deciden desde una pantalla separada.

Bajo /api/v1/agents se exponen estas operaciones autenticadas.

- GET requirements?task={id} determina si un formulario observado requiere situación laboral. PUT requirements/{id} acepta employment y remember explícito. DELETE elimina el dato. GET requirements lista valores vigentes.
- GET applications/simulation indica disponibilidad. POST applications/review/{task} genera el alcance. POST applications/{id}/decision recibe scope y authorize. El rechazo revoca antes de registrar intención.
- GET applications recupera las 50 revisiones recientes del propietario. Para H8.2 se conservan source, id, scope, intentAt, state, evidence y resolvedAt. Falta incorporar referencias reales y conciliación.
- POST interno /internal/v1/agent-tasks/{task}/runs/{run}/intent exige X-Sarela-Task-Key y el worker de un lease vigente. El objetivo en cola solo incluye el identificador del consentimiento. El permiso devuelve exclusivamente los datos necesarios para la prueba.

Las pruebas y el procedimiento local están en [Guía de solicitudes controladas](GUIA_PRUEBAS_SOLICITUDES_CONTROLADAS.md).

## Estabilización 8.1.1 · entrega local

La [entrega de estabilización](REPORTE_HITO_8_1_1_ESTABILIZACION.md) incluye contexto persistente, consultas fundamentadas y recuperación tras reintentos. Aplicar V2_17 después de V2_16 en una base autorizada antes de iniciar esta revisión con JPA validate. Mantener SARELA_INTERNAL_DEBT=false y SARELA_ACTION_MODE=DISABLED. La simulación con receptor local es exclusiva de QA.

- [Diagnóstico y límites de atribución](DIAGNOSTICO_HITO_8_1_1.md)
- [Resultados, criterios y capturas](RESULTADOS_QA_HITO_8_1_1.md)
- [Guía de auditoría y evaluación presupuestada](GUIA_AUDITORIA_HITO_8_1_1.md)
- [Despliegue, diagnóstico y recuperación](DESPLIEGUE_HITO_8_1_1.md)

La evaluación del modelo real y la auditoría independiente de producción siguen pendientes.
