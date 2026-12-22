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

Las rutas privadas requieren la sesión. Las mutaciones validan el origen.
| Método | Ruta | Finalidad |
|---|---|---|
| POST | /api/v1/credit/search | Búsqueda pública por monto y plazo |
| POST | /api/v1/credit/inspect | Inspección pública confirmada, de solo lectura |
| POST | /api/v1/credit/demo | Envío ficticio local, no disponible en producción |

La búsqueda devuelve un `search_id` efímero cuando la inspección está habilitada.
La inspección reutiliza esa búsqueda (un solo uso, ligada a la sesión);
no recibe URL libre ni datos personales. La bandera
`SARELA_CREDIT_PUBLIC_RESEARCH=1` permite la revisión en producción con cookies
seguras; los modos de rellenado y envío ficticio se mantienen exclusivamente
locales. No se restablecen colas, memoria ni tablas del motor retirado.

