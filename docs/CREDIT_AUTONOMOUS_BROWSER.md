# Browser Engine de Sarela

`agent_service/tools/browser.py` recibe una URL semilla, un objetivo público y las instrucciones del especialista. Abre un contexto de Chromium, obtiene texto visible, enlaces, formularios, campos, botones y señales de intervención. Devuelve evidencia estructurada. Credit proyecta esas observaciones a su contrato en `discovery.py` y `autonomous_browser.py`.

Con modelo configurado, `core/engine.py` entrega la observación al modelo. `ToolRegistry` autoriza seguir un enlace visible por índice, releer la observación, examinar formularios, buscar en el texto capturado, sugerir una etiqueta para un formulario observado o pedir intervención. La acción devuelve datos que el modelo usa para continuar o finalizar. La sugerencia se conserva aparte de la clasificación validada con evidencia. Se validan índices y esquemas. El contenido de la página se trata como datos, con redacción preventiva de identificadores. Sin modelo se conserva la observación inicial y se informa `MODEL_NOT_CONFIGURED`.

Cada página y sus iframes HTTPS del mismo host pueden ejecutar JavaScript público que carga recursos permitidos. La captura espera un intervalo acotado para renderizado dinámico. Se registran limitaciones de inspección y señales de CAPTCHA u OTP. Los desafíos detienen el ciclo. Encontrar un formulario representa evidencia pública; los campos autorizados para recopilación se mantienen vacíos.

## Red y recursos

- Un Chromium reutilizable por proceso y un contexto nuevo por inspección. El semáforo global cubre tanto investigación como escaneo del plan. Chromium usa sandbox, un resolver sin destinos y un proxy sin salida directa. En staging se debe comprobar el sandbox de Chromium y el egress real del usuario/contenedor que lo ejecuta.
- Las rutas de Playwright se abastecen mediante un transporte Python de lectura. El transporte verifica destino, método GET/HEAD, DNS público y TLS con el nombre original sobre la IP fijada. Hasta tres redirecciones del documento principal reciben validación independiente y solo pueden ir al mismo host, a su variante explícita con/sin `www` o a otro host del mismo dominio registrable público; los recursos no siguen redirecciones. Los documentos no admiten parámetros de consulta ni rutas sensibles. No se reenvían cookies, cabeceras de autorización o cuerpos del navegador.
- Para renderizar, se admiten JS/CSS del mismo host. Los archivos estáticos `.js`, `.mjs` y `.css` también pueden venir de variantes con/sin `www`, subdominios del mismo sitio público o cinco CDN de uso general explícitos (jsDelivr, Cloudflare cdnjs, jQuery, unpkg y Google Hosted Libraries). Se admiten solo parámetros acotados de versión/cache (`ver`, `v`, etc.), sin parámetros de identidad, duplicados ni codificaciones ambiguas. Se comprueba MIME y cada host autorizado se resuelve y fija por separado. El dominio registrable se calcula con la Public Suffix List empaquetada, sin descargarla en ejecución; no acredita identidad jurídica; no se abren APIs XHR/fetch, imágenes, fuentes, iframes externos ni conexiones directas. Se mantiene la identidad explícita de Sarela y se envía un encabezado Accept apropiado. La política de documentos, clasificación y envío de datos no cambia.
- El navegador no escribe campos ni envía formularios. Puede abrir controles públicos observados en modo sin red; cualquier nuevo documento se selecciona y revalida por separado. El fixture aislado para llenar un formulario solamente funciona sobre `about:blank` con red interceptada.
- `SARELA_BROWSER_CONCURRENCY` 2 (rango 1–4), `SARELA_BROWSER_SECONDS` 32 s (8–60), `SARELA_BROWSER_NAV_SECONDS` 8 s (3–12), `SARELA_BROWSER_STEPS` 3 (1–5), `SARELA_BROWSER_REQUESTS` 64 (8–128) y `SARELA_FORM_SCAN_SECONDS` 55 s (10–120). Recursos individuales hasta 1 MB, tope de 12 MB para iniciar nuevos recursos y 8 frames observados por página.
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
