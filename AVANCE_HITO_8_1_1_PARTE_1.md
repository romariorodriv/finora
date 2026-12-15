# Hito 8.1.1 · Parte 1 de estabilización funcional

**En curso · entrega parcial del 14 de diciembre de 2026.** Base local y remota observada `dc57fe8`. Implementación y pruebas en `e31d96b`. El commit de documentación se identifica con `git log -1 -- AVANCE_HITO_8_1_1_PARTE_1.md`.

Se conservó la arquitectura Spring, Python y Angular. No hubo push, despliegue, cambios en producción ni solicitudes reales. Se mantuvieron los valores predeterminados `SARELA_INTERNAL_DEBT=false` y `SARELA_ACTION_MODE=DISABLED`. La configuración efectiva de producción no se consultó.

## Causas raíz y correcciones

| Causa comprobada en la base | Cambio y alcance |
| --- | --- |
| El intérprete reconstruía el importe mediante una coincidencia exacta con la pregunta del asistente. Solo recibía cuatro turnos. | Spring guarda monto, moneda, plazo, propósito y referencia a la tarea por conversación. Actualiza el borrador y el turno en la misma transacción. Al crear la tarea, el objetivo pasa a la cola y se limpia el borrador. La recuperación valida propietario y exclusión de memoria. |
| El contexto incluía un contador de resultados. La respuesta de recuperación era un acuse genérico. | Spring entrega hasta 30 entidades y 15 evidencias por entidad, con campos públicos seleccionados. El intérprete interno consulta esas observaciones sin enviar la colección al modelo externo. La operación de lectura devuelve RESULT con el mismo identificador. |
| Brain y Credit compartían seis mensajes por minuto y dos plazas de ejecución. El cliente Java convertía todas las excepciones HTTP en 503. | Se separaron las cuotas por usuario y canal. El cliente distingue cuota, proveedor, timeout, indisponibilidad y error interno. Se conserva Retry-After cuando se conoce. Angular mantiene borrador y requestId para reintentar el mismo envío y conserva la conversación si falla abrir otra. |
| La comparación de plazos solo interpretaba ciertos rangos en meses. La UI y la preparación de solicitudes usaban el monto como criterio suficiente. | Se descartan incompatibilidades por máximos en días o meses y ejemplos referenciales. Con plazo solicitado se exige evidencia de rango mensual y de monto en la misma fuente para marcar una coincidencia nueva. Se recalculan los rangos al finalizar. |

El contexto histórico sin borrador tiene una recuperación limitada a la entrada anterior del usuario o a una tarea vinculada. No se reconstruyeron masivamente conversaciones antiguas. Credit investiga en PEN. Los borradores en USD o EUR conservan la moneda y requieren que el usuario indique el importe en PEN. No se aplica conversión automática.

## Lecturas financieras

Las consultas agrupan conceptos de costo, pago, documentación, fuente, verificación pendiente y condiciones. Se usa evidencia HTTPS atribuible al mismo host. En formularios se proyectan nombres de campos permitidos, sin valores privados. Se comunica cuando la cobertura es parcial.

| Consulta | Verificación local |
| --- | --- |
| Menor costo conocido | La prueba con varias entidades identificó la TCEA publicada de 12 % frente a 21 %. Excluyó una TEA de 1 %, un ejemplo de 2 % y un plazo de 180 días. Con una sola entidad informó que no había dos valores comparables. |
| Requisitos para independientes | Mostró la entidad y el texto observado sobre recibos por honorarios con su fuente. |
| Procedencia | Recuperó textos y URL guardados en Credit. Se probó el rechazo de una tasa de otro dominio. |
| Información pendiente | Identificó cargos y cotización personalizada pendientes en la prueba de reinicio. |
| Total por pagar | Identificó como estimación la suma de cuotas mensuales iguales calculada con la TCEA publicada, sin cargos adicionales y con el plazo del objetivo. Cuando faltó una TCEA aplicable indicó el dato pendiente. |

