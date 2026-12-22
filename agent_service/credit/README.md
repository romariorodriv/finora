# Credit — guía del código

Esta carpeta contiene el agente mínimo en construcción. Sus pruebas por consola
no requieren PostgreSQL. La API de cuenta ofrece una integración experimental
para el frontend, descrita en los puntos 9 y 10.

| Archivo | Responsabilidad |
| --- | --- |
| `search.py` | Recibe monto y plazo, busca candidatos citados mediante OpenAI Web Search y devuelve URLs. |
| `browser.py` | Abre una página con Playwright, lee los elementos visibles y devuelve una observación o un error de acceso. |
| `decision.py` | Reduce esa observación, pide una decisión a OpenAI y valida los identificadores elegidos. No navega. |
| `flow.py` | Coordina búsqueda, selección revisada, navegación y requisitos; en los modos de prueba conecta además la pausa y el rellenado. |
| `requirements.py` | Separa datos faltantes, disponibles, consentimientos y campos por revisar, sin otra llamada a la IA. |
| `form.py` | Rellenado de prueba con datos ficticios de controles observados; comprueba identidad, valores y cambios de DOM. No navega a entidades ni envía formularios. |
| `submission.py` | Recibe un evento de envío únicamente en nuestra página ficticia; comprueba la respuesta local. |
| `__init__.py` | Identifica el paquete Python. No ejecuta el agente. |
| `tests/` | Pruebas del buscador, navegador, flujo, requisitos y rellenado. No forman parte de la ejecución del agente. |

## Orden de lectura y pruebas

Desde la raíz del repositorio, con el entorno virtual activo y Chromium
instalado:

1. `python -m agent_service.credit.search 3000 12` — descubre candidatos.
2. `python -m agent_service.credit.browser https://example.com/` — prueba la lectura de una URL revisada.
3. `python -m agent_service.credit.flow https://example.com/ 3000 12` — ejecuta el flujo de una URL revisada.

También se puede buscar y navegar en el mismo comando (ver integración más
abajo). En modo público se revisa un lote o una URL; cada recorrido de una
entidad comparte un contexto y pestaña desechables, sin introducir valores.
El flujo sigue este recorrido:

```text
flow.py (URL inicial, monto, plazo)
  -> browser.py (ReadSession.read)
       -> error: terminar sin llamar al modelo
       -> página leída: decision.py (compact_observation, decide)
            -> FOLLOW_LINK: flow.py valida y repite con el enlace observado
            -> PREQUALIFICATION_FOUND / APPLICATION_FOUND / SIMULATOR_FOUND:
               requirements.py: devolver la fuente, campos y lista de datos candidatos
            -> USER_INTERVENTION / STOP / error: terminar
```

Máximo tres páginas y una llamada al modelo por página legible. No se
rellenan ni se envían formularios, ni se aceptan consentimientos.
El flujo registra sus pasos y consumo. Solo usar URLs públicas de confianza
revisadas por el operador: faltan controles de aislamiento de red antes de
integrar con la API o desplegar. Ver las limitaciones en el README principal.

## Punto 5: identificar datos faltantes

```bash
python -m agent_service.credit.flow https://example.com/ 3000 12 --available email
```

`--available email` simula que el perfil tiene correo. Se puede repetir con otros
tipos admitidos (consulta `flow --help`); no introducir un correo real, DNI ni
otros valores. Sin este indicador se considera desconocida la disponibilidad de
datos de perfil. El objetivo ya aporta monto y plazo. No se conecta al usuario
autenticado ni se transmite disponibilidad del perfil al modelo.

La misma decisión de IA clasifica los campos observados con un vocabulario
común (ninguna plantilla por entidad). Python comprueba sus identificadores y
genera `requirements`:

- `missing_data`: datos candidatos que faltan; no prueba que sean obligatorios.
- `available_data`: tipos disponibles del objetivo o del perfil simulado.
  Esto no comprueba validez, compatibilidad con las opciones ni autorización.
- `consents_to_review`: consentimientos que el usuario tendría que revisar.
- `manual_review`: campos ambiguos, secretos, archivos, campos deshabilitados
  o datos de perfil en un simulador; no solicitar desde este flujo.
