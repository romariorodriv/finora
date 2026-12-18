# Credit — guía del código

Esta carpeta contiene el agente mínimo en construcción. Se ejecuta por consola,
sin conexión con el frontend, la API de Sarela ni PostgreSQL.

| Archivo | Responsabilidad |
| --- | --- |
| `search.py` | Recibe monto y plazo, busca candidatos citados mediante OpenAI Web Search y devuelve URLs. |
| `browser.py` | Abre una página con Playwright, lee los elementos visibles y devuelve una observación o un error de acceso. |
| `decision.py` | Reduce esa observación, pide una decisión a OpenAI y valida los identificadores elegidos. No navega. |
| `flow.py` | Coordina la navegación: llama al navegador y a la decisión, sigue un enlace observado permitido o termina. |
| `__init__.py` | Identifica el paquete Python. No ejecuta el agente. |
| `tests/` | Pruebas del buscador, navegador y flujo (incluida la decisión). No forman parte de la ejecución del agente. |

## Orden de lectura y pruebas

Desde la raíz del repositorio, con el entorno virtual activo y Chromium
instalado:

1. `python -m agent_service.credit.search 3000 12` — descubre candidatos.
2. `python -m agent_service.credit.browser https://example.com/` — prueba la lectura de una URL revisada.
3. `python -m agent_service.credit.flow https://example.com/ 3000 12` — ejecuta el flujo de una URL revisada.

La búsqueda todavía es independiente: se elige manualmente una de sus URLs.
El flujo sigue este recorrido:

```text
flow.py (URL inicial, monto, plazo)
  -> browser.py (inspect)
       -> error: terminar sin llamar al modelo
       -> página leída: decision.py (compact_observation, decide)
            -> FOLLOW_LINK: flow.py valida y repite con el enlace observado
            -> PREQUALIFICATION_FOUND / APPLICATION_FOUND / SIMULATOR_FOUND:
               devolver la fuente y los campos observados
            -> USER_INTERVENTION / STOP / error: terminar
```

Máximo tres páginas y una llamada al modelo por página legible. No se
rellenan ni se envían formularios, ni se aceptan consentimientos.
El flujo registra sus pasos y consumo. Solo usar URLs públicas de confianza
revisadas por el operador: faltan controles de aislamiento de red antes de
integrar con la API o desplegar. Ver las limitaciones en el README principal.

## Pruebas automáticas

```bash
python -m unittest discover -t . -s agent_service/credit/tests -v
```

Se usan respuestas simuladas y páginas sintéticas; no se gastan créditos de
OpenAI. Las pruebas reales de Chromium requieren el navegador y su sandbox.
