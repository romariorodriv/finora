# API actual: contratos principales
Base pública `/api/v1` (algunas rutas mantienen alias `/api`). Sesión Google mediante cookie HttpOnly; Bearer JWT anterior por compatibilidad. Mutaciones de sesión cookie requieren Origin permitido.
| Método | Ruta relativa | Función |
|---|---|---|
| GET | /health | Salud |
| POST | /auth/google/start | Inicio de acceso Google |
| GET | /auth/google/callback | Callback |
| POST | /auth/google/link | Vinculación con cuenta anterior |
| GET | /account | Perfil y sesión |
| GET | /dashboard | Resumen por moneda |
| GET | /transactions/history | Historial paginado y filtros |
| GET/POST | /transactions | Movimientos |
| PUT/DELETE | /transactions/{id} | Editar/eliminar |
| GET | /integrations/gmail/status | Estado |
| GET | /integrations/gmail/authorization-url | OAuth Gmail |
| POST | /integrations/gmail/sync | Encolar importación |
| GET | /integrations/gmail/sync/status | Progreso |
| GET | /integrations/gmail/review | Pendientes |
| DELETE | /integrations/gmail | Desconectar |
| POST | /account/deletion-request | Eliminación confirmada |
| POST | /assistant | Analítica determinista existente |
| POST | /agents/credit/jobs | Crear investigación |
| GET | /agents/credit/jobs/{id} | Estado y actividad real |
| POST | /agents/credit/jobs/{id}/finish | Resumen con amount, term_months opcional y consent=true |
| POST | /agents/credit/search | Compatibilidad: investigación pública síncrona |
FastAPI privado replica las rutas de créditos bajo /internal/v1/credit; cabeceras X-Sarela-Agent-Key y, para jobs, X-Sarela-Owner. Nunca llamar directamente desde Angular. El contrato de trabajo no verifica ofertas; estados QUEUED, INVESTIGATING, WAITING_DATA, COMPLETED, FAILED. Consultar controladores para contratos completos de administración, autenticación y operaciones auxiliares.
