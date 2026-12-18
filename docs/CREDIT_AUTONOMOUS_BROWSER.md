# Browser Engine de Sarela

`agent_service/tools/browser.py` recibe una URL semilla, un objetivo público y las instrucciones del especialista. Abre un contexto de Chromium, obtiene texto visible, enlaces, formularios, campos, botones y señales de intervención. Devuelve evidencia estructurada. Credit proyecta esas observaciones a su contrato en `discovery.py` y `autonomous_browser.py`.

Con modelo configurado, `core/engine.py` entrega la observación al modelo. `ToolRegistry` autoriza seguir un enlace visible por índice, abrir controles públicos sin red, esperar un cambio de DOM, buscar en el texto capturado o pedir intervención. Los formularios ya forman parte de la observación: no hay herramientas adicionales para releerlos o etiquetarlos sin efecto. Una página directa con rango compatible, formulario público verificado y sin enlaces ni controles pendientes no requiere una llamada al modelo (NOT_NEEDED). Se validan índices y esquemas. El contenido de la página se trata como datos, con redacción preventiva de identificadores. Sin modelo se conserva la observación inicial y se informa `MODEL_NOT_CONFIGURED`.

Cada página y sus iframes HTTPS del mismo host pueden ejecutar JavaScript público que carga recursos permitidos. La captura espera un intervalo acotado para renderizado dinámico. Se registran limitaciones de inspección y señales de CAPTCHA u OTP. Los desafíos detienen el ciclo. Encontrar un formulario representa evidencia pública; los campos autorizados para recopilación se mantienen vacíos.

## Red y recursos

- Un Chromium reutilizable por proceso y un contexto nuevo por inspección. El semáforo global limita las navegaciones de la investigación. El plan de aplicación se proyecta únicamente desde los datos persistidos. Chromium usa sandbox, un resolver sin destinos y un proxy sin salida directa. En staging se debe comprobar el sandbox de Chromium y el egress real del usuario/contenedor que lo ejecuta.
- Las rutas de Playwright se abastecen mediante un transporte Python de lectura. El transporte verifica destino, método GET/HEAD, DNS público y TLS con el nombre original sobre la IP fijada. Hasta tres redirecciones del documento principal reciben validación independiente y solo pueden ir al mismo host, a su variante explícita con/sin `www` o a otro host del mismo dominio registrable público; los recursos no siguen redirecciones. Los documentos no admiten parámetros de consulta ni rutas sensibles. No se reenvían cookies, cabeceras de autorización o cuerpos del navegador.
- Para renderizar, se admiten JS/CSS del mismo host. Los archivos estáticos `.js`, `.mjs` y `.css` también pueden venir de variantes con/sin `www`, subdominios del mismo sitio público o cinco CDN de uso general explícitos (jsDelivr, Cloudflare cdnjs, jQuery, unpkg y Google Hosted Libraries). Se admiten solo parámetros acotados de versión/cache (`ver`, `v`, etc.), sin parámetros de identidad, duplicados ni codificaciones ambiguas. Se comprueba MIME y cada host autorizado se resuelve y fija por separado. El dominio registrable se calcula con la Public Suffix List empaquetada, sin descargarla en ejecución; no acredita identidad jurídica; no se abren APIs XHR/fetch, imágenes, fuentes, iframes externos ni conexiones directas. Se mantiene la identidad explícita de Sarela y se envía un encabezado Accept apropiado. La política de documentos, clasificación y envío de datos no cambia.
- El navegador no escribe campos ni envía formularios. Puede abrir controles públicos observados en modo sin red; cualquier nuevo documento se selecciona y revalida por separado. El fixture aislado para llenar un formulario solamente funciona sobre `about:blank` con red interceptada.
- `SARELA_BROWSER_CONCURRENCY` 2 (rango 1–4), `SARELA_BROWSER_SECONDS` 32 s (8–60), `SARELA_BROWSER_NAV_SECONDS` 8 s (3–12), `SARELA_BROWSER_STEPS` 3 (1–5), `SARELA_BROWSER_REQUESTS` 64 (8–128). Recursos individuales hasta 1 MB, tope de 12 MB para iniciar nuevos recursos y 8 frames observados por página.
- Logs por exploración con dominio, motivos tipados, código HTTP de fallos, solicitudes, bytes, espera, duración, páginas, contextos activos, recursos cargados (`loaded_types`), recursos bloqueados (`blocked_types`) y contadores del modelo. Los resultados guardan `loaded_resources` y `blocked_resources` por navegación y como agregados de investigación. En Linux se toma una muestra de `memory.current` del cgroup de systemd cuando está disponible. El límite global se aplica a un proceso Python.

El navegador inspecciona iframes del mismo origen y raíces Shadow DOM abiertas con límites. SPA tardías, widgets de otros dominios, shadow roots cerradas y contenido accesible solo por clics pueden quedar incompletos. Los botones y menús con posibles efectos externos se observan sin activarlos. El fixture cubre enlaces multinivel, renderizado dinámico, iframe, redirección HTTPS, errores HTTP, OTP, concurrencia y rechazo de escrituras.

