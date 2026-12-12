# Hito 6 · Dashboard general

El área autenticada abre con un saludo a partir de la sesión, un campo para delegar objetivos, accesos directos a Credit y Debt y las tres tareas más recientes. La interfaz usa la tipografía del proyecto y conserva el resumen financiero debajo de la actividad en Inicio. No se cambió la landing, el sitemap ni las páginas legales.

## Capturas de la aplicación

Capturas de Playwright del build aislado sin los cambios locales previos de Credit. QA Credit es una cuenta de prueba. Las tareas de las capturas proceden del backend real con proveedores sintéticos. Sus resultados no son ofertas.

| Vista | Escritorio | Móvil |
|---|---|---|
| Inicio | [Chromium](docs/hito6/dashboard.png) | [WebKit](docs/hito6/dashboard-mobile.png) |
| Investigación recuperada | [Chromium](docs/hito6/dashboard-chat.png) | [WebKit](docs/hito6/dashboard-mobile-chat.png) |

## Navegación y decisiones

- Se conserva WorkspaceComponent y su navegación por vistas. El router de administración sigue protegido. La barra lateral incluye Nuevo chat, Inicio, Actividad, los dos especialistas, Mis finanzas, Configuración, comentarios, historial y perfil. En móvil se usa la barra inferior, el catálogo de agentes y un desplegable de conversaciones.
- El selector de objetivos anterior decidía en Angular con expresiones regulares. Ahora el texto va a Brain. Las dos tarjetas iniciales abren directamente los formularios del especialista correspondiente. Ninguna de ellas inicia una tarea por sí sola.
- Se activó otherProductsEnabled para que el usuario pueda consultar Mis finanzas y sus movimientos. La bandera de Gmail permanece desactivada por defecto. Se mantiene la conexión cuando se habilita el despliegue de Gmail. No se realizaron operaciones de Google en cuentas reales.
- El historial paginado reside en PostgreSQL. El navegador recuerda el UUID de la conversación seleccionada por cuenta y pestaña. Abrir un chat después de cerrar sesión recupera sus turnos y consulta los trabajos enlazados. La vista privada aplica noindex y nofollow mientras está montada.
- El centro Actividad filtra por agente y estado. Las tarjetas distinguen estado operativo y resultado parcial. Solo se presenta una etapa que figure en activity. La barra requiere un valor positivo real durante RUNNING. La cola actual suele informar solo la finalización.
- Las tarjetas se consultan por ID sin duplicar peticiones simultáneas. Se refrescan las tareas en cola y en ejecución cada tres segundos con espera mayor si hay errores. Se pausa el tráfico de polling con la pestaña oculta y se vuelven a cargar tarjetas al regresar. Al eliminar el workspace se cancelan peticiones y temporizadores.
- Continuar y cancelar utilizan el chat con selección explícita. Cancelar desde una tarjeta pide confirmación. Brain vuelve a verificar dueño y estado. El detalle de un resultado Credit se abre en el componente existente. El resumen de Debt usa el saldo y la respuesta del especialista.

## Pruebas y resultados

Se usó git checkout-index para materializar la entrega bajo frontend/.angular/h6, de modo que los dos archivos locales modificados de Credit no participaran en las pruebas finales. Se utilizó el JAR verificado del Hito 5, JDK 25 con destino 21 y proveedores web y de modelo simulados.

| Validación | Resultado |
|---|---|
| Java, mvn -B -o verify | 182 aprobadas |
| Python, python -B -m unittest discover -t . -s agent_service | 68 aprobadas |
| PostgreSQL 16.16 con validate | 18 aprobadas, subconjunto de Java |
| Angular, npm test -- --watch=false --browsers=ChromeHeadless | 81 aprobadas, incluidas seis nuevas |
| npm run build | Compilación y prerender aprobados |
| npm run qa con sufijos domain, legal, brand, seo, prerender, public, browser | Siete verificaciones aprobadas |
| test-credit-integration.py y --webkit | Chromium y WebKit móvil aprobados |
| test-credit-integration.py --memory-postgres | Reinicio, aislamiento, cambio vinculado y Debt aprobados |

El primer recorrido de Angular detectó la pérdida del acceso directo a Credit. Se corrigió el comportamiento de las tarjetas conservando la prueba. Los recorridos de navegador comprueban inicio, envío, recarga sin segundo POST, resultado real, apertura del especialista, seguimiento y navegación a 360, 390, 768, 1024 y 1440 píxeles. El escenario previo del especialista sigue ejecutándose por su propio formulario. Se conserva la cobertura previa de sesión, navegación móvil, administración, Gmail y movimientos.

## Límites y siguientes pasos

Las pruebas usan sesiones sintéticas, sin OAuth de producción, sin consumo intencional de tokens reales ni trámites bancarios. WebKit emula un iPhone. Falta probar teclado virtual en dispositivos físicos, sesiones reales de Google y Gmail, despliegue de staging, capacidad con muchos historiales, latencia, coste real y recuperación en infraestructura de producción. El estado operativo y la fecha se actualizan con polling, no se ofrece una estimación de tiempo restante. El usuario debe elegir una coincidencia ante resultados ambiguos.

Ver [guía de desarrollo](GUIA_DESARROLLADOR_SARELA.md), [reporte de Brain](REPORTE_HITO_5_SARELA_BRAIN.md) y [despliegue y rollback](DESPLIEGUE_SARELA_H5_H6.md). Sin Hito 7 ni publicación.
