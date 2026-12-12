# Hito 5 · Sarela Brain

Base e41ef05. La [guía](GUIA_DESARROLLADOR_SARELA.md) describe las llamadas y los archivos del flujo. El coordinador devuelve operaciones tipadas. Spring autentica, autoriza y persiste. Python interpreta un mensaje de hasta 500 caracteres y delega a los especialistas registrados. Se conserva la misma infraestructura del worker.

## Contratos y persistencia

- POST /api/v1/brain/conversations crea el contenedor privado. GET en la misma ruta lista 20 por página. GET /api/v1/brain/conversations/{id}/messages devuelve 20 intercambios recientes, en orden descendente. La primera pregunta da título al chat.
- POST /api/v1/brain/chat acepta conversationId, requestId, message y opcionalmente taskId. Una selección manual solo sirve si el usuario posee la tarea. Un reenvío con el mismo ID y contenido distinto produce 409. El control de versión del último turno evita aplicar una decisión contra un contexto que acaba de cambiar.
- GET /api/v1/agents/tasks admite page, agent y status. Devuelve hasta 12 tarjetas con fechas, progreso, actividad, calidad y acciones permitidas. El detalle por UUID incluye el resultado. AgentTaskRepository limita las filas por propietario antes de paginar.
- V2_13__agent_conversations.sql añade agent_conversations y agent_turns con índices, unicidad y borrado en cascada. Cada turno almacena el par de mensajes y referencias UUID, sin copiar resultados, páginas ni razonamiento del modelo. Las referencias se resuelven de nuevo con autorización. El borrado de app_users elimina los dos niveles y el worker carece de escritura sobre conversaciones.

## Seguridad, memoria y límites

Los endpoints públicos nuevos pasan por la cadena stateless de Spring y el filtro de sesión. El usuario generado automáticamente no era un mecanismo de login para estas rutas. FinoraApplication excluye la autoconfiguración de ese usuario. Se mantienen JwtFilter, SessionOriginFilter, las restricciones de administración y la autenticación propia de rutas internas. FastAPI comprueba X-Sarela-Agent-Key y propietario. El chat comparte el límite de admisión de Credit. Un error interno devuelve 503 sin guardar un turno incompleto.

El contexto de memoria conserva la ventana de recuperación existente. Ayer se interpreta en Lima. La selección explícita de la última investigación usa su fecha de creación. Las preferencias vigentes y evidencia pública siguen el contrato de contexto del worker. El coordinador no envía historiales ni páginas a OpenAI. El consumo del clasificador se registra separado como brain calls y reported_tokens, sin estimar dinero. La cuota es local al proceso. Los filtros de datos sensibles son preventivos y no garantizan detectar todo texto personal.

El chat entiende un saldo de Debt. Para varias cuotas e ingresos se usa el formulario especializado. Ante lenguaje ambiguo se solicita precisión. El modelo solo puede proponer lecturas y orientación. No se habilitan trámites externos, pagos ni application-execute. Una investigación activa se consulta antes de intentar vincular otra. No hay automatización periódica.

## Evidencia local

- agent_service/test_brain.py cubre selección, aclaración, acciones sin proveedor, contratos inválidos y autenticación interna.
- BrainIntegrationTest comprueba reenvío concurrente, cancelación, aislamiento, borrado, recuperación, continuación, cambio y fallo interno. Tres pruebas aprobadas en PostgreSQL 16.16 con validate. V2_13 se ejecutó dos veces sobre una base de prueba generada sin esas dos tablas.
- frontend/scripts/test-credit-integration.py --memory-postgres verificó con proveedores simulados el reinicio de ambos procesos, la consulta de memoria, la denegación entre dos cuentas, un cambio vinculado a 8000 y el análisis de Debt con saldo 3200. Usar exclusivamente la base desechable local sarela_memory_e2e con las migraciones aplicadas.
- El estado de implementación registra las suites completas. Quedan pendientes las mediciones de carga, rendimiento, consumo real, reutilización, aislamiento y recuperación en producción. Este trabajo no valida esos entornos.