Para una prueba de OpenAI real con contenido sintético, cargar una credencial autorizada en el entorno y ejecutar `python -B -m agent_service.smoke_browser` bajo el usuario y perfil AppArmor de Chromium de staging. El proceso imprime métricas y herramientas usadas, sin prompts ni claves.


## Validar carga sin gastar tokens

Desde el mismo host y usuario de la aplicación, con Chromium de Playwright instalado y su sandbox activo:

```bash
cd ~/finora
.venv-agent/bin/python -B -m agent_service.probe_browser \
  https://www.creacoop.com.pe/simulador-de-prestamo/ \
  https://www.bbva.pe/
```

Esta prueba usa el motor de producción con una decisión local determinista; inspecciona solo la primera página de cada URL y no realiza llamadas a OpenAI. Imprime conteos de recursos, formularios, campos, errores HTTP y duración, sin contenido de campos o credenciales. Usar URL exactas de las búsquedas anteriores para comparar resultados. No confirma una precalificación ni una solicitud. Si el documento principal sigue devolviendo HTTP 403, la causa no es el análisis de la IA: el servidor remoto no entregó el documento. No se intenta evadir ese bloqueo ni los desafíos. Si carga el documento pero no aparecen formularios, revisar los bloqueos por tipo de recurso y los límites; una SPA que requiere API, recursos mayores a 1 MB o un widget externo todavía puede quedar incompleta.


## Investigación única (fase 1)

- El trabajador durable observa productos y formularios en la misma navegación y con el mismo presupuesto. El GET `application-plan` y el endpoint interno equivalente solo construyen una vista del resultado persistido; no navegan, no buscan ni llaman al modelo. Un trabajo histórico sin evidencia conserva estados pendientes. No se rellena retroactivamente.
- La vista devuelve `evidence_source=STORED_RESEARCH`, `provider_calls=0`, `attempted_count` (sitios con observación de navegación, éxitos y fallos) e `inspected_count` (sitios con páginas accesibles). No cuentan leads sin intento ni memoria sin navegación actual.
- Se deduplican URLs canónicas (fragmentos y parámetros de marketing permitidos) y los documentos principales ya intentados, incluyendo fallos y redirecciones, dentro de una investigación. No se asume que rutas distintas sean el mismo producto. Los intentos se conservan en `navigation.attempted_urls`; los reintentos de recuperación por pérdida del proceso se mantienen bajo el contrato durable.
- `browser_metrics.unique_urls_attempted` cuenta las semillas/URLs de navegación únicas y `duplicate_seed_urls_skipped` las semillas descartadas por intento anterior. El contador de llamadas de la investigación sigue siendo `research_usage.calls` y los tokens reportados son `research_usage.reported_tokens`.

### QA sin créditos OpenAI

En un checkout actualizado, con las dependencias de requirements y Chromium instaladas:
```bash
python -m unittest agent_service.test_credit_browser agent_service.test_browser_engine agent_service.test_research_phase12 agent_service.api.test_api agent_service.test_web_consultation agent_service.test_durable_worker -v
```

Las pruebas usan transporte/IA simulados. Validan que una investigación con un 403 no se reabra desde el plan, que una URL fallida no se repita, la conservación de formularios y el caso directo sin modelo. Para el frontend, ejecutar desde frontend `npm ci`, `npm run build` y las pruebas de Credit con el comando de CI del proyecto.

### QA de producción

1. Confirmar revisión del backend y esperar health UP en ambos servicios.
2. Abrir una investigación anterior (sin crear una nueva), esperar canales observados, salir y reabrirla dos veces. Refrescar seguimiento. No deben producirse nuevos logs `public_browser`, `market_query` ni `credit_research` atribuibles a esas consultas. La respuesta del plan debe ser STORED_RESEARCH/provider_calls=0.
3. Ejecutar una única nueva búsqueda con un objetivo fijo, esperar término, verificar que el resumen incluye formularios y que sus métricas de tokens corresponden al trabajo durable. Reabrir la tarea. No se ejecutan más navegaciones.
4. Verificar que los estados bloqueado/no inspeccionado se distinguen, que el plan no envía datos automáticamente y que los canales solo se pueden autorizar según las políticas revisadas vigentes.
5. Comparar objetivos equivalentes, considerando variabilidad de resultados web, memoria, tiempos, tokens y cobertura. No asumir un porcentaje de ahorro predeterminado; el objetivo de esta fase es cero trabajo adicional en lecturas y menos acciones redundantes.

## Fases 2 y 3: conocimiento público y cierre por calidad de evidencia

El worker durable recupera el conocimiento **antes** de invocar el buscador de IA.
La tabla existente `agent_public_knowledge` de PostgreSQL es la única persistencia
de conocimiento de mercado. No requiere una nueva base de datos ni una migración.
El flujo no durable de desarrollo ya no crea ni lee el catálogo SQLite.

- `PRODUCT_TERMS`: condiciones explícitas atribuidas a una sola URL pública,
  con vigencia de 48 h. Los productos publicados antes del esquema de evidencia 2
  se vuelven a verificar antes de reutilizar su compatibilidad. Un cambio o
  pérdida de las condiciones observadas marca la evidencia anterior para revisión.