- `ignored_marketing`: casillas promocionales no marcadas como requeridas;
  se dejan sin seleccionar. Si la página las declara requeridas, van a revisión.
- `execution_enabled: false`: solo diagnóstico, sin recoger ni enviar valores.

Cada campo conserva su id, etiqueta y opciones observadas. Se indica
`HTML_REQUIRED` solo si el navegador observó ese atributo/señal accesible;
`UNCONFIRMED` no equivale a opcional. Si no se encuentra un formulario,
`requirements` es nulo. El plan no verifica requisitos del prestamista ni
autoriza acciones. No hay llamadas adicionales a OpenAI; la clasificación
puede añadir algunos tokens a la decisión existente.

## Punto 6: rellenado aislado sin OpenAI

```bash
python -m agent_service.credit.form all
```

El comando acepta exclusivamente `all`, `html`, `javascript` o `progressive`.
Abre páginas sintéticas incluidas en el código, con un contexto desechable
sin red, valores ficticios y una decisión simulada que tiene el mismo esquema
que la IA. La prueba no usa API key ni consume tokens. No admite URL, perfil
o valores personales. El descubrimiento público normal (`flow.py discover`) sigue
en modo lectura; el modo explícito del punto 8 es independiente.

El módulo comparte el detector de campos del navegador. Captura los elementos
de la misma página, compara identidad y metadatos antes y después de cada
interacción, utiliza `fill` o `select_option` y comprueba el valor escrito.
No pulsa botones ni acepta consentimientos. Admite cambiar una selección
HTML inicial o deshabilitada en la prueba ficticia; no reemplaza otros valores existentes.
Las opciones ambiguas, controles no soportados, campos desconocidos,
secretos y duplicados requieren revisión. Solo se prueban elementos nativos de
la página principal; no widgets personalizados ni iframes.

Resultados esperados:
- `html`: `FILLED_PENDING_REVIEW`, tres campos verificados; consentimiento
  y marketing intactos.
- `javascript`: `FILLED_PENDING_REVIEW`, tres campos renderizados por JS.
- `progressive`: `FORM_CHANGED`. Aparece un campo nuevo; el resultado
  incluye `current_fields` (sin valores) y requiere reclasificar. No se continúa
  usando IDs antiguos, incluso si un elemento reemplazado parece idéntico.

`attempted_fields` muestra las acciones intentadas; `filled_fields` registra
las que se verificaron en su momento. Si cambia la página o falla una
verificación final no se considera listo el formulario. La pausa de
estabilización es acotada, no garantiza detectar cambios arbitrariamente tardíos.
No hay rollback de campos en este diagnóstico: se cierra el contexto.
`submitted: false`, `execution_enabled: false` en todos los casos.
No usar esta prueba como ejecutor público o de producción. El punto 8 reutiliza este rellenador con una sesión de prueba mantenida.
Los datos reales y la revisión de destino/efectos siguen pendientes.

## Punto 7: integrar el recorrido

### Sin red ni IA: ensayo completo

```bash
python -m agent_service.credit.flow demo 3000 12
```

Usa búsqueda y decisiones simuladas sobre dos páginas sintéticas (portada y
formulario nativo). La navegación y el rellenado sí usan Chromium real. El
coordinador común sigue el enlace de la portada y calcula los datos faltantes
con el correo ficticio ya disponible. Cuando la consola muestre la pausa,
escribir exactamente `demo` y pulsar Enter para aportar solo datos ficticios,
o solo Enter para cancelar. No introducir DNI, correo ni otros valores reales.
El contexto, la página y los elementos observados permanecen vivos durante la
pausa. El rellenado vuelve a validar esos elementos; si cambiaron, se detiene.
Se espera `FILLED_PENDING_REVIEW`, dos páginas, tres campos verificados en
`research.continuation`, cero llamadas/tokens y ningún envío. La cancelación
devuelve `CANCELLED` y no rellena campos.

### Búsqueda y navegación pública combinadas

```bash
python -m agent_service.credit.flow discover 3000 12 --available email
```

