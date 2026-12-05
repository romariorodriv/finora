# Seguridad y operaciones funcionales
## Acceso Google y Gmail
Google login usa OIDC (openid email profile), state, nonce, PKCE y verificación de ID token; sesión opaca HttpOnly y Secure en producción, hash en base de datos. Vinculación de cuentas existentes requiere prueba de contraseña anterior, no solo correo. Origin explícito y CORS con credenciales. El rol se comprueba en backend.
Gmail es opcional y solicita gmail.readonly con consentimiento explícito; acceso de solo lectura al buzón, no únicamente correos bancarios. No modifica ni elimina mensajes. Formatos compatibles limitados, principalmente BCP/PEN. Tokens cifrados AES-GCM. El parser no debe inventar movimientos; remitentes no confiables o formatos no soportados requieren revisión. La autenticación del remitente no está garantizada solo por From.
Configurar Gmail API, cliente OAuth web, usuarios de prueba si corresponde y callbacks exactos:
- https://api.sarelaapp.com/api/v1/auth/google/callback
- https://api.sarelaapp.com/api/v1/integrations/gmail/callback
Local: sustituir host por http://localhost:8080. No asumir aprobación de Google por pasar tests.
Importación inicial 90 días según configuración; cola persistente, deduplicación, revisión de errores. Desconectar conserva movimientos importados. invalid_grant exige reconexión; errores de configuración o temporales no deben borrar credenciales indiscriminadamente. No registrar tokens, cuerpos de Google ni query strings de callbacks.
## Administración
/admin exige ADMIN también en backend. Catálogo, reglas, consumos y auditoría. Cambios globales e históricos requieren confirmación; conservar correcciones manuales. No otorgar roles a partir del correo sin comprobación.
## Eliminación
La pantalla Gmail permite eliminar cuenta con confirmación ELIMINAR. El backend elimina registros por propietario en transacción; revocación externa best effort. Administradores requieren transferencia de responsabilidades. No se borran mensajes de Gmail. Retención de backups y logs es independiente. Conservar SQL y pruebas de integridad.
## Agentes
Solo consulta pública de crédito; no envío de datos ni contratación. Propietario validado en Spring y FastAPI, clave privada, herramientas limitadas. El navegador aún requiere aislamiento de red completo antes de escalar. No almacenar información personal en logs ni prompts innecesarios.

Credit usa filtro de solicitudes HTTPS del mismo host y GET/HEAD, sin sesiones del usuario, y bloquea service workers. Las redirecciones y DNS requieren validación adicional de infraestructura; no considerar esto una barrera SSRF completa.
