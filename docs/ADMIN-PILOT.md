# Sarela Admin — validación del MVP

El panel se abre desde Inicio o Administración con una cuenta cuyo rol en
`app_users` es ADMIN. No se habilita la consola anterior de clasificación.
Los endpoints requieren la sesión de Google existente y comprueban el rol
en el servidor. No cambian el acceso ni las consultas de Credit o FX.

- `GET /api/v1/admin/pilot`: intervalo Lima (30 días por defecto, máximo
  366 días), producto opcional, origen y campaña opcionales y modo de tráfico.
  Eventos agregados por producto, origen, medio, campaña y evento;
  feedback paginado de 50 en 50.
- `GET /api/v1/admin/users`: solo correo, rol y fecha de registro, paginados.
  Incluye todas las cuentas; no vincula sus identidades con visitas anónimas.
- `GET /api/v1/admin/credit-feedback`: comentarios de las investigaciones
  autenticadas de Credit del intervalo solicitado, sin atribución UTM.
- Histórico: conserva la consulta de métricas existente.

El filtro predeterminado excluye campañas con prefijos `qa`, `test`,
`internal` (seguidos de guion, guion bajo o final de cadena), y fuentes
con esos tres valores exactos. No identifica pruebas sin etiqueta. Usar
`utm_campaign=qa_pre_pauta_fx` en pruebas; usar campañas diferenciadas
para amigos y pauta. No confundir sesiones con usuarios únicos ni consultas
iniciadas (intentos) con visitas que consultan. Los registros se cuentan por
OAuth confirmado. El dashboard no calcula inversión publicitaria ni costos
de IA sin una fuente de datos de facturación. No muestra el formulario
histórico general de opinión como si fuera feedback verificado del piloto.

## Despliegue

No requiere nuevas migraciones. Utiliza V2_7 y V2_9 ya instaladas, con
`SARELA_CREDIT_METRICS=1`. El rol de conexión necesita SELECT sobre
`app_users`, `credit_research`, `pilot_counts` y `pilot_feedback`.
Desplegar primero backend, verificar endpoints con sesión admin, luego frontend.
No conceder permisos adicionales si ya existen.

Pruebas:
- `python -m unittest agent_service.api.test_admin` (sin red ni PostgreSQL).
- `python -m backend.tests.credit_metrics` (PostgreSQL local temporal).
- `npm run build` y `npm test` en frontend.