Usa la API key como antes. Se ejecuta una búsqueda enfocada en consultas
preaprobadas y solicitudes públicas. Se descartan documentos descargables por
extensión, se eliminan duplicados y se conserva la cita con mejores señales
por familia aproximada de dominios (no es prueba de identidad ni permiso de
navegación). El orden se calcula con texto y URL, sin otra llamada a IA. Los
resultados brutos permanecen en `discovery`, y `ranked_candidates` y
`excluded_candidates` permiten comprobar el filtro.

Revisa todas las URLs mostradas (hasta seis). Escribe `s` para autorizar el
lote completo; un número autoriza solo esa cita; Enter cancela.
No navega si la búsqueda fue incompleta o la selección no es válida.
Cada candidato abre una sesión independiente, con hasta tres páginas. Un 403
se reporta sin interpretación ni reintento y se continúa con el próximo
candidato autorizado. Se detiene al encontrar una pantalla de consulta o
solicitud, no confundida con una aprobación. Un simulador se conserva como
resultado alternativo mientras se busca una consulta. La IA interpreta el
significado de los campos y botones; Python solo comprueba identificadores,
tipos, existencia de campos pertinentes habilitados y algún botón observado
para consulta/solicitud (los simuladores requieren un campo de monto/plazo).
No hay listas de palabras obligatorias ni reglas por entidad.
Una contraseña visible, autenticación o falta de evidencia estructural devuelve
`INSUFFICIENT_FORM_EVIDENCE` y pasa al siguiente candidato autorizado sin
reintentar la interpretación. `evidence_error` explica la causa local y
`rejected_decision` conserva la propuesta y razón de la IA para diagnóstico
(también en `attempts[].diagnostic` si se continúa con otro candidato).
Una decisión semántica puede estar equivocada: el filtro no verifica la
relación entre botones y campos ni la legitimidad de la entidad. Un error
del proveedor o una decisión estructuralmente inválida detiene el lote.
No hay otra llamada de IA.

Límites totales: hasta seis candidatos autorizados, seis intentos de página y
cuatro llamadas de decisión, más una petición de búsqueda. Cada candidato
dispone de hasta tres páginas, reservando primero una por cada destino autorizado aún no visitado, sujeto al presupuesto restante de páginas y decisiones. `attempts`,
`pages_attempted`, `decision_requests`, `total_tokens` y `remaining_budget`
registran el uso combinado sin sumar usos desconocidos como cero.
`candidate_counts` distingue descubiertos, revisables, autorizados, intentados,
pendientes autorizados y no autorizados; los índices (desde 1) corresponden
a `ranked_candidates`. `AUTHORIZED_CANDIDATES_EXHAUSTED` solo significa que
se intentó todo el lote autorizado; `BUDGET_EXHAUSTED` indica que quedaron
candidatos autorizados sin intentar por falta de presupuesto. Si no se confirma
una consulta en el lote, `NO_ACTIONABLE_CHANNEL` no equivale a un rechazo
de crédito. Los límites controlan llamadas, no garantizan un coste fijo.
El comando público normal no invoca el rellenado ni pide o envía datos personales.
No ejecutar con URLs arbitrarias ni publicar como endpoint; siguen pendientes
aislamiento de red, canal autorizado y consentimiento antes de una consulta real.

## Punto 8: prueba pública con rellenado ficticio y red desconectada

```bash
python -m agent_service.credit.flow https://example.com/ 3000 12 --fill-test
```

Este modo solo permite una URL HTTPS de confianza revisada por el operador;
no acepta `discover`, `demo`, `--available` ni valores de perfil reales.
Se conserva la misma sesión, pestaña y elementos antes de la interpretación.
Cuando el agente presenta el destino y los datos candidatos faltantes,
introducir exactamente `demo` para continuar con un perfil ficticio fijo
(correo disponible, número de documento y teléfono de prueba), o Enter para
cancelar. No introducir datos personales.

