# Sarela · Fase 1

10 de diciembre de 2026 · Base local `bffa1e6` · Diagnóstico de entrada `AUDITORIA_SARELA_ESTADO_ACTUAL.md`

## Resultado

Credit usa un Browser Engine compartido para investigar fuentes públicas y revisar formularios. Angular distingue referencias descubiertas, dominios visitados, páginas inspeccionadas, formularios, campos observados, campos marcados como obligatorios, campos autorizados para recopilación, errores y motivo de finalización. El endpoint de ejecución bancaria sigue devolviendo `EXECUTION_DISABLED`. Los campos autorizados para recopilar quedan vacíos.

## Arquitectura resultante

```mermaid
flowchart LR
    A["Angular · meta, progreso y cobertura"] --> J["Spring · sesión, dueño y validación"]
    J --> F["FastAPI · jobs y plan"]
    F --> C["Credit · mercado, evidencia y comparación"]
    C --> S["OpenAI Responses · referencias públicas"]
    C --> B["Browser Engine compartido"]
    B --> E["core.engine y ToolRegistry"]
    E --> M["Modelo · elige enlace, termina o pide intervención"]
    E --> P["Chromium compartido · contexto aislado"]
    P --> H["Transporte HTTPS fijado · GET y HEAD"]
    H --> W["Host público permitido"]
    P -->|Nueva observación DOM| E
```

- La primera observación entrega texto visible, enlaces, botones y formularios al ciclo. La IA elige un índice permitido, recibe la página siguiente o un error recuperable y decide el siguiente paso. Sin modelo, se conserva la observación inicial. El registro solo expone navegación pública e intervención. El navegador observa botones y formularios sin activarlos. Un especialista nuevo puede suministrar sus propias instrucciones al mismo motor.
- Las URL de la búsqueda abierta tienen prioridad. El directorio participa como identidad y respaldo si no queda ninguna URL apta. Credit agrega evidencia, conserva procedencia y reutiliza páginas inspeccionadas al consultar el plan. El catálogo existente conserva evidencia pública durante 24 h.
- Chromium comparte un proceso y usa un contexto por exploración. La política común bloquea escrituras, cruces de host, redirecciones, WebSockets, service workers, descargas y URL sensibles. Un transporte separado resuelve DNS, fija una IP pública, exige TLS y devuelve el recurso a Playwright sin cookies, credenciales ni cuerpos. El navegador de producción requiere sandbox. OTP/CAPTCHA detienen la exploración cuando se detectan.
- Los logs contabilizan tiempo de espera, duración, páginas, errores, solicitudes y bytes. El límite de concurrencia es global **por proceso**. Los presupuestos de exploración, pasos, solicitudes y escaneo se documentan junto al motor. La fase no añade persistencia de jobs, conectores ni migraciones.

## Archivos

| Área | Cambios |
|---|---|
| Motor | `agent_service/tools/browser.py`, `core/guardrails.py` y `core/engine.py` comparten Chromium, política de transporte y ciclo de herramientas. `agent_service/main.py` gestiona el cierre del navegador y reutiliza el adaptador de Credit en el plan. |
| Credit | `agent_service/agents/credit/discovery.py`, `autonomous_browser.py` y `application.py` integran el navegador, cobertura, metadatos observados y autorización vacía. `CreditAgentController.java` y `CreditMemoryController.java` aceptan `card`, igual que Python. |
| UI | `frontend/src/app/agents/credit-agent.component.{ts,html}` presenta cobertura y formularios públicos. `workspace.component.{ts,html}` distingue préstamo para refinanciar de organización de deudas, mantiene acceso móvil a feedback y expone estados de Gmail incompletos. `dashboard/dashboard-theme.css` y `src/styles.css` ajustan navegación móvil y contienen el scroll de la tabla de movimientos. |
| Base local incluida | `app.component.{ts,html}`, `workspace.component.{ts,html}` y la prueba de landing conservan la carga diferida previa. `credit-agent.component.html` conserva la corrección previa del simulador. Los cinco WebP de `frontend/public/images/` se incorporan como dependencias del build de la portada, conservando sus archivos. El lockfile no rastreado de la raíz y la auditoría anterior quedan fuera de este cambio. |
| Pruebas | `agent_service/test_browser_engine.py` y ajustes en `test_credit_browser.py`, `test_engine.py`, `test_workflow.py`. `frontend/src/app/{app.component.spec.ts,premium-layout.spec.ts,landing/landing.component.spec.ts}`. `.github/workflows/sarela-core.yml` descubre la suite Python completa. |
| QA | `frontend/scripts/test-credit-integration.py` y `qa-local-api.ps1` arrancan una prueba local con sesión sintética, Java y FastAPI. `verify-public-browser.mjs` verifica la paleta vigente. `tests/legal-deployment.tests.ps1` suministra los artefactos de SEO y el prerender que espera la publicación. `publish-google-frontend.ps1` publica index después de los otros HTML. |
| Documentación | `docs/{AGENTES,ARQUITECTURA,CREDIT_AUTONOMOUS_BROWSER,OPERACION}.md` y este reporte. |

