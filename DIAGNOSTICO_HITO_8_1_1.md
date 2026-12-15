# Diagnóstico de estabilización · 14 de diciembre de 2026

## Alcance

La [Parte 1](AVANCE_HITO_8_1_1_PARTE_1.md) documenta el análisis desde dc57fe8. La Parte 2 partió de e31d96b y a54cf92. Se revisaron esos cambios, el estado Git, README, guía de desarrollo y estado de implementación antes de intervenir.

## Hallazgos reproducibles

| Síntoma | Evidencia y causa local | Corrección |
| --- | --- | --- |
| La respuesta sobre el plazo perdía el monto | El intérprete anterior reconstruía el importe leyendo una pregunta concreta. | V2_17 guarda el borrador. La sección de objetivo de la Parte 1 detalla la transición. |
| El tercer mensaje no aportaba el destino | Tras la creación de la tarea al segundo turno se limpiaba el borrador y no quedaba dónde asociar la finalidad posterior. | PURPOSE enlaza el destino a la tarea actual en la conversación. Se recupera al resumir y al cambiar el monto. |
| Seguimientos informativos sin proveedor | Preguntas sobre capacidades, ejemplo y resumen podían terminar en un mensaje de configuración. | Glosario acotado y seguimiento por temas presentes en los mensajes del usuario. El historial local abarca doce turnos. El proveedor conserva cuatro. |
| La consulta de resultados devolvía un acuse de recuperación | La lectura de RESULT no describía las observaciones. | El resumen muestra las entidades, evidencia, fuente y advertencias. Las consultas de costo no disparan la cola. |
| Faltaba una TCEA disponible | La primera sesión de navegador dejó en PostgreSQL monto y plazo sin tasa. El filtro de longitud descartó «TCEA 12%». | Las etiquetas cortas de tasa requieren un porcentaje explícito. |
| Otra ejecución perdió condiciones de Beta | El registro recuperado tenía memory_reused y solo un monto. La selección daba por verificada la página completa. | Se vuelve a inspeccionar la referencia en una nueva investigación con plazo si faltan dimensiones. La lectura de resultados guardados no vuelve a investigar. |
| 429 y errores opacos | Brain y Credit compartían seis mensajes. Spring convertía errores del intérprete en indisponibilidad. | Cuotas separadas y tratamiento de 429, 502, 503, 504 y errores internos. Ver la Parte 1. |
| Debt ausente con respuesta 500 | Una solicitud autenticada a la ruta desactivada llegaba al manejador genérico de Spring. | Las excepciones de recurso o ruta ausente devuelven 404. La prueba interna de Debt comprueba ocultación en Actividad y consulta su endpoint exclusivo de prueba. |
| Mensajes y controles desplazados | La conversación bajaba al final de la tarjeta. En 360 px la barra inferior cubría parte de Autorizar. | Se posiciona la última pregunta, se evita repetir tarjetas y se deja margen de desplazamiento. Playwright comprueba el punto de interacción. |
| Publicidad inconsistente | La landing decía dos especialistas aunque solo mostraba Credit. | El contenido público y prerenderizado describe el acceso piloto a Credit. |

## Límites de atribución

No se accedió a eventos, configuración ni telemetría de producción. **La causa de la indisponibilidad anterior sigue sin determinarse.** Los fallos locales no demuestran la causa de ese incidente. En una incidencia nueva, correlacionar ventana UTC, salud de los dos servicios, versiones, estado de la cola, bloqueos y conteos por código HTTP, sin copiar cuerpos, sesiones, datos financieros ni variables de entorno. Ver [diagnóstico operativo](DESPLIEGUE_HITO_8_1_1.md).