Antes de cualquier escritura, el interceptor bloquea GET, HEAD y cualquier
otro método, y el contexto se pone offline. WebSockets y service workers
continúan bloqueados. No se reactiva la red: el contexto se cierra al terminar.
No es aislamiento de red a nivel de SO; usar exclusivamente datos ficticios.
Se reutiliza el rellenador de controles nativos: comprueba identidad,
metadatos, disponibilidad, valores y cambios del DOM. Solo permite cambiar
una opción inicial nativa o un marcador deshabilitado a una opción inequívoca
en la prueba ficticia; no reemplaza otros valores existentes distintos.
Para teléfonos, usa eventos normales de teclado y verifica los mismos
dígitos en el mismo orden (puede ignorar separadores de presentación, nunca
dígitos adicionales, eliminados o cambiados). No pulsa botones, confirma
consentimientos o acepta publicidad. Un valor ya coincidente puede contarse
como verificado. Si devuelve `VALUE_MISMATCH`, `mismatch` identifica el
campo y las longitudes observadas sin mostrar sus valores.

La salida JSON muestra `research_status`, `continuation.status`,
`filled_fields` verificados y `review_fields` pendientes. No registra
los valores introducidos, no vuelve a llamar a IA tras rellenar y no observa
un DOM modificado que pueda reflejar esos valores. `network_frozen: true`
indica que se activaron los controles de desconexión; `blocked_during_fill`
cuenta solo solicitudes vistas por el interceptor, no todas las posibles
actividades de red. No se mantiene abierto el navegador para enviar.
Estados esperados:
- `FILLED_PENDING_REVIEW`: campos verificados localmente, no una evaluación real.
- `CANCELLED`: el operador no autorizó el ensayo.
- `NETWORK_FREEZE_FAILED`: no se pudieron activar los controles; no se escribe.
- `FORM_CHANGED`, `FIELD_ALREADY_FILLED`, `MISSING_VALUES` u otro error
  concreto: detenerse sin adivinar ni reintentar. No se reclasifica después
  de escribir.

El modo normal sigue siendo solo lectura. La prueba no autoriza el envío
ni certifica que el prestamista acepte los valores. El envío real, los datos
personales y la integración con frontend siguen pendientes.

## Pruebas automáticas

```bash
python -m unittest discover -t . -s agent_service/credit/tests -v
```

Se usan respuestas simuladas y páginas sintéticas; no se gastan créditos de
OpenAI. Las pruebas reales de Chromium requieren el navegador y su sandbox.

## Puntos 9 y 10: autorización, envío de prueba e integración local

El punto 9 todavía **no permite enviar una solicitud real**. Se prueba el
evento de envío de un formulario propio sin red mediante una segunda
confirmación explícita:

```cmd
python -m agent_service.credit.flow demo 3000 12 --submit-demo
```

Escribir `demo` para rellenar los datos ficticios y luego `enviar-demo`
para pulsar el botón del formulario de prueba. El receptor local intercepta
el evento y muestra una respuesta ficticia. Esperado: `DEMO_RECEIVED`,
`fixture_submitted: true`, `submitted: false`, cero tokens. No representa
una petición HTTP a un prestamista. Cancelar la segunda confirmación no pulsa
el botón. No se aceptan datos reales ni se marcan consentimientos.

El punto 10 conecta Angular con la API autenticada existente y el motor:

- `POST /api/v1/credit/search`: recibe solo monto/plazo. Una búsqueda, devuelve
  candidatas citadas; no presupone identidad del prestamista ni elegibilidad.
- `POST /api/v1/credit/inspect`: investigación pública de solo lectura o diagnóstico local. El usuario revisa
  los destinos; un identificador de búsqueda de un solo uso, ligado a la cuenta
  y vigente por cinco minutos, permite revisar el lote. Reutiliza la búsqueda,
  navegador y presupuesto existente. Solo en local prueba opcionalmente el rellenado ficticio
  en la sesión desconectada, sin otra llamada de IA.
- `POST /api/v1/credit/demo`: ensayo ficticio local, con autorización explícita
  y sin datos del perfil ni envío a terceros.

