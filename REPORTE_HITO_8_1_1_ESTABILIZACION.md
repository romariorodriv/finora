# Hito 8.1.1 · Entrega para auditoría

**Validación local completada. Cierre pendiente de proveedor real y auditoría independiente.** No se hizo push ni despliegue. No se inició 8.2.

| Revisión | Contenido |
| --- | --- |
| dc57fe8 | Base de comparación. No se presupone que sea la versión desplegada. |
| e31d96b | Persistencia, lectura de Credit, límites, clasificación y regresión. |
| a54cf92 | Informe de la Parte 1. |
| 2ee24d7c24245d3aee8d14c757207ef4e1d77654 | Código de la Parte 2, evaluador y recorridos reproducibles. |

Para resolver la revisión documental final ejecutar `git log -1 --format=%H -- REPORTE_HITO_8_1_1_ESTABILIZACION.md`. Las modificaciones locales previas de CSS y formato TypeScript, los tres documentos sin seguimiento y package-lock.json de la raíz quedan fuera de la entrega. El frontend validado se construyó con una copia del árbol versionado que excluía esas dos personalizaciones.

## Resultado funcional

- Los siete turnos informativos no crearon investigaciones. El modo local resuelve temas conocidos y ejemplos, y resume esos temas y el objetivo reciente. No se ha demostrado comprensión abierta con el modelo.
- En las cuatro ventanas, la pérdida de la respuesta HTTP después de aceptar el plazo conservó el borrador. El reintento usó el mismo requestId. Se obtuvo una investigación para 5 000 PEN a doce meses. El destino personal indicado después quedó asociado al chat. La tarea original es inmutable. La tarea vinculada por el cambio explícito a 6 500 conservó doce meses y destino personal.
- La aclaración tardía se guarda en draft_purpose cuando no hay borrador activo. Se sustituye al cambiar la referencia o abrir otro borrador. No reescribe resultados ni reevalúa retrospectivamente el producto. Una conversación distinta no hereda esa anotación.
- Las seis lecturas y una variante consultaron la misma tarea. En la muestra, Beta tenía TCEA de 12 % y Alfa de 21 %. El 3 % con máximo de 180 días quedó fuera. La TEA de 2 % no fue equiparada con TCEA. La estimación de Beta, S/ 5 313,72 en doce cuotas iguales, presupone ausencia de cargos adicionales. Son datos sintéticos, sin cotización individual.
- Credit prioriza rangos, condiciones, requisitos y datos por confirmar, con fuentes desplegables. La acción principal cambia de buscar a revisar requisitos. Se conserva la consulta de resultados, el historial y los simuladores secundarios.
- Los flujos autorizados solo usaron SIMULATION en un proceso aislado con receptor efímero en loopback. Las pruebas de compatibilidad de Debt habilitan su controlador únicamente en el servicio descartable. Se verificaron por separado los valores de seguridad normales.

## Riesgos y pendientes antes de 8.2

1. Ejecutar la [evaluación con OpenAI](GUIA_AUDITORIA_HITO_8_1_1.md) con cuotas y precios confirmados. Revisar naturalidad, ambigüedades y cambios de tema con evaluación humana.
2. Repetir la migración sobre una réplica autorizada de tamaño representativo. Verificar propietario, espera de bloqueos, respaldo externo y reversión. El ensayo local fue sintético.
3. Hacer la auditoría independiente después de un despliegue autorizado. Corroborar disponibilidad, alertas, ausencia de Debt y Action Engine, y la separación de usuarios. No existe validación de configuración productiva en esta entrega.
4. Medir capacidad con múltiples procesos. Los contadores de chat son locales al proceso y se reinician con él. Los límites de cola usan PostgreSQL. La lectura acotada a 30 entidades y 15 evidencias por entidad y los filtros de fuente pueden dejar información fuera. Revisar productos múltiples por página y vigencia. Reinspeccionar condiciones incompletas puede consumir más presupuesto.
5. Mantener pendientes la revisión jurídica y las autorizaciones externas. La prueba local no autoriza recopilar nuevos datos ni enviar solicitudes a entidades reales.

[Diagnóstico](DIAGNOSTICO_HITO_8_1_1.md) · [Resultados y criterios](RESULTADOS_QA_HITO_8_1_1.md) · [Despliegue y rollback](DESPLIEGUE_HITO_8_1_1.md) · [Auditoría](GUIA_AUDITORIA_HITO_8_1_1.md) · [Capturas](docs/hito8_1_1/)
