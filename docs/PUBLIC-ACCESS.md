# Sarela: acceso progresivo (Credit y FX)

Piloto de Instagram para FX. Aplicar V2_9 después de V2_7 antes de activar las métricas. Sin servidores adicionales.

## Comportamiento
- Landing → sublanding estática e indexable → consulta anónima → resultado real → CTA Google → mismo producto, objetivo y resultado recuperado (10 minutos, por pestaña). El usuario puede volver sin perder la vista previa. No se reejecuta la consulta al autenticarse.
- Credit: `POST /api/v1/public/credit/preview` usa exclusivamente `RouteMemory.records()` (TTL existente, canales de solicitud/consulta verificados, hasta tres dominios). No confirma la disponibilidad de crédito para monto/plazo. Si no hay memoria vigente devuelve lista vacía, sin fallback de IA. Antes de lanzar la pauta, verificar cobertura y actualizar rutas públicas mediante el flujo autenticado ya existente.
- FX: `POST /api/v1/public/fx/compare` consulta USD/PEN compra o venta, con los adaptadores y caché compartida de 60 segundos. No llama a discovery. Cotizaciones observadas, no garantizadas; el resultado recuperado conserva la hora original.
- Los endpoints avanzados conservan su autenticación. Alertas y discovery mantienen sus flags independientes.
- Las consultas gratuitas devuelven `api_requests: 0` y `total_tokens: 0` respecto a OpenAI. HTTP a fuentes de FX e infraestructura sí pueden generar costos.
- Límites piloto por proceso: Credit 1 intento por cookie / 8 por IP por ventana de 24h; FX 12 / 60; máximo 30 por producto/minuto y 2 comparaciones FX concurrentes. El proceso conserva solo IP con hash salado efímero y UUID temporal de cookie; no registra estos datos en DB. Ventanas se reinician al reiniciar el proceso, por lo que deben revisarse antes de escalar a múltiples workers. No confiar en cabeceras X-Forwarded-For del cliente; revisar que Nginx/Uvicorn confíen solo en el proxy local y que no se exponga el puerto de Uvicorn directamente.
- Con `SARELA_CREDIT_METRICS=1`, V2_7 conserva el panel histórico y V2_9 agrega el informe por campaña y los votos de consultas públicas. La atribución usa cuatro etiquetas UTM en minúsculas y respeta Do Not Track. Los identificadores de visita e intento solo se utilizan para deduplicar en memoria. El voto guarda una referencia aleatoria de la consulta, sin objetivo, importe, cuenta ni URL. Los comentarios son opcionales y solo se consultan con ADMIN. Ver el procedimiento de lanzamiento al final.
- Si se cancela OAuth, pulsar Volver para recuperar la sublanding y el resultado. No se guardan datos personales en el contexto.

## Despliegue
1. Obtener la rama/commit, usar un release completo, instalar las dependencias actuales y desplegar primero backend. Verificar V2_7 y aplicar una vez V2_9 antes de actualizar la API.
2. Mantener las banderas de preview desactivadas hasta verificar que las fuentes están operativas. Añadir al EnvironmentFile efectivo del servicio (en la instalación actual, comprobar `systemctl cat sarela-backend`):
   ```env
   SARELA_PUBLIC_CREDIT=1
   SARELA_PUBLIC_FX=1
   SARELA_CREDIT_SEARCH=1
   SARELA_MONEY_ENABLED=1
   SARELA_CREDIT_METRICS=1
   ```
   No cambiar SARELA_MONEY_ALERTS ni SARELA_MONEY_DISCOVERY por este despliegue.
3. Reiniciar servicio, verificar salud, comprobar acceso anónimo desde el navegador con ambos endpoints, comprobar límite y que /credit/search y /money/discover sin sesión siguen devolviendo 401. Validar que `/api/v1/public/*` está incluido en el proxy.
4. Compilar y publicar frontend (incluye HTML, CSS y JS públicos); invalidar las rutas afectadas de CloudFront. Preservar las URLs SEO actuales; FX conserva /sarela-moneycambio.html.
5. Revisar el panel Métricas y los registros de consumo, probar OAuth real (cuenta nueva/existente y cancelación), fuentes y cobertura. Desactivar flags de previews si se detecta abuso o falta de datos.