- `FORM`: tipo y categorías de campos públicos observados, sin texto libre,
  valores, documentos, tokens, credenciales ni autorización. Vigencia 24 h.
  Son pistas de navegación, no formularios recién inspeccionados ni conector.
- `ROUTE`: rutas públicas observadas del mismo sitio y códigos de navegación.
  Las rutas exitosas tienen vigencia 24 h; los fallos de acceso sin páginas,
  2 h. Un fallo reciente se difiere por URL exacta, no por entidad completa.
  No se intenta franquear 403, CAPTCHA, autenticación ni límites.
- Se limita el contexto por categoría, dominio y tamaño; se conservan
  referencias vencidas como pistas de revalidación por hasta 30 días.
  No se incorpora el historial personal del usuario al prompt.
- El worker intenta primero una tanda acotada de rutas conocidas; conserva
  condiciones explícitas vigentes y hace una búsqueda nueva solo si persisten
  carencias. No presume cobertura completa: exige tres sitios con producto,
  monto y plazo compatibles y al menos un formulario de evaluación cuya
  finalidad fue verificada en una observación **en vivo** del producto.
  Una memoria suficientemente completa puede evitar la búsqueda paga, pero
  nunca autoriza el envío de datos.
- El buscador utiliza consultas cortas, por tipo de producto y brecha de
  evidencia; verifica el monto y plazo exactos en la fuente. Prioriza diversidad
  de sitios. No interpreta un selector vacío o un comparador como solicitud.
- La navegación termina tan pronto haya evidencia suficiente de condiciones y
  formulario. Si una acción expone un nuevo enlace público, puede usar un paso
  adicional dentro del límite existente. Las sugerencias de clasificación de
  IA para formularios ambiguos se obtienen en las respuestas de navegación,
  se vinculan a índices de campo y botón realmente observados y **no** elevan
  el formulario a verificado, no crean campos ni autorizan ejecución.
- El registro de canales autorizados mantiene su propia frontera de confianza.
  Ni la memoria ni una clasificación del modelo pueden habilitarlo.

### Validación y operación

Antes de reiniciar servicios confirmar la revisión, instalar las dependencias
de los manifiestos solo si han cambiado y comprobar los imports.
Para esta entrega no se añade ninguna dependencia ni migración.
`python -m unittest agent_service.test_credit_memory_adaptive` prueba las nuevas
rutas con proveedor simulado: una búsqueda con conocimiento suficiente reutiliza
dos productos, verifica un tercero en vivo y realiza cero llamadas de búsqueda;
otra con evidencia incompleta sí invoca el descubrimiento; se comprueba que una
URL con fallo reciente no se vuelve a visitar y que un selector vacío no
representa una solicitud. Las pruebas PostgreSQL de CI cubren los tres tipos
de conocimiento con las restricciones existentes. No ejecutar las pruebas de
PostgreSQL contra la base de producción.

En producción, hacer dos investigaciones comparables y consultar:

- `memory_metrics.memory_first`, `public_reused`, `known_form_sources`,
  `known_routes`, `requires_reverification`, `recent_failed_urls_deferred`.
- `market_metrics.search_requests`, `browser_metrics.unique_urls_attempted`,
  `verified_evaluation_forms` y `research_plan.gaps`.
- `research_usage.calls` y `reported_tokens`, sin confundir llamadas al
  proveedor con navegación o ahorro monetario ya medido.

Las pruebas sintéticas no garantizan acceso a todos los portales, ahorro
porcentual en producción ni una preaprobación. La recuperación de errores
de acceso y la mejora de detección dinámica de la Fase 4 quedan separadas.

### MVP de consulta de crédito

El criterio prioritario es una consulta pública de elegibilidad o precalificación
observada en vivo, con campos obligatorios identificados, y sin evidencia de
incompatibilidad con el objetivo. No es necesario alcanzar tres productos con
rangos completos. Se mantiene la distinción entre condiciones pendientes y
condiciones compatibles. Solo se asocia un formulario a otra página si se observó
la navegación directa desde el producto y pertenece al mismo sitio público.
Un formulario observado no equivale a un canal autorizado.

La inspección utiliza presupuestos acotados por página (48 solicitudes de
recursos) y globalmente (128 solicitudes por defecto), reservando capacidad
para navegar. Puede cargar JSON estático de configuración de formularios
del mismo host, sin autenticación ni parámetros. No puede enviar formularios
durante la investigación. Un 403, CAPTCHA o intervención requerida no se elude.

Para ejecutar una consulta se necesita una política revisada con destino exacto,
campos permitidos, aviso de privacidad y respuesta verificable
(`SARELA_REVIEWED_WEB_CONSULTATIONS`). El consentimiento se liga a ese destino
y al objetivo; monto y plazo en meses se completan desde el objetivo, no desde
datos repetidos en el formulario de Sarela. La fecha de nacimiento solo se
pide si es requerida por el canal revisado. Los formularios que requieren
JavaScript para enviar, sesión privada o pasos adicionales se mantienen como
consulta manual hasta contar con un mecanismo autorizado. No se añade base de
datos, dependencia ni migración.
