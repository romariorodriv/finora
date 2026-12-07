# Agentes de Sarela
Motor compartido en agent_service/core; runtime.py registra Credit. main.py utiliza directamente runtime.tasks y agents.credit.discovery. No hay módulos duplicados en la raíz.
- agent.py: definición de especialistas y registro explícito.
- engine.py: ciclo modelo/herramienta con límites y resultados observados.
- llm.py: transporte de OpenAI opcional.
- tools.py: registro y validación de herramientas.
- guardrails.py: política de enlaces públicos.
- tasks.py: tareas por propietario, en RAM, una investigación simultánea por proceso y hasta cuatro trabajos activos incluyendo la cola, TTL 900 s, límite 150 s.
- agents/credit: discovery, classification, specialist.
- tools/browser.py: inspección pública acotada.
## Experiencia
Angular AgentWorkspaceComponent con conversación guiada, monto/plazo, actividad real por portal, consentimiento y resumen. Se contrastan únicamente rangos explícitos publicados por dimensión; no se filtran ofertas verificadas; ningún proveedor evalúa la solicitud. El frontend conserva polling al cambiar de sección, no después de recargar o cerrar sesión.
## Límites y evolución
No chat LLM libre, memoria persistente, scheduler de agentes, ofertas verificadas ni consultas personalizadas. Próximos pasos: aislamiento de red, persistencia, permisos/auditoría, recuperación de tareas, consumo y especialistas nuevos. No usar datos Gmail fuera de su alcance autorizado.
## Pruebas
python -m unittest agent_service.test_workflow agent_service.test_engine
Verificar trabajo, propietario, consentimiento, progreso, monto/plazo, recuperación de error y ausencia de ofertas inventadas. Los tests no certifican canales de crédito ni acceso a Google.

## Evidencia pública
Credit extrae frases visibles y acotadas de monto, plazo, tasa o costo con enlace y fecha de observación. No interpreta rangos ni determina compatibilidad; la frase puede pertenecer a otro producto. Sin evidencia se indica explícitamente. No se envían datos al proveedor.

Cola temporal QUEUED → INVESTIGATING → WAITING_DATA → COMPLETED o FAILED. Un trabajo activo por propietario. Comparación independiente de rangos de monto y plazo, nunca una oferta combinada. Valores ambiguos o ausentes quedan UNKNOWN.

## Seguridad del navegador
Contexto nuevo por portal, service workers bloqueados, rutas HTTP GET/HEAD HTTPS del mismo host, WebSockets bloqueados cuando la API disponible lo permite. Los recursos externos necesarios pueden quedar bloqueados; no evadir controles de portales. No es aislamiento completo: DNS/egress de infraestructura y validación de red siguen pendientes. Si todos los portales fallan, la tarea se marca FAILED.

## Objetivo de investigación (incremento V1)
El frontend recoge monto, plazo y finalidad estructurada. Spring valida y reenvía el objetivo al trabajo Python. El especialista usa el motor existente para priorizar hasta dos portales autorizados; conserva los demás como respaldo y no inventa productos. Sin modelo, mantiene el orden configurado. El objetivo no se envía a entidades y no puede cambiar al finalizar una investigación. Aún no hay conversación libre, catálogo ampliado, persistencia ni ofertas verificadas. Requiere despliegue coordinado frontend/backend/agent.

## Beta: conversación natural y búsqueda complementaria
El endpoint autenticado /agents/credit/chat interpreta mensajes de hasta 500 caracteres mediante el modelo o reglas conservadoras. Conserva únicamente el objetivo estructurado en la sesión del navegador; antes de investigar requiere confirmación explícita. No es un asesor financiero general ni conversa libremente sobre los resultados. No se deben ingresar identificadores ni credenciales; el filtro es preventivo, no garantiza anonimización. Cuota temporal en RAM: seis mensajes por minuto por usuario, dos solicitudes simultáneas por proceso. La investigación intenta enlaces informativos autorizados si faltan montos, plazos o tasas, incluso si encontró un formulario. Extrae texto estático sin ejecutar HTML adicional y mantiene la fuente individual. Si hay rangos contradictorios no determina compatibilidad. No combina tasas de diferentes productos ni simula cuotas sin datos suficientes. Persistencia, catálogo ampliado, costos detallados, aislamiento de red y validación de portales reales siguen pendientes.