La comparación usa TCEA y separa TEA siguiendo el criterio del [artículo 13 del reglamento de la SBS](https://www.sbs.gob.pe/Portals/0/jer/Auto_Nuevas_Empresas/Sistema_Financiero/7.%20Reg.%20de%20Gesti%C3%B3n%20de%20Conducta%20de%20Mercado_%20Res.%20SBS%20N%C2%B0%203274-2017.pdf#page=7). Las páginas pueden agrupar varios productos. Coincidir en página y rangos no acredita elegibilidad ni una tasa personalizada. Los máximos en días se usan para excluir incompatibilidades inequívocas, sin asumir que un mes equivale siempre a 30 días.

## Esquema y configuración

La nueva [V2_17](backend/sql/V2_17__brain_context.sql) se aplica después de V2_16, antes de iniciar el backend actualizado. Agrega cinco columnas anulables a agent_conversations y un índice para credit_task. La referencia se anula si se elimina la tarea. El script utiliza una transacción y un límite de espera de bloqueo de cinco segundos. Se validó en PostgreSQL 16.16 local con una base desechable derivada de un esquema de prueba y V2_13 a V2_17. No se probó sobre una copia de producción.

| Variable opcional | Predeterminado | Ámbito |
| --- | ---: | --- |
| SARELA_BRAIN_RPM | 30 | Brain por usuario y proceso Python |
| SARELA_CREDIT_CHAT_RPM | 12 | Chat y seguimiento de Credit por usuario y proceso |
| SARELA_CHAT_CONCURRENCY | 4 | Plazas simultáneas por proceso, una por usuario |
| SARELA_RESEARCH_RPM | 6 | Admisiones por usuario y agente de investigación en 60 segundos |
| SARELA_ACTION_RPM | 3 | Admisiones de acciones por usuario en 60 segundos, adicionales al límite existente |

Los controles de cola, concurrencia, presupuesto y autorización siguen activos. La admisión comprueba la clave de idempotencia antes de consumir cuota. Un 429 no inicia una nueva investigación. El historial y el borrador persisten en la base. El temporizador del cliente y las cuotas conversacionales en memoria se reinician con su proceso.

## Evidencias de prueba

| Ejecución final | Aprobadas | Fallidas | Bloqueadas |
| --- | ---: | ---: | ---: |
| Java local H2, seis clases relacionadas | 26 | 0 | 0 |
| BrainRestartIT con PostgreSQL, una fase por proceso | 2 fases | 0 | 0 |
| Python, descubrimiento completo en agent_service | 83 | 0 | 0 |
| Angular, Chrome Headless | 84 | 0 | 0 |

En la primera ejecución Java falló ApplicationIntegrationTest.concurrentDecisionsAndUserBudget porque el nuevo límite provisional de dos impedía la tercera acción admitida por el contrato anterior. Se ajustó el predeterminado a tres y se conservó la prueba de rechazo de la cuarta. Los conteos finales excluyen repeticiones.

En la prueba de reinicio se guardaron 4 600 PEN para un negocio y cinco turnos sobre inflación. Se cerraron la JVM y el intérprete Python, se iniciaron procesos nuevos contra la misma base y se reabrió la conversación. La respuesta sobre dos años completó el objetivo con 24 meses. Se cargó un resultado sintético en esa tarea y se efectuaron las cinco consultas. PostgreSQL registró por ejecución un CREATE y cinco RESULT. Se verificaron dos ejecuciones con usuarios de prueba distintos. La base local se detuvo al finalizar.

Las pruebas adicionales cubren plazo antes de importe, finalidad de vehículo, cambio de moneda, redacción anterior engañosa, aislamiento entre propietarios, reintento concurrente, límite de investigación, respuestas HTTP 429, 500, 502 y 504, recarga desde sessionStorage y recuperación del historial tras un fallo. La recarga de Angular y el reinicio de servicios se probaron por separado.

### Reproducción local

Desde la raíz, con el entorno Python del proyecto, JDK 25 y las dependencias instaladas, ejecutar en PowerShell

```powershell
.venv/Scripts/python.exe -B -m unittest discover -t . -s agent_service
Push-Location backend
mvn -B -o '-Dtest=BrainIntegrationTest,DurableTaskQueueTest,AgentTaskServiceTest,AgentMemoryIntegrationTest,ApplicationIntegrationTest,BrainInterpreterTest' test
Pop-Location
Push-Location frontend
npm test -- --watch=false --browsers=ChromeHeadless
Pop-Location
```

Para BrainRestartIT usar únicamente una base desechable local sarela_811 con esquema completo hasta V2_17. Definir SPRING_DATASOURCE_URL con JDBC PostgreSQL sobre 127.0.0.1, usuario de prueba y SPRING_JPA_HIBERNATE_DDL_AUTO=validate. Usar SARELA_AGENT_URL=http://127.0.0.1:55782 y la misma clave interna efímera de prueba en ambos procesos. Sin clave de proveedor, iniciar `python -m uvicorn agent_service.main:app --host 127.0.0.1 --port 55782 --lifespan off`. En backend ejecutar `mvn -B -o -Dtest=BrainRestartIT test` con SARELA_RESTART_PHASE=write. Reiniciar el intérprete y repetir Maven con SARELA_RESTART_PHASE=read. Usar el mismo SARELA_RESTART_RUN único para las dos fases. Estas variables de fase y ejecución son exclusivas de prueba.

## Parte 2 pendiente

- Validar en navegador de escritorio y móvil el recorrido completo con reinicios, varias conversaciones y una investigación de principio a fin. En esta entrega se inyectó el resultado sintético para comprobar lectura, sin navegar entidades reales.
- Ampliar cobertura de documentos, productos múltiples por página, otras unidades de plazo y resultados históricos. Validar precisión de atribución y vigencia antes de ampliar comparaciones. La interpretación determinista no cubre toda formulación posible.
- Medir carga y equidad con múltiples procesos, comprobar cuotas distribuidas y reintentos después de cerrar la pestaña. Probar fallos del proveedor en un entorno controlado. Las pruebas actuales simulan fallos de transporte.
- Validar el cambio de esquema sobre una réplica autorizada antes de considerar un despliegue. Mantener Debt y Action Engine deshabilitados.

Quedaron fuera de los commits los estilos y el formato local de credit-agent, los tres documentos locales preexistentes y package-lock.json de la raíz. Se comprobó la equivalencia de los árboles de sintaxis TypeScript de la copia local y la versión preparada para Git.
