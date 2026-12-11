# Agentes de Sarela

El registro de `agent_service/runtime.py` contiene Credit y Debt. Angular identifica el destino desde la meta, y Spring valida y reenvía cada petición al especialista correspondiente. El chat de Credit extrae monto, plazo y finalidad, incluida tarjeta de crédito. Una meta que pide un préstamo para pagar deudas abre Credit. Una meta que pide ordenar deudas abre Debt.

## Ejecución

`TaskManager` mantiene los trabajos en memoria, con una investigación activa por dueño y un slot de ejecución por proceso. La cola admite hasta cuatro trabajos activos y 32 registros. El TTL de trabajos terminados es de 900 segundos. Las tareas siguen mientras Python esté activo aunque el cliente deje de consultar. Al recargar, el cliente pierde el puntero al trabajo en curso.

Credit inicia la búsqueda pública cuando el chat reconoce un objetivo suficiente para investigar. OpenAI Responses aporta citas por producto en Perú. El plan reconstruye el host a partir de cada URL, filtra parámetros de seguimiento sin reenviarlos, conserva los comparadores y blogs como referencias y prioriza fichas por finalidad. Reserva parte del presupuesto para refinar la búsqueda si faltan candidatos o evidencia. El [Browser Engine](CREDIT_AUTONOMOUS_BROWSER.md) inspecciona hasta tres semillas por dominio si hay fichas distintas. El directorio identifica entidades conocidas y sirve de respaldo cuando no quedan destinos aptos, con causa explícita. El catálogo SQLite conserva hasta 500 fuentes con evidencia de 24 horas, sin guardar formularios, objetivos ni datos del usuario.

Credit publica parciales con rangos, evidencia, cobertura y avance por etapa. Cuenta por separado simuladores, contactos y posibles formularios de evaluación. Una referencia sin evidencia inspeccionada no completa el trabajo. El plan conserva campos obligatorios observados y etiquetas de DOM. La autorización de recopilación se mantiene vacía y `application-execute` devuelve `EXECUTION_DISABLED`.

`SARELA_INVESTIGATION_SECONDS` vale 300 s por defecto y `SARELA_SEARCH_MAX_REQUESTS` vale 12. Credit usa el menor valor entre `SARELA_MARKET_SECONDS` y 45 s para la búsqueda total. Registra llamadas y tokens cuando el proveedor los informa. El chat acepta texto libre acotado y aplica un filtro preventivo de datos sensibles antes de usar el modelo.

Debt analiza deudas declaradas en PEN mediante reglas. El núcleo comparte registro y ejecución de trabajos, mientras el acceso web es una capacidad que cada especialista puede adoptar cuando su función lo requiera.

## Pruebas

`python -B -m unittest discover -t . -s agent_service` verifica propietario, estado, cuotas, consentimiento, comparación y navegador. Para el recorrido integrado, compilar frontend y backend y ejecutar `python -B frontend/scripts/test-credit-integration.py` con Chromium de Playwright instalado. La prueba usa Java/H2 y FastAPI locales con DOM, búsqueda y modelo sintéticos.
