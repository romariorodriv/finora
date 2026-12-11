# Operación y despliegue
## Configuración
`.env.example` para local, `google-onboarding.env.example` para producción. Cargar secretos fuera de Git, conservar clave de cifrado existente. En Lightsail los servicios usan /etc/sarela/backend.env y /etc/sarela/agent.env. No imprimir sus contenidos. Configurar URL interna y misma clave en ambos.
Producción: https://sarelaapp.com, https://api.sarelaapp.com/api/v1. Google OAuth requiere redirecciones exactas de login y Gmail; configurar cliente web y permisos según [seguridad](SEGURIDAD.md).
## Entrega normal
En /home/ubuntu/finora verificar git status, rama y commit revisado; pull --ff-only. No forzar ni descartar cambios locales.
```bash
.venv-agent/bin/python -m compileall -q agent_service
.venv-agent/bin/python -B -m unittest discover -t . -s agent_service
cd backend
mvn clean package
```
Solo después de pruebas exitosas reiniciar los servicios afectados:
```bash
sudo systemctl restart sarela-agent
sudo systemctl restart sarela-backend
curl -i http://127.0.0.1:8001/health
curl -i http://127.0.0.1:8080/api/v1/health
sudo journalctl -u sarela-agent -n 50 --no-pager
```
No migrar ni reinicializar PostgreSQL en una entrega de código sin cambios de esquema. Para nuevas instalaciones o migraciones revisar backend/sql y orden V2_2–V2_6; producción usa validate. Nunca ejecutar verificaciones destructivas contra producción. Mantener política de recuperación de datos.
Frontend: npm ci, npm run build, npm run qa:prerender, qa:seo, qa:public, qa:browser, qa:domain, qa:legal, qa:brand. Publicar contenido de frontend/dist/frontend/browser en origen S3 correcto, assets primero e index al final; conservar chunks activos. Invalidar CloudFront. Script publish-google-frontend.ps1 permite vista previa y publicación explícita; revisar parámetros y política de respaldo antes de usar Apply. Rollback script se conserva.
Validar login, Gmail consentimiento/importación/desconexión, gastos, administración, eliminación y crédito. No confundir health con E2E. Si solo cambia frontend no reiniciar servicios. Si solo cambia Python no recompilar Java.

Para probar el cambio del navegador en staging, instalar Chromium de Playwright con un usuario sin privilegios. Verificar que funcionan el sandbox y la política de egress del servicio, y comprobar la fase de formularios públicos con los fixtures de integración. Las variables y límites del proceso se describen en [Browser Engine](CREDIT_AUTONOMOUS_BROWSER.md). No se requieren migraciones nuevas ni habilitar conectores para esta fase.

En Lightsail, conservar AppArmor en modo de cumplimiento y comprobar que el perfil coincide con el ejecutable Chromium instalado por el Python del servicio. Revisar el perfil tras cambiar la versión o la ruta de instalación. Usar `journalctl -u sarela-agent --grep='public_browser|public_search|credit_research'` para diagnosticar la etapa, el código de fallo y el uso del modelo. Consultar `MemoryCurrent` y `MemoryPeak` con `systemctl show` antes de aumentar concurrencia. Los pasos de validación de OpenAI, comprobación de systemd sin volcar secretos y rollback están en el [reporte de Fase 1.1](../REPORTE_FASE_1_1_SARELA.md).

## Pausa de integración Gmail
SARELA_GMAIL_ENABLED=false por defecto. Bloquea OAuth de Gmail, sincronización y revisión, y desactiva el scheduler. Login Google y movimientos manuales permanecen. Se conserva revocación de permisos y eliminación de cuenta en Mis datos. No borra tokens ni movimientos existentes; revisar su retención y autorizaciones antes de reactivar. Para evaluación usar entorno autorizado separado. Cambiar la variable y reiniciar Java solo tras aprobación; la interfaz consulta estado del servidor.
