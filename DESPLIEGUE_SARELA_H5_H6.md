# Despliegue manual de Brain y dashboard

No ejecutado. Ensayar en staging. La base conocida es e41ef056092453af9a95f5f132482ef79e7558bf. La entrega es el segundo commit local, el que incorpora este documento. Obtener su SHA con `git log -1 --format=%H -- DESPLIEGUE_SARELA_H5_H6.md`. La instancia necesita acceso a ese objeto por un canal autorizado. El trabajo local no lo ha publicado.

## Preparación

Mantener perfil prod, JPA_DDL_AUTO=validate, /etc/sarela/backend.env y /etc/sarela/agent.env. No hay secretos o variables nuevas obligatorias. Se reutilizan SARELA_AGENT_URL, SARELA_AGENT_INTERNAL_KEY, SARELA_TASK_BACKEND_URL, SARELA_TASK_WORKER_KEY, OPENAI_API_KEY y SARELA_AGENT_MODEL. Sin clave de OpenAI el clasificador ambiguo pide aclaración. Verificar exposición exclusivamente interna de los dos servicios privados, proxy y cookies de sesión. Verificar rutas de las unidades, Java 21 o compatible y PostgreSQL 16 con V2_12. Usar credenciales libpq protegidas del rol de migración para el mismo destino de Spring, sin imprimir backend.env.

En Bash de Lightsail, una vez aprobada y publicada la revisión, desde el checkout documentado. Confirmar que el servicio usa el JAR de target y que el usuario de despliegue puede leerlo y reemplazarlo.

```bash
set -euo pipefail
cd /home/ubuntu/finora
OLD=e41ef056092453af9a95f5f132482ef79e7558bf
read -rp 'SHA completo aprobado para H6: ' NEW
[[ "$NEW" =~ ^[0-9a-f]{40}$ ]] || exit 1
test "$(git rev-parse HEAD)" = "$OLD"
test "$(git branch --show-current)" = main
test -z "$(git status --porcelain)"
git fetch origin main
git merge-base --is-ancestor "$OLD" "$NEW"
git merge-base --is-ancestor "$NEW" FETCH_HEAD
git diff --name-only "$OLD" "$NEW" -- backend/sql
systemctl show sarela-backend sarela-agent -p WorkingDirectory -p User -p EnvironmentFiles
JAR=backend/target/finora-mvp-0.1.0.jar
test -s "$JAR"
df -h . "$HOME"
read -rp 'Host de PostgreSQL: ' PGHOST
read -rp 'Puerto: ' PGPORT
read -rp 'Base: ' PGDATABASE
read -rp 'Rol: ' PGUSER
export PGHOST PGPORT PGDATABASE PGUSER
db() { psql -X -v ON_ERROR_STOP=1 "$@"; }
db -c 'SELECT current_database(),current_schema(),current_user,inet_server_addr(),version()'
db -c 'SELECT memory_excluded FROM agent_tasks LIMIT 0'
db -c 'SELECT research_state FROM agent_task_runs LIMIT 0'
db -c "SELECT to_regclass('agent_memories'),to_regclass('agent_public_knowledge'),to_regclass('agent_conversations'),to_regclass('agent_turns')"
```

Confirmar destino y esquema. Las dos primeras tablas de la última consulta deben existir. Si las nuevas ya existen, cotejar sus definiciones con V2_13 antes de seguir. Cerrar el ingreso de trabajos y escrituras, esperar a que finalicen los workers y mantener la ventana hasta validar el arranque.

```bash
idle() {
  test "$(db -Atc "SELECT count(*) FROM agent_tasks WHERE status IN ('QUEUED','RUNNING')")" = 0
}
idle
B=$(mktemp -d "$HOME/sarela-pre-h56.XXXXXXXX")
echo "$B"
cp -p "$JAR" "$B/backend.jar"
git rev-parse HEAD > "$B/commit"
sudo systemctl stop sarela-agent
sudo systemctl stop sarela-backend
idle
pg_dump -Fc -f "$B/data.dump"
pg_restore --list "$B/data.dump" > "$B/catalog"
pg_restore --file=/dev/null "$B/data.dump"
(cd "$B" && sha256sum data.dump backend.jar commit > checksums && sha256sum -c checksums)
```