**Eliminado:** `agent_service/agents/credit/verify.py`. Sus únicos consumidores encontrados eran el descubrimiento anterior, el segundo escáner y una prueba. DNS público, TLS fijado, límite de respuestas y rechazo de redirecciones se trasladaron al transporte compartido; la extracción de texto quedó en Chromium. Los tests de destinos privados y sintaxis URL apuntan a la política común. Se conservan migraciones, registro de sesiones y módulos financieros.

## Diferencias respecto a la auditoría

| Antes | Ahora |
|---|---|
| Dos navegadores y un verificador de texto, con políticas diferentes. | Un motor compartido y un transporte para investigación inicial, dominios nuevos y candidatos del plan. |
| La IA elegía un enlace en una rama secundaria de texto estático; el escaneo de formularios seguía una sola heurística. | El ciclo observa DOM, deja que el modelo elija un enlace, observa nuevamente y puede recuperarse de un error o detenerse por intervención. |
| `required_fields` mezclaba campos reconocidos y obligatorios; DNI opcional rompía la prueba. | DNI opcional queda observado, el campo marcado `required` queda obligatorio y la lista autorizada permanece vacía. |
| «Consultar si califico» abría un escaneo sin evaluación. | «Revisar formularios públicos» identifica el alcance efectivo y muestra evidencia y estados. |
| La meta de refinanciar podía activar Debt y Java rechazaba tarjetas extraídas por Python. | Una solicitud de préstamo activa Credit aunque mencione deudas; las capas comparten el valor `card`. |
| Seis pruebas funcionales Angular y dos de layout fallaban. | Se corrigieron los avisos sobre cobertura de Gmail, salida del consentimiento, navegación móvil y desbordamiento. Se actualizaron expectativas obsoletas del menú, encabezados, selectores, contadores y estado vacío para comprobar la UI vigente. |
| QA de API usaba registro/login retirados, el mock legal no satisfacía el prerender y el navegador público usaba otro color. | QA arranca una sesión local vigente, ejercita las tres capas y valida la paleta actual. El mock de publicación preserva guardas, backup, restauración y el orden index-al-final. |

## Pruebas y dependencias

