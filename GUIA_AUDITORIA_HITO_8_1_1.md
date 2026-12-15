# Guía de auditoría independiente · 8.1.1

Usar una copia limpia del commit de entrega en un entorno de pruebas. No mezclar archivos personales. No usar datos de clientes. Comprobar las diferencias desde dc57fe8 y registrar el SHA con git rev-parse HEAD. Comparar los [resultados](RESULTADOS_QA_HITO_8_1_1.md) con las capturas. Para evaluar antes de desplegar, el [procedimiento de transferencia](DESPLIEGUE_HITO_8_1_1.md) permite extraer únicamente el código candidato en un directorio de pruebas.

## Evaluación real con presupuesto

La sesión local no tenía OPENAI_API_KEY. El modo sin conexión prueba tres lecturas de un resultado sintético. Las tres preguntas de comprensión quedan marcadas como bloqueadas. El modo real llama al intérprete y al transporte existentes, sin levantar workers ni escribir tareas. La entrada es sintética. El proveedor recibe tres preguntas sobre ingresos variables, un mes sin cobros y una reformulación contextual. Las siguientes tres preguntas, de fuente, perfil y monto total, deben resolverse con los resultados suministrados sin llamadas extra.

Para ejecutar posteriormente en AWS desde una instancia autorizada con systemd, usar una copia revisada del código y el entorno virtual ya instalado. El bloque presupone el directorio habitual de Sarela tras una publicación autorizada. Para una copia aislada cambiar únicamente CODE por el directorio extraído y legible por el usuario del agente. No imprimir el archivo de entorno ni pasar la clave por argumentos.

```bash
set -euo pipefail
BASE=/home/ubuntu/finora
CODE="$BASE"
PY="$BASE/.venv-agent/bin/python"
test -f "$CODE/agent_service/evaluate_brain.py"
test -x "$PY"
cd "$CODE"
"$PY" -B -m agent_service.evaluate_brain
RUN_AS=$(systemctl show sarela-agent -p User --value)
test -n "$RUN_AS"
sudo systemd-run --quiet --wait --pipe --collect --uid="$RUN_AS" \
  --working-directory="$CODE" --property=EnvironmentFile=/etc/sarela/agent.env \
  --setenv=EVAL_MAX_CALLS=3 --setenv=EVAL_MAX_TOKENS=18000 \
  --setenv=EVAL_MAX_USD=0.03 --setenv=EVAL_INPUT_USD_M=0.40 \
  --setenv=EVAL_OUTPUT_USD_M=1.60 \
  "$PY" -B -m agent_service.evaluate_brain --real
```

Comprobar antes de ejecutar que el modelo configurado en SARELA_AGENT_MODEL y sus tarifas coincidan. Los valores de entrada y salida en USD por millón corresponden al [modelo predeterminado gpt-4.1-mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini). Si se usa otro modelo o cambian los precios, sustituir ambas tarifas. El límite de gasto es una estimación conservadora local, no un tope de facturación del proveedor. El evaluador reserva bytes UTF-8 más margen y salida máxima antes de cada petición. Con uso reportado descuenta el excedente reservado. Si falta uso mantiene la reserva. No aplica descuentos de caché. No reintenta llamadas fallidas.

El JSON solo expone modalidad, modelo, caso, métricas, estado y clase de error. Código 0 indica que pasaron los casos ejecutables en ese modo. Código 1 indica una aserción semántica o de recuperación fallida y 2 detención por configuración, límite o fallo técnico. Las comprobaciones de palabras y operación orientan la revisión. Para juzgar naturalidad, un auditor debe repetir en staging las preguntas con reformulaciones propias y revisar continuidad, precisión, tono y negativa a inventar. No se debe dar por validada con el transporte sintético.

## Reproducción de pruebas

Desde la raíz en PowerShell, con JDK 25, Maven, Node, dependencias de frontend, Python del proyecto y motores Playwright instalados, ejecutar

