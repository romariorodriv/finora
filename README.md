# Sarela — base para reconstruir Credit

Esta rama experimental conserva Angular, autenticación Google, sesión, cuenta,
privacidad y feedback. Retira el motor anterior de crédito, incluida la cola,
memoria, investigación, ejecutores y su historial. Credit integra búsqueda pública, revisión de páginas y un ensayo de envío ficticio local.
El usuario continúa en el sitio de la entidad; no se envían datos reales.

## Estructura
- `frontend/`: interfaz Angular existente.
- [`agent_service/credit/`](agent_service/credit/README.md): pruebas del agente Credit por consola.
- `agent_service/api/`: única API Python (FastAPI), acceso y privacidad.
- `backend/sql/`: esquema existente y limpieza manual del agente retirado.

No hay worker de IA, memoria persistente ni tablas nuevas. El navegador de
diagnóstico se puede ejecutar por consola o mediante la API local explícitamente
habilitada. La API de producción permite activar la investigación pública de
solo lectura de manera independiente, sin habilitar el rellenado de prueba. Usamos una sola base PostgreSQL. Se mantienen las tablas ajenas a Credit y sus permisos de
privacidad; sus funciones financieras antiguas no se reactivan.

## Investigación en producción

Conservar la autenticación y el único backend. Configurar en el servidor
`SARELA_CREDIT_SEARCH=1`, `SARELA_CREDIT_LOCAL_RESEARCH=0` y, tras comprobar
el sandbox y el acceso de red pública, `SARELA_CREDIT_PUBLIC_RESEARCH=1`.
Instalar Chromium para Playwright si aún no está instalado. Mantener cookies
seguras y la API en loopback detrás de Nginx.

Buscar desde Angular, revisar los enlaces encontrados, autorizar la inspección
y verificar la lista de campos o los errores de navegación. La inspección
reutiliza la búsqueda; nunca recibe valores personales, ni rellena ni envía
formularios reales. Si Chromium no puede arrancar, se conservan los enlaces
para que el usuario continúe directamente.

La navegación pública usa el sandbox de Chromium y un proxy HTTPS local
efímero que valida todas las direcciones DNS y conecta a una IP pública
literal. Es defensa en profundidad; no equivale al aislamiento de egreso por
el sistema operativo contra un proceso comprometido.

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

### Prueba de decisión y navegación limitada (consume OpenAI)

```bash
python -m unittest agent_service.credit.tests.test_flow -v
python -m agent_service.credit.flow https://example.com/ 3000 12
```

La primera instrucción usa respuestas simuladas, sin consumir créditos. La
segunda parte de una URL inicial pública revisada por el operador. El modelo
recibe una observación compacta, no HTML bruto, y devuelve una acción JSON con
identificadores de enlaces/campos observados. Python verifica la acción y sigue
solo enlaces HTTPS de la misma familia de hostname: si el sitio inicial es
`www.example.com`, permite `example.com` y sus subdominios; si no tiene
`www`, se limita al hostname inicial y sus subdominios. Esto no es una
verificación de identidad ni un control de egress. Un redirect fuera de alcance
detiene la interpretación, no impide que Chromium haya realizado la petición.

Una sesión desechable comparte contexto y pestaña durante el recorrido.
Máximo tres páginas (dos enlaces adicionales) y una llamada sin herramientas
a OpenAI por página legible; cero llamadas ante error de acceso. El modelo
predeterminado es `gpt-6-luna` (configurable con `SARELA_DECISION_MODEL`).
La salida registra las acciones, tokens del proveedor, campos seleccionados
y el estado de finalización. Un campo sin atributo HTML required no implica
que sea opcional. No se aprueban préstamos, se solicitan datos personales ni
se aceptan consentimientos. Los candidatos encontrados aún necesitan verificar
su identidad, requisitos y permiso de ejecución. Sin memoria persistente.
Sigue siendo una prueba local con URL de confianza; no publicar como endpoint.

### Prueba de identificación de datos faltantes

```bash
python -m agent_service.credit.flow https://example.com/ 3000 12 --available email
```

El nuevo bloque `requirements` clasifica los campos seleccionados en la misma
decisión de IA: datos candidatos faltantes, disponibles, consentimientos,
marketing y revisión manual. `--available email` solo simula disponibilidad
(no introducir valores personales). No se recoge ni se envía información.
Ver [guía de Credit](agent_service/credit/README.md) para las métricas y límites.

### Prueba de rellenado local (sin OpenAI)

```bash
python -m agent_service.credit.form all
```

Tres escenarios sintéticos sin red: HTML, JavaScript y campos progresivos.
Los dos primeros deben reportar `FILLED_PENDING_REVIEW`; el último,
`FORM_CHANGED`. Se comprueban elementos y valores, no se pulsa enviar ni se
aceptan consentimientos. El comando no acepta URLs externas ni valores reales.
El flujo público normal sigue siendo de solo lectura. Ver [guía de Credit](agent_service/credit/README.md).

### Prueba del recorrido integrado

```bash
python -m agent_service.credit.flow demo 3000 12
```

Sin red ni OpenAI: búsqueda y decisiones simuladas, navegación real de dos
páginas sintéticas y pausa para continuar con datos ficticios. Escribir
`demo` al pedirlo (Enter solo cancela); se espera `FILLED_PENDING_REVIEW`.
No se introduce ningún dato real ni se envía el formulario.

```bash
python -m agent_service.credit.flow discover 3000 12 --available email
```

Búsqueda pública real, ordenada localmente por señales de consulta/solicitud.
Revisa las URLs y escribe `s` para autorizar todo el lote mostrado, hasta seis
candidatos (o el número de una sola URL). No se navega por destinos no autorizados. Si un canal no se puede leer,
se prueba el siguiente autorizado sin repetir la búsqueda.
Máximo tres páginas por candidato, seis intentos de página y cuatro llamadas
de decisión en total, además de la búsqueda. Sin rellenado ni envío real.
Ver [guía de Credit](agent_service/credit/README.md).

### Punto 8: prueba de rellenado en un portal público (sin envío)

```bash
python -m agent_service.credit.flow https://example.com/ 3000 12 --fill-test
```

Usar una URL HTTPS de confianza revisada manualmente. El modo explícito
conserva la misma página y los elementos observados. Revisar la fuente y
los campos, escribir `demo` para autorizar únicamente datos ficticios
o Enter para cancelar. Antes de escribir, el contexto se pone offline
y su interceptor bloquea todas las solicitudes. No se reabre la red ni
se pulsan botones o casillas; el contexto se descarta. No se admiten
datos personales, búsqueda masiva ni `--available` en este modo.
Se espera `FILLED_PENDING_REVIEW` con los campos verificados; cualquier
cambio, control ambiguo o fallo de desconexión detiene la prueba.
No implica evaluación del prestamista. No se ejecuta en producción.

Siguiente: validar la prueba con formularios reales en el entorno local.
La ejecución con datos reales y envío requiere una autorización específica,
verificación del destino y garantías de aislamiento y privacidad adicionales.
No introducir colas, memoria ni persistencia nueva hasta justificar su necesidad.

- [Operación y limpieza de Credit](docs/OPERACION.md)
- [API](docs/API.md)
- [Arquitectura](docs/ARQUITECTURA.md)
- [Seguridad](docs/SEGURIDAD.md)

La versión previa permanece en Git: commit `49137760fe413bcee870da49760a18bef03d94e7`.



- [MoneyCambio: comparación y alertas](docs/MONEYCAMBIO.md)
