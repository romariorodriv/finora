# Aprender Sarela desde el código
Ruta de estudio para Credit. Leer las fuentes en este orden, sin confundir el piloto con un agente autónomo general.

| Orden | Archivo | Pregunta de estudio |
|---|---|---|
| 1 | frontend/src/main.ts, app.config.ts, app.component.ts | ¿Cómo arranca Angular y restaura la sesión? |
| 2 | frontend/src/app/agents/agent-workspace.component.ts | ¿Cómo comparte estructura un especialista? |
| 3 | frontend/src/app/agents/credit-agent.component.ts y .html | ¿Cómo pasa de monto a plazo, POST, polling y finish? |
| 4 | backend/src/main/java/com/finora/app/agents/CreditAgentController.java | ¿Cómo valida la sesión, propietario, ID y consentimiento? |
| 5 | agent_service/main.py | ¿Cómo FastAPI valida la clave privada y recibe peticiones? |
| 6 | agent_service/runtime.py y core/agent.py | ¿Cómo se registra un especialista? |
| 7 | agent_service/core/tasks.py | ¿Qué es una cola, un semáforo, una tarea y el TTL? |
| 8 | agent_service/agents/credit/discovery.py | ¿Cómo Playwright inspecciona portales? |
| 9 | agent_service/tools/browser.py, core/engine.py, core/tools.py, core/llm.py | ¿Cómo se elige y ejecuta una herramienta acotada? |
| 10 | agent_service/agents/credit/classification.py, evidence.py, comparison.py, specialist.py | ¿Cómo se transforma texto en evidencia y comparación conservadora? |
| 11 | agent_service/test_workflow.py y test_engine.py | ¿Qué garantías se comprueban y cuáles faltan? |
| 12 | frontend/scripts/prerender-public-home.mjs | ¿Cómo se genera HTML público indexable sin exponer datos privados? |

## Ejercicio trazable
En un entorno de prueba, abre DevTools > Network, inicia Credit con S/ 3000 y 12 meses (datos ficticios). Identifica POST jobs, GET jobs/id, POST finish. Observa QUEUED, INVESTIGATING, WAITING_DATA y COMPLETED; usa journalctl solo con acceso autorizado. No copies cookies ni claves. Explica en qué archivo se origina cada estado. Repite sin consentimiento y confirma que finish no se ejecuta. El monto y plazo no se envían al proveedor, ni se usan para personalizar la búsqueda externa.

## Arquitectura
Angular es la interfaz; Java autentica y actúa como frontera; Python ejecuta tareas. El LLM es opcional para clasificar metadatos y elegir enlaces públicos, no decide solvencia. La comparación es determinista. Los datos de tareas están en RAM y se pierden al reiniciar. No hay memoria persistente ni chat libre.
