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
No existen rutas de Credit, consultas, cola, memoria ni ejecución durante el
reinicio. El frontend no llama a ellas.
