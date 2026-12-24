# Sarela Credit · Informe de entrega y operación

24 de diciembre de 2026 · Rama experiment/credit-minimal · Base ddc5c19

## Qué cambió

La portada pública consultada al inicio mostraba «Tu dinero, más claro» y el título anterior. Credit, privacidad, mis-finanzas, suscripciones, robots y sitemap respondieron 200 y coincidieron con los archivos iniciales al normalizar saltos de línea. No se inspeccionaron servidores privados ni sesiones reales. La base ya permitía inspección supervisada, rutas recordadas y autenticación por Google. La opinión general anterior medía comprensión del gasto y no identificaba búsquedas. No se encontró una integración GA4 activa en el código.

| Área | Implementación |
|---|---|
| Activación | frontend/src/app/landing, app.component, workspace.component, core/services/credit-context.ts y styles.css. Objetivo opcional durante el acceso, sin ejecución automática |
| Investigación | agents/credit-agent.component, core/models/api.models.ts y core/services/api.service.ts. Cada referencia incluye el objetivo y advierte que entidad, producto y condiciones están pendientes de comprobar |
| Opinión y panel | agent_service/api/metrics.py, credit.py, main.py y frontend/src/app/admin/credit-metrics.component.ts. Se conserva la opinión general y se evita reactivar la consola de gastos |
| Analítica | frontend/src/app/core/services/events.ts y contadores diarios de PostgreSQL. Sin SDK externo |
| Contenido | frontend/public, src/index.html, scripts de prerenderizado, validación y manifiesto de publicación. Se conservan las guías anteriores y calculadoras |
| Pruebas | agent_service/api/test_credit.py, backend/tests/credit_metrics.py, frontend/scripts/verify-credit.py y especificaciones Angular |

El inventario exacto se obtiene con `git diff --name-status ddc5c19 HEAD`. Ver [contratos](API.md), [arquitectura](ARQUITECTURA.md), [seguridad](SEGURIDAD.md) y [seguimiento de visibilidad](VISIBILIDAD.md).

## Producto y medición

Mantener la investigación autenticada. El ejemplo editorial sin registro evita llamadas de pago. El bloqueo global y la pausa actual entre búsquedas no bastan para habilitar investigación anónima. Antes de ensayarla hacen falta presupuesto máximo, cuota por sesión y origen, control de abuso en el borde y CAPTCHA adaptativo si procede. Una opción inicial sería una consulta limitada de fichas editoriales ya revisadas.

Contar una investigación por búsqueda admitida. Un resultado vacío válido se considera completado. Las denegaciones previas al inicio quedan fuera. El tiempo incluye descubrimiento y clasificación local de candidatas, excluye la inspección posterior. Los fallos del proveedor se distinguen del rechazo crediticio. La disponibilidad de coste requiere facturación verificable. No se infiere de tokens totales.

El panel presenta totales, motivos de opiniones negativas, últimos 30 días activos de Lima y eventos agregados. El navegador cuenta acciones en sarelaapp.com y respeta Do Not Track. El acceso desde registro puede incluir cuentas existentes. Repetición equivale a otra búsqueda en el mismo componente. Estos conteos pueden perderse, repetirse o manipularse. No representan usuarios únicos, cohortes ni retención entre dispositivos. El servidor limita las escrituras de eventos a 600 por minuto y proceso. No envía comentarios al modelo.

## SEO y evidencia

| Indicador sobre URLs canónicas | Inicial | Local |
|---|---:|---:|
| URLs en sitemap | 23 | 30 |
| Idioma es-PE | 20 | 30 |
| Canonical y descripción | 23 | 30 |
| Open Graph URL | 20 | 30 |
| Twitter Cards con título explícito | 0 | 30 |
| JSON-LD | 20 | 27 |

Las tres páginas legales siguen sin scripts. Se añadieron cinco guías, metodología y Observatorio. Se actualizó Cómo funciona. Mis finanzas y Suscripciones conservan su finalidad educativa. robots.txt explicita los cinco agentes de búsqueda solicitados y conserva la regla general para otros agentes, incluidos los de entrenamiento. No se ha aprobado una política nueva de entrenamiento ni comprobado el comportamiento de WAF, Nginx o CloudFront para cada bot.

