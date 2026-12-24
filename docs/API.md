# Contratos de la base

| Método | Ruta | Finalidad |
|---|---|---|
| GET | /api/v1/health | Estado |
| GET | /api/v1/account | Cuenta de la sesión |
| POST | /api/v1/auth/google/start | Iniciar OAuth |
| GET | /api/v1/auth/google/callback | Retorno de Google |
| POST | /api/v1/auth/google/link | Vincular cuenta histórica |
| POST | /api/v1/auth/google/logout | Cerrar sesión |
| POST | /api/v1/account/deletion-request | Eliminar cuenta |
| POST | /api/v1/feedback | Feedback |
| GET | /api/v1/integrations/gmail/status | Estado deshabilitado |
| DELETE | /api/v1/integrations/gmail | Revocar permisos antiguos |

Las rutas privadas requieren la sesión. Los POST y DELETE validan el origen.

| Método | Ruta | Finalidad |
|---|---|---|
| POST | /api/v1/credit/search | Búsqueda autenticada de fuentes públicas por monto y plazo |
| POST | /api/v1/credit/inspect | Inspección pública confirmada, de solo lectura |
| POST | /api/v1/credit/demo | Envío ficticio local, no disponible en producción |

La búsqueda devuelve un `search_id` efímero cuando la inspección está habilitada.
La inspección reutiliza esa búsqueda (un solo uso, ligada a la cuenta);
no recibe URL libre ni datos personales. La bandera
`SARELA_CREDIT_PUBLIC_RESEARCH=1` permite la revisión en producción con cookies
seguras; los modos de rellenado y envío ficticio se mantienen exclusivamente
locales. La memoria opcional solo reutiliza rutas públicas.


## Medición del piloto

Con la migración V2_7 y la bandera SARELA_CREDIT_METRICS activa, la respuesta de búsqueda incluye research_id. Este UUID identifica una fila de medición de la cuenta y es independiente del permiso de inspección search_id. Si no hay medición, research_id es nulo y no se solicita opinión. Una búsqueda iniciada que falla en el proveedor puede devolver 502 con research_id.

| Método | Ruta | Contrato |
|---|---|---|
| POST | /api/v1/credit/feedback | Sesión y origen. research_id, helpful booleano, reason opcional de lista cerrada, comment opcional hasta 500 caracteres. 204 al confirmar, 409 para ID ajeno, inexistente o valorado, 422 si es inválido |
| GET | /api/v1/credit/metrics | Solo ADMIN. summary, days, reasons, events. 401 sin sesión, 403 para otro rol, 503 deshabilitado |
| POST | /api/v1/credit/events | Público con comprobación de origen. Solo event de lista cerrada. 204 sin cuerpo, 429 por límite de escrituras. No permite ejecutar IA |

La opinión general preexistente usa una escala de 1 a 5 y una pregunta de comprensión. Se conserva para comentarios generales. El voto por investigación se guarda en la propia fila de investigación para garantizar un voto por cuenta e ID mediante una actualización condicional. La eliminación de la cuenta lo elimina por clave foránea. El panel nunca devuelve comentarios.

La API no impone un plazo nuevo de retención. Antes de habilitarla se deben aprobar la conservación, el acceso al texto libre y el procedimiento para tramitar reportes.
