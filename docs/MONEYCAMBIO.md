# Sarela MoneyCambio — operación del piloto

Dos tareas, sin cambiar dinero: comparación de cotizaciones publicadas y alerta de umbral. No pronóstico ni asesoramiento. No pide datos bancarios. Mantiene Google OAuth y el servicio FastAPI. La landing y navegación presentan un segundo agente; la disponibilidad se controla en servidor.

## Fuentes y límites
El catálogo inicial tiene Kambista, Rextie, Anita, Cambio Seguro y DXP Euro. Los adaptadores leen HTML público etiquetado, con GET fijo, límites de descarga y sin seguir redirecciones ni credenciales. Si no reconocen precios con evidencia clara, no inventan datos. El rango piloto cubre USD/PEN, EUR/PEN, BRL/PEN, GBP/PEN y compra de EUR/USD si hay precios legibles. No garantiza que todos estén disponibles: el HTML puede depender de JS, bloqueo o cambios del proveedor. Precio consultado no equivale a actualización del proveedor ni cotización ejecutable. Si usuario compra moneda extranjera se usa venta de la casa (menor); si vende se usa compra (mayor). El importe es monto extranjero × precio, excluye comisiones. No se garantiza disponibilidad, monto mínimo ni descuentos.

Para otros pares o cobertura adicional, la investigación explícita con OpenAI web_search permite descubrir enlaces citados; no incorpora números no verificables al ranking ni a alertas. No se visita automáticamente un URL propuesto por IA. 1 petición, máximo 2 herramientas y 600 tokens de salida, cooldown global de 30 s por proceso. SARELA_MONEY_DISCOVERY=1 habilita esa opción; costos normales de proveedor. Comparador y monitor periódico: **cero IA**. Caché por par y proceso 60 s, máximo cinco fuentes en paralelo. Los precios pueden estar en caché de la casa, incluso si el HTTP fue reciente. Antes de habilitar, comprobar en AWS los adaptadores contra el HTML actual, permisos/condiciones de cada fuente y límites de acceso. No sortear protecciones.

## Activación en staging (no se ha desplegado)
1. Probar CI Python, PostgreSQL temporal, frontend/SEO y QA de navegador. Los avisos legales siguen pending-review: deben ser revisados por el propietario antes de publicación. No cambiar indicadores de revisión para pasar CI.
2. Respaldar BD y ejecutar **solo** la migración aditiva backend/sql/V2_8__money_alerts.sql mediante el operador autorizado. No ejecutar reset_credit.sql ni tocar tablas antiguas. Alertas con FK ON DELETE CASCADE; ninguna contraseña o teléfono en la tabla.
3. En /etc/sarela/agent.env, tras validar, SARELA_MONEY_ENABLED=1; SARELA_MONEY_ALERTS=1 solo tras migración y temporizador. Habilita opcionalmente SARELA_MONEY_DISCOVERY=1. Desactivado por defecto. Reiniciar API y comprobar /health; desplegar frontend compilado después. No requiere nueva infraestructura para comparación.
4. Para alertas, servicio oneshot separado y timer cada quince minutos como punto de partida del piloto. Reutilizar mismo entorno privado, no imprimir secretos. Sustituir RELEASE por directorio real del commit en AWS, verificar rutas antes de iniciar.

    # /etc/systemd/system/sarela-money-alerts.service
    [Unit]
    Description=Sarela MoneyCambio threshold alerts
    After=network-online.target
    [Service]
    Type=oneshot
    User=ubuntu
    WorkingDirectory=/home/ubuntu/RELEASE
    EnvironmentFile=/etc/sarela/backend.env
    EnvironmentFile=/etc/sarela/agent.env
    ExecStart=/home/ubuntu/RELEASE/.venv/bin/python -m agent_service.money.worker
    TimeoutStartSec=240
    NoNewPrivileges=true
    PrivateTmp=true

    # /etc/systemd/system/sarela-money-alerts.timer
    [Unit]
    Description=Check MoneyCambio every fifteen minutes
    [Timer]
    OnBootSec=2min
    OnUnitInactiveSec=15min
    Unit=sarela-money-alerts.service
    [Install]
    WantedBy=timers.target

Tras aprobar: sudo systemctl daemon-reload; sudo systemctl enable --now sarela-money-alerts.timer; verificar systemctl list-timers sarela-money-alerts.timer y journalctl -u sarela-money-alerts.service --since "30 minutes ago". Ejecutar un único smoke test con cuenta de prueba. Cada release nueva debe actualizar las rutas del servicio del timer. Para rollback, deshabilitar timer y flags, retornar al artefacto anterior; tabla aditiva puede quedar sin uso. No borrar datos para rollback.

