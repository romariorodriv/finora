# Despliegue propuesto y rollback · Hito 8.1.1

**Procedimiento pendiente de autorización.** No se ejecutó en AWS. El candidato ejecutable es 2ee24d7c24245d3aee8d14c757207ef4e1d77654. El commit posterior solo añade evidencias y documentación. El procedimiento supone Ubuntu en Lightsail, checkout /home/ubuntu/finora en main con base dc57fe8, unidades sarela-backend y sarela-agent, JDK compatible, Maven, .venv-agent y esquema public en V2_16. Confirmar inventario y versión del servidor antes de cualquier cambio. Si producción es anterior, reconciliar primero las [migraciones previas](DESPLIEGUE_SARELA_H5_H8_1.md). No aplicar dos variantes de V2_15.

## Base y configuración

Solo se añade [V2_17__brain_context.sql](backend/sql/V2_17__brain_context.sql). No se modificaron migraciones anteriores. La transacción añade draft_amount numeric(12,2), draft_currency varchar(3), draft_term integer, draft_purpose varchar(20) y credit_task uuid. Las columnas admiten NULL sin valor inicial explícito. El historial existente se conserva. El borrado de una tarea anula el enlace. El índice no único agent_conversation_credit_task cubre la referencia.

El rol debe ser propietario de agent_conversations o poder ejercer ese rol y tener REFERENCES sobre agent_tasks. No se transfieren tablas ni se cambian permisos. Comprobar el propietario real. En el ensayo era sarela_test. [ALTER TABLE en PostgreSQL 16](https://www.postgresql.org/docs/16/sql-altertable.html) puede tomar ACCESS EXCLUSIVE. La referencia también bloquea la tabla de tareas. El [índice normal](https://www.postgresql.org/docs/16/sql-createindex.html) requiere leer la tabla y restringe escrituras. lock_timeout de cinco segundos limita la espera de adquisición, no la duración total. No hay relleno masivo. Reservar espacio para el índice, crecimiento de filas, WAL y respaldo. El índice ocupó 16 KiB en el ensayo pequeño, sin extrapolación a producción. JPA validate pasó contra PostgreSQL 16.16.

| Entorno | Configuración |
| --- | --- |
| /etc/sarela/agent.env | Opcionales nuevos SARELA_BRAIN_RPM=30, SARELA_CREDIT_CHAT_RPM=12 y SARELA_CHAT_CONCURRENCY=4. Las cuotas de conversación son por proceso. |
| /etc/sarela/backend.env | Opcionales nuevos SARELA_RESEARCH_RPM=6 y SARELA_ACTION_RPM=3. Mantener JPA_DDL_AUTO=validate y SARELA_ACTION_LIMIT=3 diario. |
| Ambos | Mantener SARELA_INTERNAL_DEBT=false y SARELA_ACTION_MODE=DISABLED. No añadir SARELA_REQUIREMENT_KEY a producción para esta entrega. Si ya está presente, detener la publicación y revisar la habilitación privada. Conservar las claves internas existentes. |
| Solo QA | EVAL_*, SARELA_QA_DATABASE_URL, SARELA_QA_ANGULAR_DIST y SARELA_RESTART_* no se necesitan en los servicios productivos. |

## 1. Transferir sin push

En PowerShell, desde el repositorio local, preparar un bundle incremental solo con commits. Sustituir el destino de SSH mediante el prompt y usar una identidad ya configurada. No copiar el árbol de trabajo.

```powershell
$target=Read-Host 'Destino SSH de Lightsail en formato ubuntu@host'
$bundle=Join-Path $env:TEMP 'sarela-811.bundle'
git bundle create $bundle main ^dc57fe8
if ($LASTEXITCODE) { throw 'No se creó el bundle' }
git bundle verify $bundle
if ($LASTEXITCODE) { throw 'Bundle inválido' }
Get-FileHash $bundle -Algorithm SHA256
git rev-parse main
scp $bundle "${target}:/home/ubuntu/sarela-811.bundle"
```

En Bash, verificar SHA y digest contra los del equipo local. La rama remota de GitHub puede seguir atrás. No usar git pull para esta entrega.

```bash
set -euo pipefail
cd /home/ubuntu/finora
BUNDLE=/home/ubuntu/sarela-811.bundle
read -rp 'SHA256 del bundle local ' HASH
read -rp 'SHA completo de main local aprobado ' NEW
printf '%s  %s\n' "$HASH" "$BUNDLE" | sha256sum -c -
git bundle verify "$BUNDLE"
git fetch "$BUNDLE" refs/heads/main
test "$(git rev-parse FETCH_HEAD)" = "$NEW"
test "$(git branch --show-current)" = main
test "$(git rev-parse HEAD)" = "$(git rev-parse dc57fe8)"
test -z "$(git status --porcelain)"
git merge-base --is-ancestor HEAD "$NEW"
git diff --exit-code 2ee24d7 "$NEW" -- agent_service backend frontend
git diff --name-status HEAD "$NEW" -- backend/sql
systemctl is-active sarela-backend sarela-agent
systemctl show sarela-backend sarela-agent -p WorkingDirectory -p User -p EnvironmentFiles
test -x .venv-agent/bin/python
JAR=backend/target/finora-mvp-0.1.0.jar
test -s "$JAR"
mvn -version
umask 077
B="$HOME/sarela-backups/811-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$B"
git rev-parse HEAD > "$B/previous"
cp -p "$JAR" "$B/backend.jar"
printf 'Conservar esta ruta para rollback %s\n' "$B"
```

Para una evaluación previa sin modificar el checkout, crear un directorio legible solo por el usuario de QA, extraer el candidato con `git archive "$NEW" agent_service | tar -x -C "$CODE"` y seguir la [guía](GUIA_AUDITORIA_HITO_8_1_1.md).

## 2. Comprobación y respaldo

Continuar en la misma sesión. Usar clientes PostgreSQL 16 y la conexión libpq autorizada mediante pgpass o mecanismo seguro existente. Confirmar que apunta al mismo esquema y base de Spring. Verificar el SHA, propietario, roles y que no exista ninguna columna o índice parcial de V2_17. Cerrar el ingreso de escrituras y dejar drenar las tareas activas antes de parar consumidores.

```bash
read -rp 'Host PostgreSQL ' PGHOST
read -rp 'Puerto PostgreSQL ' PGPORT
read -rp 'Base PostgreSQL ' PGDATABASE
read -rp 'Rol propietario autorizado ' PGUSER
export PGHOST PGPORT PGDATABASE PGUSER
export PGOPTIONS='-c search_path=public'
psql -X -v ON_ERROR_STOP=1 <<'SQL'
SELECT current_database(), current_user, current_schema(), version();
SELECT relname, pg_get_userbyid(relowner), pg_size_pretty(pg_total_relation_size(oid))
FROM pg_class WHERE oid IN ('agent_conversations'::regclass, 'agent_tasks'::regclass);
SELECT has_table_privilege(current_user,'agent_tasks','REFERENCES');
SELECT table_name,column_name FROM information_schema.columns
WHERE table_schema='public' AND table_name IN ('agent_conversations','agent_tasks')
AND column_name IN ('employment_cipher','employment_expiry','draft_amount','draft_term','draft_currency','draft_purpose','credit_task');
SELECT to_regclass('credit_consents'),to_regclass('agent_conversation_credit_task');
SELECT status,count(*) FROM agent_tasks GROUP BY status;
SQL
test "$(psql -XAtc "select count(*) from agent_tasks where status='RUNNING'")" = 0
sudo systemctl stop sarela-agent
sudo systemctl stop sarela-backend
pg_dump -Fc -f "$B/before.dump"
pg_restore --list "$B/before.dump" > "$B/manifest"
sha256sum "$B/before.dump" "$B/backend.jar" > "$B/SHA256SUMS"
sha256sum -c "$B/SHA256SUMS"
```

Conservar una copia cifrada fuera de la instancia. Verificar el dump mediante restauración en un destino de ensayo autorizado y aislado con los roles disponibles. No restaurar sobre la base activa.

```bash
read -rp 'Host aislado de restauración ' RESTORE_HOST
read -rp 'Rol de restauración ' RESTORE_USER
test -n "$RESTORE_HOST" && test "$RESTORE_HOST" != "$PGHOST"
CHECK_DB=sarela_restore_811_$(date +%s)
createdb -h "$RESTORE_HOST" -U "$RESTORE_USER" "$CHECK_DB"
pg_restore -h "$RESTORE_HOST" -U "$RESTORE_USER" -d "$CHECK_DB" --exit-on-error --no-owner --no-acl "$B/before.dump"
psql -h "$RESTORE_HOST" -U "$RESTORE_USER" -d "$CHECK_DB" -X -v ON_ERROR_STOP=1 -c 'SELECT count(*) FROM agent_conversations'
```

## 3. Publicación coordinada

Solo continuar si se verificaron respaldo y configuración. En caso de error con servicios detenidos pasar al rollback. No ejecutar el SQL por segunda vez.

```bash
git merge --ff-only "$NEW"
(cd backend && mvn -B -DskipTests clean package)
test -s "$JAR"
RUN_AS=$(systemctl show sarela-backend -p User --value)
sudo -u "${RUN_AS:-root}" test -r "$PWD/$JAR"
.venv-agent/bin/python -B -c 'import agent_service.main'
psql -X -v ON_ERROR_STOP=1 -f backend/sql/V2_17__brain_context.sql
psql -X -v ON_ERROR_STOP=1 -c 'SELECT draft_amount,draft_currency,draft_term,draft_purpose,credit_task FROM agent_conversations LIMIT 0'
sudo systemctl start sarela-backend
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused --max-time 5 http://127.0.0.1:8080/api/v1/health
sudo systemctl start sarela-agent
curl -fsS --retry 30 --retry-delay 2 --retry-connrefused --max-time 5 http://127.0.0.1:8001/health
systemctl is-active sarela-agent sarela-backend
```

En una copia limpia de Windows para el frontend, usar el perfil autorizado y el publicador existente. Confirmar el dominio y la distribución en la vista previa. Aplicar solo con autorización y con ambos servicios saludables.

```powershell
$profileName=Read-Host 'Perfil AWS autorizado'
$frontBackup=Join-Path $env:TEMP ('sarela-811-'+(Get-Date -Format yyyyMMddHHmmss))
Push-Location frontend
npm ci
if ($LASTEXITCODE) { throw 'Dependencias' }
npm run build
if ($LASTEXITCODE) { throw 'Build' }
.\scripts\publish-google-frontend.ps1 -ProfileName $profileName
.\scripts\publish-google-frontend.ps1 -ProfileName $profileName -BackupDirectory $frontBackup -Apply
Pop-Location
```

Conservar la ruta del respaldo del sitio. Verificar con una cuenta autorizada recuperación de historial, una consulta informativa sin crear tarea, respuestas de Credit, 404 para Debt y GET /api/v1/agents/applications/simulation igual a false. No enviar solicitudes. Reabrir tráfico solamente con comprobaciones correctas.

## 4. Diagnóstico sin cuerpos ni credenciales

```bash
systemctl show sarela-backend sarela-agent -p ActiveState -p SubState -p NRestarts -p MemoryCurrent -p MainPID
for unit in sarela-backend sarela-agent; do
  echo "$unit"
  sudo journalctl -u "$unit" --since '-30 minutes' --no-pager -o cat | awk '{for(i=1;i<=NF;i++) if($i ~ /^(429|500|502|503|504|CHAT_LIMIT|PROVIDER_LIMIT|BRAIN_TIMEOUT|BRAIN_INTERNAL)$/) n[$i]++} END{for(k in n) print k,n[k]}'
done
for url in http://127.0.0.1:8080/api/v1/health http://127.0.0.1:8001/health; do
  curl -sS -o /dev/null --max-time 5 -w '%{http_code} %{time_total}\n' "$url"
done
psql -X -v ON_ERROR_STOP=1 <<'SQL'
SELECT state,wait_event_type,count(*) FROM pg_stat_activity WHERE datname=current_database() GROUP BY 1,2;
SELECT pid,pg_blocking_pids(pid),now()-xact_start AS age FROM pg_stat_activity
WHERE datname=current_database() AND cardinality(pg_blocking_pids(pid))>0;
SELECT status,count(*),min(created_at) FROM agent_tasks GROUP BY status;
SQL
```

Los conteos del journal son orientativos y dependen de lo que cada unidad registre. La ausencia de códigos no descarta fallos.

## 5. Rollback

Cerrar escrituras. Si se publicó Angular, restaurar su respaldo desde la raíz de la misma copia de Windows con `.\frontend\scripts\rollback-google-frontend.ps1 -ProfileName $profileName -BackupDirectory $frontBackup -Apply`. En Bash, conservar B y JAR de la preparación o restablecerlos a las rutas registradas.

```bash
cd /home/ubuntu/finora
sudo systemctl stop sarela-agent sarela-backend
sha256sum -c "$B/SHA256SUMS"
PREV=$(cat "$B/previous")
test -z "$(git status --porcelain)"
git switch --detach "$PREV"
mkdir -p backend/target
cp -p "$B/backend.jar" "$JAR"
sudo systemctl start sarela-backend
curl -fsS --retry 30 --retry-connrefused http://127.0.0.1:8080/api/v1/health
sudo systemctl start sarela-agent
curl -fsS --retry 30 --retry-connrefused http://127.0.0.1:8001/health
```

Se conserva la extensión nullable del esquema y los datos. La revisión anterior no interpreta los borradores nuevos. Comprobar JPA validate y lecturas antes de abrir tráfico. El checkout queda en HEAD separado y main conserva el candidato. Reconciliar la rama antes del siguiente despliegue. Si el fallo exige recuperación de datos, restaurar en una base nueva como en el ensayo, reconciliar escrituras posteriores al dump y cambiar la conexión mediante el procedimiento seguro del operador. No borrar columnas ni sobrescribir la base activa.
