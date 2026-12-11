# Browser Engine de Sarela

`agent_service/tools/browser.py` recibe una URL semilla, un objetivo público y las instrucciones del especialista. Abre un contexto de Chromium, obtiene texto visible, enlaces, formularios, campos, botones y señales de intervención. Devuelve evidencia estructurada. Credit proyecta esas observaciones a su contrato en `discovery.py` y `autonomous_browser.py`.

Con modelo configurado, `core/engine.py` entrega la observación al modelo. `ToolRegistry` autoriza seguir un enlace visible por índice o pedir intervención. La acción devuelve una nueva observación, con la que el modelo puede elegir otro enlace de la lista o finalizar. Los índices se validan y los destinos ya intentados se excluyen. El contenido de la página se trata como datos, con redacción parcial de identificadores. Sin modelo se conserva la observación inicial.

Cada página y sus iframes HTTPS del mismo host pueden ejecutar JavaScript público que carga recursos permitidos. La captura espera un intervalo acotado para renderizado dinámico. Se registran limitaciones de inspección y señales de CAPTCHA u OTP. Los desafíos detienen el ciclo. Encontrar un formulario representa evidencia pública; los campos autorizados para recopilación se mantienen vacíos.

## Red y recursos

- Un Chromium reutilizable por proceso y un contexto nuevo por inspección. El semáforo global cubre tanto investigación como escaneo del plan. Chromium usa sandbox, un resolver sin destinos y un proxy sin salida directa. En staging se debe comprobar el sandbox de Chromium y el egress real del usuario/contenedor que lo ejecuta.
- Las rutas de Playwright se abastecen mediante un transporte Python de lectura. El transporte verifica destino, método GET/HEAD, DNS público y TLS con el nombre original sobre la IP fijada. Rechaza redirecciones, consultas en URL, hosts ajenos y rutas sensibles. El contexto bloquea WebSockets, service workers y descargas. No se reenvían cookies, cabeceras de autorización o cuerpos del navegador.
- El navegador no pulsa botones ni escribe campos. Las herramientas observan botones y formularios, lo que permite describirlos sin activar sus efectos. El fixture aislado para llenar un formulario solamente funciona sobre `about:blank` con red interceptada.
- `SARELA_BROWSER_CONCURRENCY` 2 (rango 1–4), `SARELA_BROWSER_SECONDS` 32 s (8–60), `SARELA_BROWSER_STEPS` 3 (1–5), `SARELA_BROWSER_REQUESTS` 64 (8–128) y `SARELA_FORM_SCAN_SECONDS` 55 s (10–120). Recursos individuales hasta 1 MB, tope de 12 MB para iniciar nuevos recursos y 8 frames observados por página.
- Logs agregados por exploración con motivos, solicitudes, bytes, espera, duración, páginas y errores. La implementación no mide CPU ni RAM del host; monitorizarlos en staging. El límite global se aplica a un proceso Python, por lo que aumentar workers requiere límites de infraestructura acordes.

SPA tardías, widgets de otros dominios, redirecciones y flujos que dependen de clics pueden quedar incompletos. La prueba con DOM sintético cubre enlaces multinivel, renderizado con JavaScript, iframe, error recuperable, OTP, concurrencia, y rechazo de escritura y destinos no autorizados por el registro.
