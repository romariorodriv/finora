# Sarela — base para reconstruir Credit

Esta rama experimental conserva Angular, autenticación Google, sesión, cuenta,
privacidad y feedback. Retira el motor anterior de crédito, incluida la cola,
memoria, investigación, ejecutores y su historial. Credit está deshabilitado
hasta reconstruirlo y probarlo paso a paso. No se ha desplegado esta rama.

## Estructura
- `frontend/`: interfaz Angular existente.
- `agent_service/api/`: única API Python (FastAPI), acceso y privacidad.
- `backend/sql/`: esquema existente y limpieza manual del agente retirado.

No hay worker de IA, navegador, memoria ni tablas nuevas. El descubrimiento
de páginas con OpenAI se prueba por consola, separado de la aplicación. Usamos una
sola base PostgreSQL. Se mantienen las tablas ajenas a Credit y sus permisos de
privacidad; sus funciones financieras antiguas no se reactivan.

## Desarrollo
Node 20/22, Python 3.11 y PostgreSQL existente con esquema compatible.
Configurar variables privadas según [.env.example](.env.example).
```bash
python -m pip install -r agent_service/requirements.txt
python -m uvicorn agent_service.api.main:create_app --factory --host 127.0.0.1 --port 8080 --no-access-log
```
En otra terminal:
```bash
cd frontend
npm ci
npm start
```

## Pruebas
```bash
python -m unittest discover -t . -s agent_service -v
cd frontend
npm run build
npm test -- --watch=false --browsers=ChromeHeadless
```
CI utiliza PostgreSQL desechable para comprobar la eliminación; nunca la base
de producción.

## Siguiente etapa
Primero validar descubrimiento de páginas citadas, sin navegación:
```bash
python -m agent_service.credit.search 3000 12
```
Si `OPENAI_API_KEY` no existe en el entorno, se pide sin mostrarla. El modelo
predeterminado es `gpt-6-luna`; `SARELA_SEARCH_MODEL` permite cambiarlo si la
cuenta tiene acceso a otro modelo compatible con Responses y web_search.
Una solicitud al proveedor, hasta dos llamadas a herramientas integradas y
1200 tokens de salida, sin reintentos. El consumo real de entrada y búsqueda
depende del proveedor. Las métricas no equivalen al coste facturado; si el
proveedor no devuelve una métrica, queda nula. Los enlaces citados no están
verificados ni prueban que exista un crédito para el objetivo.

Luego validar navegación de URL, identificación de campos y consulta autorizada.
No introducir colas, memoria ni persistencia nueva hasta justificar su necesidad.

- [Operación y limpieza de Credit](docs/OPERACION.md)
- [API](docs/API.md)
- [Arquitectura](docs/ARQUITECTURA.md)
- [Seguridad](docs/SEGURIDAD.md)

La versión previa permanece en Git: commit `49137760fe413bcee870da49760a18bef03d94e7`.