```powershell
git status -sb
git diff --check dc57fe8 HEAD
$env:OPENAI_API_KEY=''
$env:SARELA_INTERNAL_DEBT='false'
$env:SARELA_ACTION_MODE='DISABLED'
Push-Location backend
mvn -B verify
Pop-Location
.venv/Scripts/python.exe -B -m unittest discover -t . -s agent_service
Push-Location frontend
npm test -- --watch=false --browsers=ChromeHeadless
foreach ($target in 'build','qa:domain','qa:legal','qa:brand','qa:seo','qa:prerender','qa:public','qa:browser') {
  npm run $target
  if ($LASTEXITCODE) { throw $target }
}
Pop-Location
$it='frontend/scripts/test-credit-integration.py'
.venv/Scripts/python.exe -B $it
.venv/Scripts/python.exe -B $it --webkit
.venv/Scripts/python.exe -B $it --actions
```

Para PostgreSQL preparar tres bases desechables en loopback. Partir de un volcado SQL de **solo esquema** hasta V2_16, sin propietarios ni permisos externos, con el rol local sarela_test. El script de consentimiento ajusta una fecha de expiración en su propia base. No apuntarlo a instancias compartidas. Usar psql y createdb de PostgreSQL 16 en PATH.

```powershell
$env:PGHOST='127.0.0.1'
$env:PGPORT='55781'
$env:PGUSER='sarela_test'
$schema=Read-Host 'Ruta del esquema SQL de QA V2_16'
foreach ($db in 'sarela_qa811b','sarela_qa811consent','sarela_memory_e2e') {
  createdb $db
  if ($LASTEXITCODE) { throw 'Se requiere una base nueva' }
  psql -X -v ON_ERROR_STOP=1 -d $db -f $schema
  if ($LASTEXITCODE) { throw 'Esquema' }
  psql -X -v ON_ERROR_STOP=1 -d $db -f backend/sql/V2_17__brain_context.sql
  if ($LASTEXITCODE) { throw 'V2_17' }
}
$env:SARELA_QA_DATABASE_URL='jdbc:postgresql://127.0.0.1:55781/sarela_qa811b'
.venv/Scripts/python.exe -B $it --brain-validation
$env:SARELA_QA_DATABASE_URL='jdbc:postgresql://127.0.0.1:55781/sarela_qa811consent'
.venv/Scripts/python.exe -B $it --consent-validation
$env:SARELA_QA_DATABASE_URL='jdbc:postgresql://127.0.0.1:55781/sarela_memory_e2e'
.venv/Scripts/python.exe -B $it --memory-postgres
```

Repetir además BrainRestartIT según [Parte 1](AVANCE_HITO_8_1_1_PARTE_1.md). Las capturas de los dos nuevos recorridos se escriben en docs/hito8_1_1. Usar una copia de auditoría para preservar el juego original.

## Casos a desafiar

1. Preguntar por inflación y pedir un ejemplo después de cambiar de tema. Solicitar un resumen y comparar con el historial. Repetir con vocabulario distinto.
2. Introducir monto y plazo por separado, cortar la respuesta una vez aceptado el POST, reintentar, indicar finalidad, recargar y abrir el historial. Debe existir una sola tarea hasta que se pida explícitamente modificar el monto.
3. Contrastar las seis respuestas con las fuentes y comprobar que no aumenta la cola. Probar productos distintos en una página, tasas cambiantes, rangos contradictorios y formularios sin evidencia suficiente.
4. Usar una sesión ajena para intentar leer el chat y decidir una autorización. Verificar rechazo. No compartir tokens ni capturas de clientes. Confirmar 429 con Retry-After, expiración, revocación y rechazo del reenvío después de incertidumbre.
5. En producción, una vez autorizado el despliegue, limitar la auditoría a salud, configuración efectiva sin secretos, navegación con cuenta de auditoría y métricas agregadas. No activar simulación ni enviar formularios reales. Mantener el hito abierto hasta registrar el dictamen independiente.
