# Sarela · Fase 1.1

10 de diciembre de 2026 · Base `cf30c7614ba45eedcefad645346946eaa42c0922`

## Resumen ejecutivo

Credit investiga fuentes públicas con el Browser Engine compartido. El plan normaliza y prioriza fichas desde referencias abiertas, conserva varias fichas por dominio y puede reservar parte de la búsqueda para refinar resultados. El navegador entrega observaciones al modelo, ejecuta acciones acotadas y vuelve a observar. La interfaz presenta primero una respuesta del agente y la conversación. Cobertura, procedencia, requisitos, formularios y errores quedan en secciones desplegables. La ejecución financiera sigue deshabilitada y los campos autorizados para recopilar quedan vacíos.

## Diagnóstico de la base

**Respaldo.** En la Fase 1 solo se incorporaba una URL si la referencia traía `host` y pasaba `target()` exactamente como llegó. `target()` rechazaba cualquier query o fragmento. El contador se calculaba antes del filtro, así que siete referencias podían coexistir con cero candidatos de navegación. La prueba con siete URL firmadas reproduce el respaldo y su motivo. Otra prueba demuestra que URLs con `utm_*`, fragmento y sin `host` se aceptan correctamente y que el metadato de host suministrado no cambia el destino real. El payload histórico de la corrida de producción no estaba disponible, por lo que no se atribuye cada rechazo a una URL concreta.

**Portales.** La Fase 1 convertía HTTP ≥400 y varios fallos del transporte en `PAGE_UNAVAILABLE`. El transporte fijado del motor obtuvo estos resultados de lectura pública desde la estación local, sin seguir redirecciones ni usar cuentas.

| Portal | HTTP con DNS fijado | Bytes del documento | Duración observada |
|---|---:|---:|---:|
| BCP | 403 | 130.454 | 843 ms |
| Interbank | 403 | 9.960 | 468 ms |
| BBVA | 403 | 2.229 | 63 ms |
| Wandoo | 200 | 488.107 | 1.047 ms |
| Solventa | 200 | 270.459 | 844 ms |
| Prestamype | 200 | 59.874 | 640 ms |

