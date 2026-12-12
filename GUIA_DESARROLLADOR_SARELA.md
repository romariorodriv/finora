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