| Comando | Resultado |
|---|---|
| `python -B -m unittest discover -t . -s agent_service` | 42 pruebas. Incluye un modelo inyectado que escoge un enlace distinto al primero, observa el siguiente DOM, se recupera de un 404 y explora otra página. Comprueba renderizado dinámico, iframe, separación de campos, límite global y reutilización del navegador, desafío, rechazo de POST y URL arbitrarias. |
| `mvn -B -o verify` en `backend` | 164 aprobadas, 0 fallidas. Se usó JDK 25 con `release 21`, H2 de prueba y empaquetado del JAR. |
| `npm test -- --watch=false --browsers=ChromeHeadless` en `frontend` | 75 aprobadas, 0 fallidas. Incluye vistas de 390, 768, 1024 y 1440 px y el flujo público de acceso. |
| `npm run build` y `qa:prerender`, `qa:seo`, `qa:public`, `qa:browser`, `qa:domain`, `qa:legal`, `qa:brand` | Build sin advertencias Angular, 458,27 kB iniciales frente al umbral de 500 kB. Validaciones públicas aprobadas. |
| `powershell.exe -NoProfile -File frontend/scripts/tests/legal-deployment.tests.ps1` | Aprobada con AWS simulado. Incluye rechazo de borradores, vista previa, orden de publicación, integridad de backup y rollback. |
| `powershell.exe -NoProfile -File frontend/scripts/qa-local-api.ps1` o `python -B frontend/scripts/test-credit-integration.py` | Aprobada. Angular compilado → Spring autenticado → FastAPI → Chromium. Productos de refinanciación y tarjeta, cobertura e inspección de formulario GET sin POST de ejecución. Java también guardó y leyó un movimiento y el dashboard en H2 desechable. |
| `npm audit --json`, `npm audit --omit=dev --json`, consulta a npm de versiones Angular 19 y dependencias señaladas | 65 entradas en el árbol completo (2 críticas, 25 altas, 36 moderadas y 2 bajas). 7 de runtime npm (4 altas, 3 moderadas, 0 críticas). La actualización dentro de Angular 19 no cambió el lock. El último Angular 19 registrado sigue afectado; npm propone una actualización mayor. Las críticas de árbol completo se vinculan a `cross-spawn` y `websocket-driver` y las versiones fuera del rango afectado no entran en sus líneas actuales de compatibilidad. |

La revisión de dependencias deja abiertas las actualizaciones: validar Angular y devkit coordinados, actualizar Runtime Java vía BOM y revisar los hallazgos OSV de Maven/Python de la auditoría inicial. Java y Python conservan sus versiones, por lo que los avisos anteriores no se consideran resueltos. El prerender actual usa Chromium estático, no Angular SSR de cuentas, lo que reduce la aplicabilidad de avisos de transfer cache, sin cerrar otros avisos de Angular.

## Despliegue manual

1. En CI/staging, instalar las dependencias de `agent_service/requirements.txt` y Chromium con `python -m playwright install --with-deps chromium`. Preparar Node compatible con el lockfile y Java 21. Ejecutar las tres suites, compilar frontend/backend y ejecutar la prueba entre capas.
2. Verificar Chromium en staging bajo el usuario real del servicio, con sandbox operativo, egress restringido y acceso solo a la API interna por la red prevista. Revisar los presupuestos en [Browser Engine](docs/CREDIT_AUTONOMOUS_BROWSER.md) y comprobar métricas de latencia, páginas, memoria y fallos antes de aumentar procesos. Mantener secretos fuera del repositorio.
3. Coordinar Python y Java antes de publicar Angular para disponer del contrato de cobertura y `card`. Aplicar el [runbook](docs/OPERACION.md) con verificación de health y smoke tras reiniciar cada servicio. Conservar los chunks anteriores, publicar el index al final e invalidar CDN según el proceso existente. Mantener artefactos y backup para rollback. Esta fase no se desplegó.

## Límites y pendientes

- El entorno local no tenía una clave OpenAI configurada. La prueba acredita que decisiones externas al flujo y sus observaciones eligen acciones distintas del navegador; las decisiones del proveedor real se probarán en staging con un sitio sintético y una credencial autorizada. No se consultaron portales financieros reales ni se enviaron datos personales.
- En Windows, el Chromium con sandbox no completó la prueba local. Los fixtures usan un transporte sintético inyectado y Chromium sin sandbox. El motor rechaza esa opción con el transporte real y la configuración productiva mantiene sandbox. Se requiere verificar Linux, políticas de egress, recursos de host y Docker antes de promover.
- Frame de terceros, redirecciones, query strings, clics SPA, portales con APIs externas o formularios complejos pueden quedar incompletos por política o tiempo. El detector de CAPTCHA/OTP usa señales públicas y requiere cobertura adicional. El texto público es no confiable y la redacción es preventiva.
- Los trabajos siguen en RAM. Faltan cola durable, reanudación tras reinicios, canal delegado y autorizado, consentimiento por acción, ledger idempotente, recibo verificable y conciliación. PostgreSQL real, producción, Google/Gmail y un proveedor financiero real quedaron fuera de las pruebas de esta fase.