La [ficha de BCP](https://www.viabcp.com/creditos/credito-efectivo/prestamo-personal-bcp) presentaba rangos distintos entre secciones el 22/12. El ejemplo de S/ 3 000 es ilustrativo y la ficha queda como verificación parcial. Revisar otra vez antes de publicar. Los artículos enlazan a [educación financiera de la SBS](https://www.sbs.gob.pe/usuarios/aprende-con-la-sbs/aprende-sobre-creditos) y [alertas sobre informalidad](https://www.sbs.gob.pe/boletin/detalleboletin/idbulletin/1241). No existe publicación automática. No se han medido posiciones, recomendaciones ni conversiones reales.

## QA local

- Pasaron 108 pruebas Python, 78 Angular, compilación de producción, prerenderizado sin JavaScript, SEO, auditoría pública, navegación y calculadoras.
- PostgreSQL 17 temporal validó migración, propietario, origen, voto único, métricas, fallos y borrado en cascada. No se usó la base existente.
- Chromium validó 30 URLs en 360, 390, 768, 1024 y 1440 px sin desbordamiento horizontal. También comprobó navegación por teclado, acceso simulado, recuperación del objetivo, búsqueda, inspección bloqueada, vacío, error, feedback, panel y 11 eventos. No se probó OAuth real ni se realizaron peticiones de IA o solicitudes crediticias.
- Lighthouse 12.8.2 temporal sobre portada local con gzip y API bloqueada. Móvil obtuvo 94 en rendimiento, LCP 2,84 s, CLS 0 y TBT 106 ms. Escritorio obtuvo 100, LCP 0,67 s, CLS 0 y TBT 0 ms. Ambos obtuvieron 100 en accesibilidad, buenas prácticas y SEO. Son mediciones puntuales de laboratorio. El móvil supera la meta de 2,5 s. TBT no mide INP. Falta comprobar percentil 75 en usuarios reales.
- Fallaron qa:legal, qa:brand y qa:domain por la ausencia deliberada de aprobación de los textos modificados. El script de publicación conserva ese bloqueo.

## Checklist y despliegue manual

### P0 · Antes de publicar

- [ ] Validar identidad legal del responsable, contacto, uso de OpenAI, acceso a comentarios, conservación, respaldos y borrado. Confirmar el tratamiento histórico de Gmail sin cambiar permisos. Solo tras la revisión efectiva del propietario registrar la aprobación de privacidad, términos y eliminación en cada documento.
- [ ] Revalidar y aprobar el ejemplo y la ficha del Observatorio o excluirlos de la entrega pública. No publicar cifras contradictorias como una oferta.
- [ ] Confirmar respaldo y versión previa real del servicio. En staging aplicar una vez `psql -v ON_ERROR_STOP=1 -f backend/sql/V2_7__credit_research.sql` con la conexión de destino ya verificada. Requiere app_users y permisos sobre credit_research y product_event_counts. No ejecutar reset_credit.sql.
- [ ] Instalar desde agent_service/requirements.txt en el entorno del servicio existente. El Dockerfile histórico instala solo requisitos de API y no basta para reproducir Playwright. Probar inicio, sesión real con cuenta de ensayo, cookies seguras, autorización ADMIN y eliminación en staging.

### P1 · Validación de lanzamiento

- [ ] Ejecutar desde la raíz `python -B -m unittest discover -s agent_service -t .` y `python -B -m backend.tests.credit_metrics` con PostgreSQL local disponible. En frontend ejecutar `npm ci`, `npm run build`, `npm test -- --watch=false --browsers=ChromeHeadless` y los scripts qa:prerender, qa:seo, qa:public, qa:browser, qa:domain, qa:legal y qa:brand. Desde raíz ejecutar `python -B frontend/scripts/verify-credit.py`. Usar Chrome instalado para compilar y Chrome Headless Shell para Karma si el navegador normal no conecta.
- [ ] Desplegar primero la API en el servicio actual. Nueva variable SARELA_CREDIT_METRICS, desactivada por defecto. Activar con valor 1 solo tras migración y aprobación. Reiniciar el servicio, comprobar salud, voto y métricas. Conservar la configuración del buscador y las cookies seguras. No activar pruebas locales en AWS.
- [ ] Revisar en modo de vista previa frontend/scripts/publish-google-frontend.ps1 con el perfil autorizado. Verificar destino, respaldo y versión del build antes de autorizar Apply. El script publica en S3 e invalida CloudFront. Verificar canónicas, 404, sitemap, robots, compresión y acceso público sin sesión. Comprobar caché de activos sin hash al reemplazar imágenes.
- [ ] Confirmar capacidad y límites de gasto, revisar tiempos de carga móvil y comprobar LCP, CLS e INP con tráfico real. Validar un conjunto pequeño de búsquedas únicamente con autorización de coste.

### P2 · Medición posterior

- [ ] Comparar tendencias de satisfacción y errores. Revisar muestreo manual de visibilidad con las 20 preguntas adjuntas. Medir coste solo cuando exista evidencia de facturación y evaluar investigación anónima limitada según abuso y demanda.

## Reversión

Desactivar SARELA_CREDIT_METRICS y reiniciar. Restaurar los archivos del respaldo del frontend mediante rollback-google-frontend.ps1 con el mismo ProfileName y BackupDirectory, primero en vista previa. El script no retira automáticamente las nuevas páginas SEO. Comparar el manifiesto con el respaldo, retirar solo las URLs introducidas por esta versión si corresponde e invalidar sus rutas. Conservar los activos necesarios por la versión anterior. Restaurar la versión previamente documentada de FastAPI. Mantener las tablas aditivas y sus datos. Verificar sesión, búsqueda, cuenta, páginas legales y sitemap. No revertir a avisos que contradigan un tratamiento todavía activo.
