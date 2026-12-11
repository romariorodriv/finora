# Agentes de Sarela

El registro de `agent_service/runtime.py` contiene Credit y Debt. Angular identifica el destino desde la meta, y Spring valida y reenvía cada petición al especialista correspondiente. El chat de Credit extrae monto, plazo y finalidad, incluida tarjeta de crédito. Una meta que pide un préstamo para pagar deudas abre Credit. Una meta que pide ordenar deudas abre Debt.

## Ejecución

`TaskManager` mantiene los trabajos en memoria, con una investigación activa por dueño y un slot de ejecución por proceso. La cola admite hasta cuatro trabajos activos y 32 registros. El TTL de trabajos terminados es de 900 segundos. Las tareas siguen mientras Python esté activo aunque el cliente deje de consultar. Al recargar, el cliente pierde el puntero al trabajo en curso.

Credit inicia la búsqueda pública cuando el chat reconoce un objetivo suficiente para investigar. OpenAI Responses aporta citas y referencias por producto en Perú. El servicio inspecciona dominios aptos de la búsqueda con el [Browser Engine](CREDIT_AUTONOMOUS_BROWSER.md). Si no hay URL aptas, usa las semillas del directorio. El directorio también sirve para identificar entidades conocidas. El catálogo SQLite conserva hasta 500 fuentes con evidencia de 24 horas, sin guardar formularios, objetivos ni datos del usuario.

Credit publica parciales con máximos y rangos explícitos, citas, cobertura, campos observados, campos marcados como obligatorios y estado del navegador. La acción «Revisar formularios públicos» reutiliza las observaciones de la investigación y puede inspeccionar candidatos pendientes. La autorización de recopilación se mantiene vacía y `application-execute` devuelve `EXECUTION_DISABLED`.

`SARELA_INVESTIGATION_SECONDS` vale 300 s por defecto y `SARELA_SEARCH_MAX_REQUESTS` vale 12. Credit acota su etapa de búsqueda de mercado a 45 s. Las métricas distinguen las citas encontradas de los dominios y páginas que el navegador pudo abrir. La cantidad de solicitudes no determina el costo exacto de tokens. El chat acepta texto libre acotado y tiene un filtro preventivo de datos sensibles antes de usar el modelo.

Debt analiza deudas declaradas en PEN mediante reglas. El núcleo comparte registro y ejecución de trabajos, mientras el acceso web es una capacidad que cada especialista puede adoptar cuando su función lo requiera.

## Pruebas

`python -B -m unittest discover -t . -s agent_service` verifica propietario, estado, cuotas, consentimiento, comparación y navegador. Para el recorrido integrado, compilar frontend y backend y ejecutar `python -B frontend/scripts/test-credit-integration.py` con Chromium de Playwright instalado. La prueba usa Java/H2 y FastAPI locales con DOM, búsqueda y modelo sintéticos.
