# Marcha blanca de Sarela
## Alcance
Invitar inicialmente hasta 20 personas, en grupos pequeños (no 20 concurrentes). Acceso anticipado, sin anunciar aprobación de préstamos ni precios no definidos. Credit investiga portales públicos, no evalúa elegibilidad. Mis Finanzas conserva su flujo opcional de Gmail. No ofrecer Gmail a usuarios fuera de las autorizaciones aprobadas en Google Cloud. Confirmar configuración real y requisitos aplicables antes de invitar.

## Puerta de lanzamiento (todos deben pasar)
- CI Python y Java verdes; build Angular y QA SEO verdes. Revisar explícitamente pruebas Angular aun si el workflow histórico permite fallos.
- SHA desplegado, endpoints health, JAR actualizado; confirmar HTML y bundles de CloudFront contra build.
- Dos cuentas de prueba: iniciar, encolar, consultar, finalizar; propietario ajeno recibe 404; consentimiento falso rechazado. Probar fallo total de portales, 429, recuperación de polling, reinicio y expiración.
- Probar una investigación real y contrastar cada frase con su fuente; revisar ausencia de ofertas inventadas, no PII, no envíos POST al proveedor, límites de red. Aislamiento DNS/egress de infraestructura sigue pendiente: no abrir tráfico amplio hasta resolverlo.
- Verificar móvil y escritorio, Google login, Gmail solo si autorizado, movimientos, feedback, logout, eliminación de cuenta en cuenta desechable.
- Search Console: inspeccionar home y /sarela-credit.html, probar URL publicada, reenviar sitemap. Revisar robots, canonical y contenido sin JS. No afirmar indexación antes de confirmarla.
- Revisar páginas legales, tratamiento de datos, consentimiento y permisos de Gmail, e identidad del responsable. No cambiar políticas ni activar cobros sin revisión.

## Captación
Semana 1: invitar 5 usuarios conocidos, observar primer uso, corregir bloqueantes. Luego hasta 15 adicionales si la capacidad lo permite. Compartir landing y guías con enlaces UTM sin información personal. No enviar mensajes masivos no solicitados. Usar formulario de feedback existente; no instalar rastreadores sin revisar privacidad.

Mensaje sugerido: Estoy probando Sarela, una herramienta para entender tus gastos e investigar condiciones públicas de créditos en Perú. Si te interesa, entra a https://sarelaapp.com y cuéntame qué te resulta útil y qué mejorarías. Es un piloto; no concede ni solicita préstamos.

## Medición inicial sin nuevo tracking
Operador registra números agregados, no DNI, correos, montos ni búsquedas individuales: invitados, cuentas creadas (consulta agregada autorizada de PostgreSQL), personas que reportan primera tarea completada, feedback recibido, fallos, tiempo observado de respuesta. No inventar eventos de conversión; aún no hay telemetría persistente de Credit. Revisar diariamente Search Console y métricas de CloudFront/servidor. Meta propuesta: 20 invitados, 10 activaciones, 5 feedbacks, cero incidentes críticos; son objetivos, no resultados.
## Detener invitaciones
Si hay accesos cruzados, fallos de autenticación, datos expuestos, textos engañosos, uso elevado de RAM o cola saturada, detener captación y resolver. No hay automatización de envío de invitaciones en este commit.