## V2: descubrimiento de mercado y resumen
Las búsquedas de investigación pública pueden iniciarse sin monto, plazo o finalidad. El frontend inicia automáticamente al reconocer una intención crediticia; no hay una segunda aprobación para resumir datos públicos. El servicio consulta hasta dos búsquedas web mediante OpenAI Responses (SARELA_SEARCH_MODEL configurable, OPENAI_API_KEY requerido), y conserva hasta 16 referencias no verificadas. No navega dominios nuevos desde Lightsail: únicamente los portales previamente autorizados se inspeccionan con Playwright. Las referencias nuevas no se presentan como ofertas ni enlaces de contratación. La validación independiente de dominios y productos de nuevas entidades, seguimiento conversacional real y comparación de costos siguen pendientes. El dashboard muestra máximos explícitos atribuidos a citas, alternativas inferiores y detalles bajo demanda. No estima aprobación.

## Marcha blanca: cobertura abierta
La investigación empieza por búsqueda web en Perú, sin techo fijo de entidades o referencias. Amplía categorías hasta saturación o presupuesto. SARELA_INVESTIGATION_SECONDS (300 por defecto), SARELA_MARKET_SECONDS (180) y SARELA_SEARCH_MAX_REQUESTS (12) son presupuestos operativos configurables. Los cinco portales son respaldo si no hay fuentes web. Las citas y extractos del buscador se muestran como referencias no verificadas; no se convierten en montos aprobados ni se navegan dominios desconocidos desde el servidor. La validación independiente de nuevas entidades requiere aislamiento de red o un lector remoto. Las métricas cuentan dominios, no entidades legales únicas; el número de solicitudes no equivale al costo exacto de herramientas o tokens.

## Debt MVP
Debt se registra en el mismo Orchestrator y TaskManager. Usa datos declarados en PEN, no consulta entidades ni envía información al modelo. Los resultados son temporales. El inicio enruta por palabras clave hacia Credit o Debt; no inicia todos los agentes. No hay importación SBS, memoria persistente, programación ni delegación automática todavía. Requiere despliegue coordinado Python, Java y Angular.

## Credit: verificación progresiva
Los portales previamente aprobados y el descubrimiento de mercado trabajan en paralelo. Las referencias dinámicas se verifican mediante GET HTTPS con DNS fijado a IP pública, sin redirecciones, formularios ni JavaScript. Las tareas de investigación publican resultados parciales aislados por propietario. Las coincidencias requieren rangos explícitos; no son aprobaciones. El catálogo persistente y la precalificación siguen pendientes. Los assets originales de landing deben incorporarse desde el bundle aprobado, no se sustituyen por imágenes inventadas.

## V4.1: catálogo de evidencia pública
SQLite local configurable mediante SARELA_CREDIT_CATALOG_PATH (por defecto data/credit-catalog.sqlite3 relativo al directorio del servicio). Retiene hasta 500 URLs con evidencia durante 24 horas; no guarda propietarios, objetivos ni conversaciones. El catálogo se consulta al iniciar investigación, se compara nuevamente con el monto actual y se refresca durante la búsqueda. La fuente exacta del rango compatible y su fecha se muestran al usuario. No es un registro regulatorio ni un catálogo de productos homologados. Los resultados cacheados no garantizan vigencia, identidad o aprobación. No se modifica PostgreSQL. La memoria personal, historial, comparación homogénea de costos y personalización siguen pendientes.

## V4.2–V4.6 primer incremento integrado
Directorio inicial manual de seis entidades en lista SBS de captación de depósitos, revisado 2026-12-06 y enlazado a páginas oficiales; no certifica otros prestamistas ni condiciones. Investigación prioriza páginas conocidas, no elimina descubrimiento abierto. Seguimiento basado en reglas y evidencia del trabajo autenticado, sin chat libre. Simulador de cuota fija con TEA declarada y margen presupuestario en cliente, sin inferir TCEA ni aprobación. Perfil y último objetivo se guardan solo con consentimiento explícito en PostgreSQL, aislados por usuario, con borrado individual y en eliminación de cuenta; no se transfieren a Python. Historial completo, clasificación homogénea de costos, actualización automática de directorio y evaluación de elegibilidad siguen pendientes. Aplicar backend/sql/V2_7__credit_memory.sql antes de arrancar Java en producción.