Una lectura con curl devolvió 200 para BCP e Interbank, y 403 para BBVA. La diferencia confirma que recibir contenido o llegar desde otro cliente no garantiza que el transporte del motor obtenga acceso. Los 403 del transporte fijado explican el cierre de esas lecturas locales; no acreditan la causa exacta del evento histórico en Lightsail. Se conserva el rechazo del portal sin reintento evasivo. [BCP](https://www.viabcp.com/creditos/credito-efectivo/prestamo-personal-bcp) · [Interbank](https://interbank.pe/creditos/prestamos/prestamo-personal) · [BBVA](https://www.bbva.pe/personas/productos/prestamos/personales.html)

## Arquitectura y cambios

```mermaid
flowchart LR
  A["Angular · conversación"] --> J["Spring · sesión y proxy"]
  J --> F["FastAPI · TaskManager"]
  F --> C["Credit · consultas, ranking y evidencia"]
  C --> S["OpenAI Responses · referencias"]
  C --> B["Browser Engine compartido"]
  B --> E["core.engine y ToolRegistry"]
  E --> M["Chat Completions"]
  E --> P["Chromium aislado y transporte fijado"]
  P --> E
  B --> C
  C --> A
```

| Aspecto | Antes | Ahora |
|---|---|---|
| Descubrimiento | Un resultado por host y rechazo de URL con parámetros. | Clasificación de referencias, canonicalización acotada, hasta tres fichas por dominio, orden por finalidad y refinamiento dentro del presupuesto. Blogs y comparadores se mantienen como referencias. HTTPS y visibilidad no certifican al prestamista. |
| Navegación | Un selector de enlaces y errores genéricos. | Inspección de página, búsqueda en observación, examen de formularios, sugerencia por índice, navegación autorizada y petición de intervención. Hasta tres redirecciones controladas del documento principal en el mismo host o alias www; se repiten DNS público, TLS y validación en cada salto. Se observa DOM dinámico, iframes del mismo origen y shadow roots abiertas con límites. |
| Modelo | `NOT_USED` o `FAILED` ocultaban la fase. | Telemetría de transporte, llamadas, respuestas, herramientas seleccionadas y ejecutadas, uso informado, timeout, fin y fallback. `SARELA_CREDIT_MODEL` prevalece para navegación, luego `SARELA_AGENT_MODEL` y el valor predeterminado `gpt-4.1-mini`. Búsqueda usa `SARELA_SEARCH_MODEL`. |
| Formularios | Cualquier bloque observado podía parecer un canal. | Se registran formularios, controles, simuladores, contacto, identidad, acceso, suscripciones, búsquedas y posibles canales por separado. Precalificación y solicitud exigen señales de crédito en DOM. La IA puede sugerir un tipo para un índice observado. Solo la clasificación respaldada por DOM cuenta en el resumen de evaluación. |
| Resultado | Las referencias solas podían marcar el job como completado. | El estado diferencia completado, parcial, presupuesto agotado, falta de fuentes, navegación degradada, servicio no disponible e intervención. Los parciales conservan evidencia. Un job sin evidencia de investigación queda fallido con motivo y referencias visibles si las hubo. |
| Experiencia | Cobertura en listado vertical y chat después de tarjetas. | Respuesta inicial, campo de seguimiento accesible y resumen compacto antes de detalles. Se conserva el seguimiento, presupuesto, piloto, movimientos, página pública y controles de cuenta. |

Se mantiene Chromium compartido por proceso, contexto separado, sandbox y política de red. El navegador observa botones sin pulsarlos y no expone JavaScript, comandos, envío ni escritura al modelo. Abrir menús arbitrarios podría disparar acciones de página y se dejó fuera; los controles ya visibles y enlaces públicos forman parte de la observación. Se conservan las señales de CAPTCHA y OTP sin interacción.

## Archivos

- Motor y transporte. `agent_service/core/{engine,llm,guardrails,tasks}.py`, `agent_service/tools/{browser,web_search}.py`, `agent_service/main.py`.
- Mercado, evidencia y formularios. `agent_service/agents/credit/{market,discovery,classification,autonomous_browser}.py`. Se revisaron `application.py`, `catalog.py`, `directory.py`, `comparison.py`, `conversation.py`, `core/budget.py` y el controlador Java. Spring ya reenviaba el JSON y no necesitó un contrato paralelo.
- Interfaz y E2E. `frontend/src/app/agents/credit-agent.component.{ts,html,css}`, `frontend/src/styles.css`, `frontend/scripts/test-credit-integration.py`.
- Pruebas. `agent_service/test_browser_engine.py`, `test_credit_browser.py`, `test_research_coverage.py`, `smoke_browser.py`.
- Documentación. `docs/{AGENTES,ARQUITECTURA,CREDIT_AUTONOMOUS_BROWSER,OPERACION}.md` y este reporte.

No se eliminaron archivos. La auditoría original y el lockfile raíz, que ya estaban sin rastrear, quedan fuera del commit. No se agregaron dependencias ni migraciones.

## Validación y consumo

| Prueba | Resultado |
|---|---|
| `python -B -m unittest discover -t . -s agent_service` | 49 aprobadas. Cubre selección de enlaces, navegación después de 404, destinos privados rechazados, redirecciones, 429, OTP/CAPTCHA, prompt externo no confiable, concurrencia, sugerencia sobre un formulario en shadow DOM, resultados parciales y fallos del modelo. |
| `mvn -B -o verify` | 164 aprobadas, JAR compilado con target 21 sobre JDK 25 local y H2 desechable. |
| `npm test -- --watch=false --browsers=ChromeHeadless` | 75 aprobadas. |
| `npm run build` y `qa:prerender`, `qa:seo`, `qa:public`, `qa:browser`, `qa:domain`, `qa:legal`, `qa:brand` | Build y verificaciones aprobadas. Bundle inicial de 459,42 kB, inferior al presupuesto de 500 kB. |
| `python -B frontend/scripts/test-credit-integration.py`, con y sin `--webkit` | Aprobada en Chromium y WebKit con emulación iPhone 13. Angular compilado → Spring con sesión sintética → FastAPI → Chromium de investigación. Verifica refinanciación y tarjetas, seguimiento conversacional, plan de lectura y ausencia de ejecución. Cubre anchos 360, 390, 430, 768, 1024 y 1440 px. No se utilizó Safari en un iPhone físico. |
| `python -B -m agent_service.smoke_browser` | `MODEL_NOT_CONFIGURED` en la estación local. No se encontró una credencial OpenAI cargada. El comando ofrece una prueba reproducible de OpenAI real sobre dos páginas sintéticas. |

La integración Chromium observó en una corrida sintética 2 páginas, 2 solicitudes, 206 bytes, 1 contexto y 1.437 ms. El modelo inyectado respondió dos veces y eligió y ejecutó un enlace una vez. El log registró `transport=injected` y cero informes de tokens. Estos datos demuestran que la decisión simulada controla Playwright. No miden calidad, tokens ni latencia de OpenAI real. La prueba de concurrencia comprobó un transporte activo con un slot y reutilización del mismo navegador. RAM de Lightsail no observada localmente; Linux registra una muestra del cgroup cuando está disponible. El límite comunicado para producción es MemoryHigh 600 MB, MemoryMax 850 MB y concurrencia 2.

## Aplicación manual y rollback

1. Validar el SHA aprobado en staging, con el mismo usuario de `sarela-agent`, sandbox de Chromium y perfil AppArmor. Instalar dependencias desde el lockfile y Chromium desde el Python del servicio. Ejecutar las tres suites, la prueba integrada y la prueba OpenAI con credencial autorizada. Si cambió la versión o ruta de Chromium, verificar que el perfil AppArmor abarca el ejecutable real y está en modo de cumplimiento. No ampliar permisos a todos los navegadores ni desactivar sandbox.
2. En el checkout de producción limpio, registrar el SHA anterior y el backup del frontend. Incorporar el SHA aprobado con avance rápido. Esta fase no requiere SQL ni cambio de Java; conservar la versión anterior del JAR cuando proviene de la Fase 1.

   ```bash
   cd /home/ubuntu/finora
   git status --short
   git rev-parse HEAD
   git pull --ff-only origin main
   git rev-parse HEAD
   .venv-agent/bin/python -B -m unittest discover -t . -s agent_service
   sudo systemctl restart sarela-agent
   curl -fsS http://127.0.0.1:8001/health
   curl -fsS http://127.0.0.1:8080/api/v1/health
   ```

3. Construir Angular en CI con `npm ci` y `npm run build`, validar SEO y publicar `frontend/dist/frontend/browser` por el proceso aprobado. Hacer vista previa con `publish-google-frontend.ps1 -ProfileName <perfil> -BuildDirectory <build> -BackupDirectory <backup>`. Añadir `-Apply` solo después de verificar el origen y el backup. Verificar conversación, resumen, formularios y logs después de publicar. [Runbook](docs/OPERACION.md)
4. Si el problema es del frontend, restaurar el backup con `rollback-google-frontend.ps1 -ProfileName <perfil> -BackupDirectory <backup>` en vista previa y luego `-Apply`. Si es de Python, confirmar checkout limpio y restaurar el SHA registrado con `git switch --detach <sha-anterior>`, después `sudo systemctl restart sarela-agent` y comprobar health. Registrar el estado y volver a `main` solo con una revisión preparada. Los trabajos en memoria activos se pierden al reiniciar.

### Diagnóstico en Lightsail

```bash
sudo systemctl show sarela-agent -p User -p MainPID -p EnvironmentFiles -p MemoryCurrent -p MemoryPeak -p MemoryHigh -p MemoryMax
sudo aa-status
sudo journalctl -k --since '30 min ago' --grep='apparmor.*DENIED' --no-pager
sudo journalctl -u sarela-agent --since '30 min ago' --grep='public_browser|public_search|credit_research' --no-pager
agent_pid=$(systemctl show sarela-agent --property=MainPID --value)
sudo python3 - "$agent_pid" <<'PY'
from pathlib import Path
import sys
items = Path("/proc", sys.argv[1], "environ").read_bytes().split(b"\0")
value = next((item.partition(b"=")[2] for item in items if item.startswith(b"OPENAI_API_KEY=")), b"")
print("OPENAI_API_KEY configured:", bool(value.strip()))
PY
```

## Riesgos y límites

- La verificación de OpenAI real, el entorno efectivo de systemd y la memoria del servicio en Lightsail requieren acceso de operación y credencial autorizada. La estación local no confirmó esos datos. Los 403 de los portales se conservan como evidencia de restricciones, incluso cuando el cuerpo contiene HTML.
- La capa de lectura conserva el mismo aislamiento de red y AppArmor. Recursos y widgets de terceros, query strings funcionales, redirecciones a otros hosts, frames cerrados y flujos de clic pueden reducir cobertura. La redacción y el filtro de prompt injection son defensas parciales. El conjunto de herramientas es la frontera de autorización.
- La clasificación indica finalidad aparente y conserva atributos públicos. Un campo obligatorio observado y una sugerencia del modelo no autorizan recopilar datos ni afirman viabilidad del canal. Persistencia, conciliación y conectores reales siguen fuera del alcance.