No se agregan tablas ni cola. Solo se conserva temporalmente la búsqueda
en memoria; un proceso, máximo 32 búsquedas pendientes, una operación a la vez
y diez segundos como mínimo entre búsquedas. Sin reintentos automáticos.
El servidor comprueba sesión, origen, confirmaciones y tipos de las solicitudes.
En producción, la inspección se activa explícitamente con
`SARELA_CREDIT_PUBLIC_RESEARCH=1` y cookies seguras. El demo y el rellenado
continúan prohibidos. La investigación usa Chromium con sandbox y un proxy
CONNECT HTTPS efímero que comprueba el DNS y conecta a direcciones públicas
literales. No es aislamiento de egreso a nivel del SO. El operador debe
verificar el sandbox y la conectividad segura del entorno antes de habilitarlo.
No se agregan servicios ni almacenamiento persistente.

### Ejecutar en Windows

Usar una configuración de desarrollo ya funcional de PostgreSQL y Google
OAuth (ver `agent_service/api/README.md` y `.env.example`), nunca secretos
ni base de producción. Instalar Chromium y configurar la clave de OpenAI en
las variables privadas del proceso, no en Angular:

```cmd
set SARELA_CREDIT_SEARCH=1
set SARELA_CREDIT_LOCAL_RESEARCH=1
python -m uvicorn agent_service.api.main:create_app --factory --host 127.0.0.1 --port 8080 --no-access-log
```

En otra terminal, `cd frontend`, `npm ci`, `npm start`.
Iniciar sesión en http://localhost:4200, abrir Credit, ingresar monto/plazo,
buscar, revisar los dominios, marcar la autorización de inspección y, si se
desea, la prueba de rellenado ficticio. La sección «Prueba local de envío»
es independiente y no consume IA. No usar la configuración local en AWS.
Las inspecciones se limitan a URLs citadas que el operador considere de
confianza; el sandbox/interceptor no aíslan la red privada o metadata del SO.
Usar un entorno local de prueba sin acceso a redes privadas sensibles.

Para pruebas reales, el usuario abre la página de la entidad y consulta allí
personalmente. No se recogen DNI/teléfono ni se envían datos reales desde Sarela.
El envío automático real queda pendiente de una vía autorizada por la entidad
y un entorno de ejecución aislado, con revisión de datos y consentimiento
antes de la transmisión. No se afirma que la entidad haya evaluado al usuario.



## Memoria mínima de canales públicos

En producción, configurar `SARELA_CREDIT_MEMORY_PATH` con una ruta absoluta en
un directorio privado y escribible por el usuario del backend (por ejemplo,
`/var/lib/sarela/credit-memory.json`). No se requiere otra base de datos,
servicio, cron ni entrenamiento de modelos.

- Se recuerdan únicamente URL públicas inspeccionadas, estado y fecha.
  No se guardan objetivos, perfiles, campos, correos, resultados crediticios ni
  consentimientos. Los casos de demo no alimentan esta memoria.
- Un formulario de consulta/solicitud detectado se recuerda hasta siete días;
  los fallos de acceso/interpretación pública hasta 24 horas. Una nueva
  inspección satisfactoria renueva la fecha. Los errores del proveedor de IA
  no invalidan un canal.
- Una búsqueda normal usa primero las rutas previamente comprobadas, con cero
  llamadas de descubrimiento web; una nueva inspección sigue necesitando
  autorización, navegador y clasificación. No se afirma que el monto/plazo
  solicitado sea elegible ni que exista una oferta. Si no hay rutas vigentes,
  se hace una sola búsqueda web. El usuario puede elegir buscar nuevas páginas.
- En una búsqueda nueva se evitan las rutas recientes exactas (sin parámetros
  ni fragmentos), no se bloquean entidades enteras. La búsqueda y la inspección
  conservan sus presupuestos actuales; no hay exploración infinita.
- El operador puede iniciar una investigación manual con el mismo navegador
  público aislado, las variables de producción y autorización interactiva:

```bash
python -m agent_service.credit.memory verify 'https://ruta-publica-revisada.example/' 3000 12
python -m agent_service.credit.memory discover 3000 12
python -m agent_service.credit.memory list
```

`verify` comprueba una URL introducida por el operador; `discover` busca
alternativas y pide autorización de la lista antes de leerlas. Las pruebas
son públicas y de solo lectura, sin rellenar ni enviar formularios.
