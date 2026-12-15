# Resultados QA · Hito 8.1.1

Ejecución local del 14 de diciembre de 2026. Base de la Parte 2 a54cf92. Código validado 2ee24d7. Todos los datos de usuario y referencias de crédito son de prueba.

## Regresión final

| Suite | Resultado | Alcance |
| --- | --- | --- |
| Java | 190 aprobadas, 0 fallidas, 0 errores, 0 omitidas | Maven verify sin filtro. Las 26 de la Parte 1 cubrían seis clases. Las 188 históricas correspondían a otra revisión. No se retiraron pruebas. |
| Java y PostgreSQL | 2 fases aprobadas | BrainRestartIT en procesos diferentes, fuera del conteo de 190. |
| Python | 86 aprobadas, 0 fallidas | unittest discover, incluidos límites del evaluador y respuesta inválida. |
| Angular | 84 aprobadas, 0 fallidas | Chrome Headless sobre los archivos de entrega. |
| PostgreSQL 16.16 | Aprobada | V2_13 a V2_17 en esquema local, JPA validate, reinicios, aislamiento y restauración de un dump SQL anterior a V2_17 con un turno preexistente. Se conservó ese turno y las columnas nuevas quedaron nulas. |
| Build Angular de producción | Aprobado | npm run build, imágenes y prerender. |
| Dominio, legal, marca, SEO, prerender, pública y navegador | 7 aprobadas | qa:domain, qa:legal, qa:brand, qa:seo, qa:prerender, qa:public y qa:browser terminaron con código 0. La comprobación legal valida marcadores y archivos. |
| Playwright de regresión | Aprobado | Recorridos base Chromium y WebKit, --memory-postgres y --actions. Recuperación tras reiniciar servicios, evidencia y uso del proveedor sintético, datos aislados y receptor local. |
| Playwright de Parte 2 | 4 recorridos de Brain y 4 de privacidad aprobados | Sesiones autenticadas sobre PostgreSQL, Angular, Spring, FastAPI y worker. Se simularon páginas y búsqueda externa. Las validaciones de pago y evidencia son locales. |
| Evaluador sin conexión | 3 lecturas aprobadas, 3 turnos semánticos bloqueados | Cero llamadas al proveedor. No equivale a validación real. |

## Evidencias visuales

Los tamaños son píxeles CSS. WebKit se ejecutó mediante emulación móvil. Cada fila conserva siete capturas de la ejecución final.

| Motor y viewport | Conversación | Navegación | Privacidad y receptor |
| --- | --- | --- | --- |
| Chromium 1440 × 900 | [Chat](docs/hito8_1_1/1440-chat.png) · [Historial](docs/hito8_1_1/1440-historial.png) | [Inicio](docs/hito8_1_1/1440-inicio.png) · [Credit](docs/hito8_1_1/1440-credit.png) · [Actividad](docs/hito8_1_1/1440-actividad.png) | [Alcance](docs/hito8_1_1/1440-consentimiento.png) · [Confirmación](docs/hito8_1_1/1440-decision.png) |
| Chromium 1280 × 800 | [Chat](docs/hito8_1_1/1280-chat.png) · [Historial](docs/hito8_1_1/1280-historial.png) | [Inicio](docs/hito8_1_1/1280-inicio.png) · [Credit](docs/hito8_1_1/1280-credit.png) · [Actividad](docs/hito8_1_1/1280-actividad.png) | [Alcance](docs/hito8_1_1/1280-consentimiento.png) · [Expiración](docs/hito8_1_1/1280-decision.png) |
| WebKit 390 × 844 | [Chat](docs/hito8_1_1/390-chat.png) · [Historial](docs/hito8_1_1/390-historial.png) | [Inicio](docs/hito8_1_1/390-inicio.png) · [Credit](docs/hito8_1_1/390-credit.png) · [Actividad](docs/hito8_1_1/390-actividad.png) | [Alcance](docs/hito8_1_1/390-consentimiento.png) · [Revocación](docs/hito8_1_1/390-decision.png) |
| WebKit 360 × 800 | [Chat](docs/hito8_1_1/360-chat.png) · [Historial](docs/hito8_1_1/360-historial.png) | [Inicio](docs/hito8_1_1/360-inicio.png) · [Credit](docs/hito8_1_1/360-credit.png) · [Actividad](docs/hito8_1_1/360-actividad.png) | [Alcance](docs/hito8_1_1/360-consentimiento.png) · [Sin confirmación](docs/hito8_1_1/360-decision.png) |

Se comprobó que la página no excedía el ancho de la ventana, se interactuó con los controles y se revisaron visualmente capturas móviles. La autorización se realizó por clic en Angular. Cada caso rechazó un alcance modificado, un usuario ajeno y un segundo intento. Se verificó que el campo laboral almacenado no era nulo ni contenía el valor en claro, que se podía recuperar y que al eliminarlo se anularon campo y vencimiento. La prueba de vencimiento adelantó la expiración solo en la base local. La revocación ocurrió antes de registrar la intención. El receptor sin respuesta concluyente dejó SUBMISSION_UNCONFIRMED sin referencia confirmada.

## Criterios individuales

| Criterio | Estado | Evidencia y límite |
| --- | --- | --- |
| Continuidad conversacional controlada | Aprobado | Siete mensajes generales, ejemplo contextual y resumen sin alta de tarea. |
| Persistencia del objetivo | Aprobado | Recarga, historial, cambio de tema, procesos reiniciados y cambio de monto. |
| Recuperación de resultados | Aprobado | Misma tarea y mismo contador de búsquedas durante las consultas. |
| Compatibilidad financiera | Aprobado | Exclusión de 180 días para doce meses, TEA separada, cotización pendiente, ejemplos excluidos y vínculos a evidencia. |
| Seguridad en entorno aislado | Aprobado | Consentimiento, titularidad, caducidad, revocación, cifrado y eliminación de la respuesta laboral. |
| Manejo de errores | Aprobado | 429 con espera, 502, 503, 504, 500, salida inválida y reintento probados en las capas correspondientes. Se simuló pérdida de respuesta en navegador. |
| Ausencia de tareas duplicadas | Aprobado | Repetición de requestId después del POST confirmado en servidor, concurrencia e idempotencia de decisión. |
| Debt deshabilitado | Aprobado | Registro Python sin Debt, API oculta, actividad filtrada, menú, dashboard y sugerencias, HTML, metadatos y prerender revisados. La orientación general no activó el agente. |
| Action Engine deshabilitado | Aprobado | Con DISABLED no hubo autorización visible y la revisión devolvió 409. SIMULATION se probó aparte. |
| Experiencia móvil | Aprobado | Dos ventanas móviles y dos de escritorio, navegación y botones. No se ensayó hardware físico. |
| Regresiones | Aprobado | Suites completas y recorridos descritos. |
| Consumo controlado local | Aprobado | Separación de usuario y canal, límites antes de invocar transporte, reintentos y pruebas sin gasto real. |
| Naturalidad y consumo real de OpenAI | Bloqueado | Sin clave autorizada disponible en la sesión. |
| Capacidad distribuida, ensayo de réplica y auditoría de producción | Pendiente | Fuera de la ejecución local. |

No quedaron pruebas ejecutadas fallidas en la última ronda. Durante el diagnóstico se observaron fallos de tasa breve, caché parcial, HTTP 500 en una ruta ausente y una expectativa obsoleta del test interno de Debt. El escenario de 360 px también tuvo un arranque sin compositor visible. Se amplió la espera inicial a 15 segundos y pasó en la repetición. No se determinó la causa de aquel arranque. Los fallos intermedios no se suman como ejecuciones finales.