## QA offline
```bash
python -m unittest agent_service.api.test_public agent_service.api.test_api agent_service.api.test_credit
cd frontend
npm ci
npm test -- --watch=false --browsers=ChromeHeadless
npm run build
npm run qa:prerender
npm run qa:seo
# con entorno Python que tenga Playwright y Chromium:
python scripts/verify-credit.py
```

## Piloto FX · procedimiento de publicación manual

1. Revisar primero en staging. Verificar la base de destino, respaldo, permisos, versión anterior y existencia de `product_event_counts`. Aplicar **una vez** desde la raíz con la conexión PostgreSQL ya configurada al destino correcto.
   ```sh
   psql -v ON_ERROR_STOP=1 -f backend/sql/V2_9__pilot_metrics.sql
   ```
   El rol de la API necesita SELECT/INSERT/UPDATE sobre `pilot_counts` y SELECT/INSERT sobre `pilot_feedback`. No ejecutar scripts de reset. La migración es aditiva.
2. Instalar el release del backend en el servicio actual. Reutilizar las variables anteriores y la clave existente `TOKEN_ENCRYPTION_KEY` idéntica entre procesos. No se requieren nuevas variables. Mantener el estado de Credit y no activar discovery o alertas como parte de esta campaña.
3. Confirmar con el operador la privacidad, términos, eliminación, acceso y conservación de comentarios. Los tres documentos tienen revisión pendiente. El responsable debe completar la revisión antes de cambiar su estado. No saltarse `npm run qa:legal`.
4. En `frontend` ejecutar `npm ci`, `npm run build`, `npm run qa:legal`, `npm run qa:prerender`, `npm run qa:seo` y `npm run qa:public`. Ejecutar desde la raíz `python -B frontend/scripts/verify-credit.py` en el entorno con Playwright. El ensayo usa respuestas simuladas sin Google real.
5. Usar `frontend/scripts/publish-google-frontend.ps1` primero en vista previa con el perfil y destino autorizados. Tras revisar el respaldo, publicar el paquete completo de forma manual. Comprobar la invalidación de HTML, `sarela-preview.js*`, `sarela-preview.css*` y `sarela-attribution.js*`. Confirmar que los activos sin hash exigen revalidación. No mezclar versiones de API y cliente.
6. Si hay errores, pausar la pauta y restaurar el frontend respaldado y el release anterior de la API. Dejar las tablas aditivas intactas. Ante abuso de FX, apagar `SARELA_PUBLIC_FX` y reiniciar. Si falla la medición, apagar `SARELA_CREDIT_METRICS` y reiniciar afecta también a Credit y al feedback. La consulta pública sigue disponible sin recibo de voto.

### Atribución y lectura del piloto

Usar enlaces directos a la sublanding. Ejemplo de ensayo independiente de las campañas pagadas:

```text
https://sarelaapp.com/sarela-moneycambio.html?utm_source=instagram&utm_medium=paid_social&utm_campaign=qa_fx&utm_content=video_01#consulta
```

Utilizar códigos de 1 a 48 caracteres que empiecen con letra latina y continúen con letras ASCII, dígitos, guiones o guiones bajos. Nunca poner datos personales o financieros en estas etiquetas. La última entrada etiquetada sustituye a la anterior. La navegación en la pestaña reutiliza la campaña por 10 minutos y el acceso usa una cookie HttpOnly temporal de 10 minutos vinculada al flujo Google. El enlace para copiar solo incluye la ruta del producto y las etiquetas válidas. En otro navegador se inicia una visita nueva y se puede necesitar repetir la consulta. No hay identificación entre dispositivos.

Con una sesión ADMIN consultar el endpoint existente ampliado, por ejemplo desde una petición autenticada del sitio a la API:

