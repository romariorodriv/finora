# Ejecución de solicitudes · entrega parcial

## Flujo comprobable

Angular presenta el alcance desde ApplicationsComponent en Credit, Actividad y Mis datos. Spring valida al propietario y registra revisión y decisión en CreditConsent. Al autorizar, ApplicationController crea un trabajo application en DurableTaskQueue dentro de la misma transacción. Este comparte admisión, intentos, eventos, presupuesto de concurrencia, heartbeat y recuperación con el resto de agentes. La referencia de origen es única. Una segunda autorización para el mismo objetivo se rechaza.

El worker en agent_service/core/worker.py entrega el trabajo a core/actions.py. Playwright abre un servidor HTTP efímero en loopback. Una huella del HTML, destino exacto, método y lista cerrada de campos limitan el envío. El endpoint intent de AgentTaskWorkerController vuelve a validar propietario, lease, worker, modo, consentimiento, objetivo y caducidad. El registro intentAt es el punto de control previo al POST. Desde ese momento el estado es incierto hasta que la confirmación y referencia coinciden. La recuperación de una acción vencida nunca reintenta el envío. SUBMITTED acredita recepción de la simulación. La aprobación financiera no se infiere.

## Canales

| Canal | Implementación y prueba | Configuración real |
| --- | --- | --- |
| Web | Formulario local con POST y referencia, integrado en la cola y probado con Playwright | Ninguna entidad autorizada |
| Correo | Vista previa y transporte inyectado en channels.py, prueba unitaria | Faltan destinatario oficial, permisos de envío y proveedor. Gmail no cambia |
| WhatsApp | Mensaje y destinatario sintético, prueba unitaria | Pendientes proveedor empresarial, permisos y canal verificado |
| API | Cuerpo tipado y referencia simulada, prueba unitaria | Faltan contrato, credenciales y aprobación |

Las tres últimas pruebas usan dobles de transporte y el contrato Connector. No están conectadas a la cola ni disponibles en la interfaz. Ningún canal está configurado, aprobado o validado para envío real. Cambiar el modo por sí solo no activa proveedores.

## Límites y riesgos

- El simulador admite monto y plazo. No automatiza portales arbitrarios. Un cambio de formulario exige revisión. Faltan reanudación guiada y conciliación automática.
- La deduplicación cubre la misma investigación, sin comparación semántica entre objetivos nuevos equivalentes. Una revisión cancelada o vencida no se regenera para el mismo objetivo.
- El consumo de investigación conserva su motor. Brain registra tokens reportados. El worker registra duración de la acción. Faltan consolidación de costos, desglose completo de planificación y límites por entidad real.
- La retención de la respuesta laboral es configurable. Los consentimientos quedan vinculados a la tarea. Falta política aprobada de conservación de evidencias, gestión de documentos y evaluación de transferencias internacionales.
- H8.2 requiere referencias oficiales, permisos de lectura independientes, eventos de respuesta verificables y conciliación de estados inciertos. No hay seguimiento periódico.

## Evidencia local con datos sintéticos

[Inicio en escritorio](docs/hito8/dashboard.png) · [Inicio móvil](docs/hito8/dashboard-mobile.png) · [Credit en escritorio](docs/hito8/credit.png) · [Credit móvil](docs/hito8/credit-mobile.png)

La [guía de pruebas](GUIA_PRUEBAS_SOLICITUDES_CONTROLADAS.md) describe el escenario. El [procedimiento de despliegue](DESPLIEGUE_SARELA_H5_H8_1.md) documenta variables y reversión. El inventario exacto de archivos se obtiene con git diff --name-status 0a7bfae HEAD.

## Validación

En los últimos pases se ejecutaron 344 pruebas unitarias y de integración de las suites. Java 187, Python 76 y Angular 81. Todas aprobadas, sin fallos finales. Se cuentan por separado el escenario integral, los ensayos de migración y los siete scripts QA de dominio, SEO, legal, marca, prerender, páginas públicas y navegador. Pasaron el empaquetado Java y el build de producción Angular. El script legal revisa páginas públicas, sin dictamen jurídico.

La prueba integral detectó inicialmente que el filtro de seguridad no admitía la ruta interna de intención. Se agregó la ruta POST a SecurityConfig manteniendo la verificación de la clave del worker y la validación de la concesión. En Angular se actualizó la prueba de landing para exigir una sola tarjeta pública y ausencia de Debt. Chrome convencional no se conectó a Karma en el primer intento. La suite final utilizó Chromium Headless Shell.

Quedan pendientes ensayos específicos de caída en cada etapa, OTP y CAPTCHA por proveedor, validez del consentimiento ante cambios de condiciones en canales reales y pruebas con un modelo real. No se enviaron solicitudes a bancos.
