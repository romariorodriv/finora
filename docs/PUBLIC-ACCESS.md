# Sarela: acceso progresivo (Credit y FX)

Base: release aff5bf4. Sin migraciones nuevas ni servidores adicionales.

## Comportamiento
- Landing → sublanding estática e indexable → consulta anónima → resultado real → CTA Google → mismo producto, objetivo y resultado recuperado (10 minutos, por pestaña). El usuario puede volver sin perder la vista previa. No se reejecuta la consulta al autenticarse.
- Credit: `POST /api/v1/public/credit/preview` usa exclusivamente `RouteMemory.records()` (TTL existente, canales de solicitud/consulta verificados, hasta tres dominios). No confirma la disponibilidad de crédito para monto/plazo. Si no hay memoria vigente devuelve lista vacía, sin fallback de IA. Antes de lanzar la pauta, verificar cobertura y actualizar rutas públicas mediante el flujo autenticado ya existente.
- FX: `POST /api/v1/public/fx/compare` consulta USD/PEN compra o venta, con los adaptadores y caché compartida de 60 segundos. No llama a discovery. Cotizaciones observadas, no garantizadas; el resultado recuperado conserva la hora original.
- Los endpoints avanzados conservan su autenticación. Alertas y discovery mantienen sus flags independientes.
- Las consultas gratuitas devuelven `api_requests: 0` y `total_tokens: 0` respecto a OpenAI. HTTP a fuentes de FX e infraestructura sí pueden generar costos.
- Límites piloto por proceso: Credit 1 intento por cookie / 8 por IP por ventana de 24h; FX 12 / 60; máximo 30 por producto/minuto y 2 comparaciones FX concurrentes. El proceso conserva solo IP con hash salado efímero y UUID temporal de cookie; no registra estos datos en DB. Ventanas se reinician al reiniciar el proceso, por lo que deben revisarse antes de escalar a múltiples workers. No confiar en cabeceras X-Forwarded-For del cliente; revisar que Nginx/Uvicorn confíen solo en el proxy local y que no se exponga el puerto de Uvicorn directamente.
- Métricas (si SARELA_CREDIT_METRICS=1): eventos por producto y etapa, UTM reducido a direct/google/meta/other, deduplicados por visita y etapa durante una ventana de 24h del proceso. El identificador temporal queda en sesión del navegador y memoria del servidor, no en BD; se guarda solo el agregado existente `product_event_counts` (V2_7). Sin montos, plazos, emails, URL/referrer o texto libre. Se respeta Do Not Track. Los recuentos no son usuarios únicos exactos; no interpretar clics como altas. El callback distingue nuevas cuentas de logins existentes. Feedback anónimo sí/no; se conserva el feedback detallado autenticado.
- Si se cancela OAuth, pulsar Volver para recuperar la sublanding y el resultado. No se guardan datos personales en el contexto.

## Despliegue
1. Obtener la rama/commit, usar un release completo, instalar las dependencias actuales y desplegar primero backend. No se requiere migración adicional; comprobar que V2_7 existe para métricas.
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