## Alertas, entrega y privacidad
Usuario autenticado fija par, dirección, <= o >=, objetivo y canal. Vigencia 30 días, disparo único, límite 10 activas y 20 altas por 24 h. Cada precio elegible se compara con el objetivo; se selecciona la mejor coincidencia según la operación. No se dispara con un aviso explícito de cierre detectado en la fuente revisada, ni con lectura de Sarela de más de 120 segundos. Disponibilidad desconocida se mantiene como referencia, no como precio ejecutable. No predice el futuro. El usuario puede cancelar. El temporizador lee hasta 1000 activas en orden de última revisión, comparte una lectura por par entre las alertas y no visita fuentes si no existen alertas activas. No llama a OpenAI ni a discovery, así que la búsqueda del umbral usa 0 tokens de IA. El intervalo inicial de 15 minutos puede ajustarse después de medir tráfico, condiciones de fuentes y latencia. Un intervalo de 24 o 48 horas pierde cambios intradía; ni 15 minutos garantizan captar todos los cambios. UPDATE condicional impide doble disparo incluso con dos workers. El estado TRIGGERED se conserva en app. No se reenvía automáticamente correo ambiguo: PENDING tras caída exige diagnóstico; FAILED informa fallo; SENT significa aceptado por SMTP, no lectura. Configurar retención y revisar avisos antes de habilitar. Las alertas son referenciales, no garantía de recepción inmediata.

Correo opcional del usuario autenticado (cuenta Google verificada). Configurar proveedor SMTP con TLS, remitente verificado y variables **solo en entorno privado**: SARELA_SMTP_HOST, SARELA_SMTP_PORT (465), SARELA_SMTP_USER, SARELA_SMTP_PASSWORD, SARELA_SMTP_FROM. No pedir correo alternativo. Sin credenciales, el frontend lo deshabilita. Selección expresa del canal. Ejemplo de servicio posible: Amazon SES SMTP tras verificación de remitente y autorización de envío. No se realizaron envíos reales.

**WhatsApp no habilitado**. Meta ofrece Cloud API oficial, pero su política restringe facilitar el intercambio de moneda real (https://business.whatsapp.com/policy/preview?lang=es_LA). Una alerta informativa de precio podría requerir confirmación explícita de elegibilidad de Meta; no asumir que está permitida. Si Meta confirma uso admisible: cuenta empresarial/número, verificación de titular del número de usuario, consentimiento específico, revocación, plantilla aprobada para mensajes proactivos, credenciales API, precios y webhooks de entrega. No automatizar WhatsApp Web ni usar números no verificados. No se implementa canal hasta resolver ese bloqueo. Documentación: https://developers.facebook.com/documentation/business-messaging/whatsapp/overview .

## API
GET /api/v1/money/capabilities; POST /compare; POST /discover (explícito); GET y POST /alerts; DELETE /alerts/{id}. Todos autenticados; mutaciones verifican Origin. IDs vinculados a propietario. Trazas SARELA_TRACE agent=money para comparación/discovery sin datos personales. La alerta no guarda monto objetivo de operación, solo tasa, moneda y datos de estado.

## WhatsApp: siguiente paso, todavía no habilitado

La vigilancia es independiente del canal. Ejemplo sintético de objetivo: comprar EUR cuando la venta observada sea ≤ S/4.00; mientras ninguna fuente cumpla no se envía ningún aviso. El disparo único incluye empresa, tasa, fuente y hora de consulta. No se predice cuándo ocurrirá.

Borrador de plantilla para evaluar con Meta (no enviada, no aprobada):

> Sarela FX: alcanzaste el objetivo de cambio que registraste. {{1}} publicó una tasa referencial de {{2}} por {{3}}, consultada el {{4}}. Revisa el detalle de tu alerta en Sarela: {{5}}. Confirma condiciones antes de realizar cualquier operación.

La documentación oficial de [mensajes de WhatsApp Business](https://business.whatsapp.com/policy/preview?lang=es_LA) limita la promoción o facilitación de intercambios de moneda. Solicitar confirmación de que estas alertas informativas son admisibles para Sarela y de la categoría aplicable antes de construir/enviar el transporte de producción; no intentar eludir esa decisión con automatización de WhatsApp Web. La [Cloud API](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview) admite notificaciones proactivas mediante plantillas aprobadas. Requiere número empresarial, número del cliente asociado y verificado, consentimiento explícito y revocable, tratamiento y retención revisados, autenticación de API y estados de entrega. Los mensajes pueden tener costo propio aunque la vigilancia utilice cero tokens. No almacenar credenciales en Git. Mantener WhatsApp desactivado hasta contar con autorización de canal y pruebas aisladas. No se agrega número de teléfono ni se envía un mensaje por WhatsApp en esta fase.