```text
GET /api/v1/credit/metrics/pilot?product=fx&campaign=qa_fx&start=2026-12-26&end=2026-12-26&offset=0
```

Cambiar las fechas al período de interés. `product` acepta `fx`, `credit` o `home` (landing con campaña). Sin campaña se incluyen todas. Sin fechas se consultan los últimos 30 días, incluyendo hoy en Lima. `events` agrupa totales por las cuatro etiquetas y etapa. `feedback` devuelve las últimas 100 opiniones con referencia, valoración, motivo y comentario. Avanzar offset de 100 en 100 para leer más. Tratar texto libre como privado. No exportarlo a Meta ni introducirlo en modelos.

- Visitas que consultan = `visit_started_query / product_view`. Visitas con resultados = `visit_got_result`.
- Por intento, comparar `preview_started` con `preview_completed`, `preview_empty` y `preview_failed`. `result_viewed` indica renderizado, sin garantía de lectura. `comparable_result` exige al menos dos precios FX. `result_source_clicked` cuenta una apertura por intento.
- Interés e inicio de Google = `signup_cta_clicked` y `signup_started`. El callback cuenta `signup_completed` o `login_completed`. `signup_after_result` es el subconjunto de altas con comprobante de resultado no vacío. Dividirlo entre `visit_got_result` para aproximar conversión. No sumar subconjuntos, eventos históricos ni el tráfico de home a visitas del producto.
- Satisfacción = `feedback_yes / (feedback_yes + feedback_no)`. Costo publicitario por comparación útil = gasto de esa campaña y período en Ads Manager / `comparable_result`. Si el denominador es cero no hay tasa.
- No son usuarios únicos. Los eventos públicos dependen del navegador y pueden ser bloqueados o simulados. La deduplicación se reinicia por proceso y ventana de 24 h. Los votos son únicos por consulta en PostgreSQL, con comprobante firmado válido 20 minutos. Las altas se cuentan en servidor tras consumir el flujo OAuth. Si falla su escritura, el acceso continúa y se registra `Pilot conversion unavailable`.

### Checklist antes de invertir

- [ ] Probar desde Instagram real en iPhone y Android. Revisar contraste, teclado, empates, importes, avisos referenciales, antigüedad, copia en Safari/Chrome y conservación de UTM sin objetivos financieros.
- [ ] Probar cuenta nueva, existente, cancelación, retorno y rechazo del navegador integrado. En la misma pestaña comprobar que no se repite la consulta. Revisar que ADMIN vea el incremento esperado y que un usuario normal reciba 403.
- [ ] Con campaña QA separada verificar dos consultas, voto positivo y negativo con motivo, comentario de prueba, reintento y ausencia de duplicados. Un 204 de eventos no prueba persistencia. Verificar los totales y los votos en el informe. Confirmar que Do Not Track suprima la medición.
- [ ] Verificar proxy confiable, IP efectiva, workers y cookies. Confirmar 1/8 para Credit y 12/60 para FX por cookie/IP en la ventana, 30 consultas por producto/minuto, dos FX simultáneas y 300 escrituras públicas/minuto por proceso. Revisar 429 y 503 en logs. Ensayar saturación solo en staging.
- [ ] Confirmar `api_requests=0` y `total_tokens=0` en ambos previews. Contrastar con registros de uso del proveedor. Comprobar la caché FX de 60 s y el tráfico HTTP saliente, latencia, CPU, transferencia, escrituras PostgreSQL y gastos AWS/OpenAI. Revisar presupuesto, avisos y responsable de corte. El uso avanzado autenticado puede consumir IA.
- [ ] Revisar disponibilidad y condiciones de las fuentes, categoría financiera y restricciones aplicables en la cuenta de Meta. Probar los enlaces finales. Pausar si falla el embudo o si el gasto supera el presupuesto aprobado.

### Trabajo independiente de Credit

Renovar y ampliar los canales vigentes y validar la selección según monto y plazo antes de pautar Credit. La vista previa sigue usando la memoria existente, sin selección personalizada ni investigación adicional.