Guardar la ruta y una copia cifrada externa. Ensayar la recuperación en una base vacía aislada con los roles adecuados mediante `pg_restore --exit-on-error --single-transaction -d "$RECOVERY_DB" "$B/data.dump"`. Verificar conteos y permisos. No restaurar sobre la base activa.

```bash
git merge --ff-only "$NEW"
test "$(git rev-parse HEAD)" = "$NEW"
(cd backend && mvn -B -DskipTests clean package)
.venv-agent/bin/python -m compileall -q agent_service
db -f backend/sql/V2_13__agent_conversations.sql
db -c 'SELECT c.owner_id,t.request_id FROM agent_conversations c JOIN agent_turns t ON c.id=t.conversation_id LIMIT 0'
sudo systemctl start sarela-backend
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused http://127.0.0.1:8080/api/v1/health
sudo systemctl start sarela-agent
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused http://127.0.0.1:8001/health
```

Probar la ruta de conversación autenticada con una cuenta de control antes de publicar Angular. Confirmar que una consulta sin sesión devuelve 401. Si falla el respaldo antes de actualizar código, mantener los binarios originales y reiniciar en el mismo orden. Si falla la migración verificar su transacción, el lock_timeout de cinco segundos y los bloqueos antes de reintentar.

## Angular, S3 y CloudFront

En PowerShell, usar un checkout limpio del mismo SHA. No compilar para publicación en un directorio con cambios locales de Credit. La publicación de la interfaz hace visible Mis Finanzas. Revisar este cambio de disponibilidad antes de autorizar la entrega. Gmail conserva su bandera.

```powershell
Set-Location frontend
if (git status --porcelain) { throw 'El checkout debe estar limpio' }
if ((git rev-parse HEAD) -ne (Read-Host 'SHA completo aprobado')) { throw 'Revisión incorrecta' }
npm ci
if ($LASTEXITCODE) { throw 'Dependencias' }
npm run build
if ($LASTEXITCODE) { throw 'Compilación' }
foreach ($qa in 'domain','legal','brand','seo','prerender','public','browser') {
  npm run "qa:$qa"
  if ($LASTEXITCODE) { throw $qa }
}
$profileName = Read-Host 'Perfil AWS autorizado'
$backup = Join-Path $HOME ("sarela-pre-h56-" + (Get-Date -Format yyyyMMdd-HHmmss))
./scripts/publish-google-frontend.ps1 -ProfileName $profileName -BackupDirectory $backup
```

Revisar la vista previa, cuenta, dominio, origen S3 y distribución. Solo en una ventana autorizada ejecutar `./scripts/publish-google-frontend.ps1 -ProfileName $profileName -BackupDirectory $backup -Apply`. El script guarda respaldo y gestiona la invalidación CloudFront. Proteger el directorio y conservarlo para rollback. Validar inicio, historial, Actividad, acceso a especialistas y páginas públicas. Reabrir tráfico y vigilar errores de sesión, 503, latencia y cola.

## Reversión

Cerrar ingreso y drenar la cola. Restaurar primero el frontend mediante `./scripts/rollback-google-frontend.ps1 -ProfileName $profileName -BackupDirectory $backup`. Revisar y repetir con `-Apply`. Si el fallo se limita a la interfaz, se puede mantener H5. Para volver a la base anterior completa ejecutar desde Lightsail con los parámetros anteriores.

```bash
cd /home/ubuntu/finora
test -z "$(git status --porcelain)"
test "$(cat "$B/commit")" = "$OLD"
(cd "$B" && sha256sum -c checksums)
sudo systemctl stop sarela-agent
sudo systemctl stop sarela-backend
git switch --detach "$OLD"
mkdir -p backend/target
cp -p "$B/backend.jar" "$JAR"
sudo systemctl start sarela-backend
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused http://127.0.0.1:8080/api/v1/health
sudo systemctl start sarela-agent
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused http://127.0.0.1:8001/health
```

Mantener las tablas aditivas para conservar conversaciones. Las versiones anteriores las ignoran. Un rollback de datos perdería escrituras posteriores y requiere recuperación separada y conciliación. El checkout queda separado de main. Para volver a publicar verificar primero la revisión, el esquema y la rama.
