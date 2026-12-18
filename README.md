# Sarela — base para reconstruir Credit

Esta rama experimental conserva Angular, autenticación Google, sesión, cuenta,
privacidad y feedback. Retira el motor anterior de crédito, incluida la cola,
memoria, investigación, ejecutores y su historial. Credit está deshabilitado
hasta reconstruirlo y probarlo paso a paso. No se ha desplegado esta rama.

## Estructura
- `frontend/`: interfaz Angular existente.
- `agent_service/api/`: única API Python (FastAPI), acceso y privacidad.
- `backend/sql/`: esquema existente y limpieza manual del agente retirado.

No hay worker de IA, memoria ni tablas nuevas. El navegador de diagnóstico
solo se ejecuta manualmente y separado de la API. El descubrimiento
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

### Prueba manual de navegación (sin OpenAI)

```bash
python -m playwright install chromium
python -m agent_service.credit.browser https://example.com/
```

Indicar una o varias URLs HTTPS públicas previamente seleccionadas por el
operador; máximo seis por ejecución. El proceso abre Chromium con sandbox,
un contexto nuevo por página, y registra estado HTTP, enlaces, texto y campos
visibles sin rellenar valores ni pulsar botones. Se permiten recursos públicos
GET/HEAD (incluidos scripts, CSS y lecturas dinámicas); se bloquean otros
métodos, WebSockets y service workers. El límite de 120 solicitudes es para
las solicitudes observadas por el interceptor, no una garantía de egress.
No se interpreta un 403, PDF o timeout como una página leída.

**Solo diagnóstico local con URLs de confianza.** La comprobación DNS y el
interceptor no son una frontera contra redirecciones, DNS rebinding o otros
canales del navegador. No ejecutar con URLs arbitrarias de usuarios ni en el
backend de producción: antes de integrar o probar en AWS, usar un entorno de
navegación aislado sin acceso a la red privada, metadata ni secretos. Si el
sandbox no está disponible, no se desactiva. No procesa el interior de iframes,
no navega enlaces y no clasifica formularios todavía.

Siguiente: interpretar campos, navegar de forma controlada y consulta autorizada.
No introducir colas, memoria ni persistencia nueva hasta justificar su necesidad.

- [Operación y limpieza de Credit](docs/OPERACION.md)
- [API](docs/API.md)
- [Arquitectura](docs/ARQUITECTURA.md)
- [Seguridad](docs/SEGURIDAD.md)

La versión previa permanece en Git: commit `49137760fe413bcee870da49760a18bef03d94e7`.
