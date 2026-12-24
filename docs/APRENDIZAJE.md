# Reconstrucción paso a paso

1. Base limpia: confirmar acceso Google y sesión, revisar `api/main.py`.
2. Descubrimiento: buscar páginas públicas citadas, sin entidades en duro.
   Probar un objetivo real con el comando indicado en README. Las citas son
   candidatas, no evidencia de acceso ni de identidad de la entidad.
3. Navegación: abrir una URL pública y observar texto, enlaces y campos, con
   límites y protecciones de destino. Probar con fixtures y con una página real.
4. Interpretación: ejecutar `python -m agent_service.credit.flow URL 3000 12`.
   Clasificar la pantalla y seguir solo enlaces observados, con máximo tres páginas.
   Verificar los campos y el destino; no recoger datos personales todavía.
5. Identificación de datos faltantes: repetir el flujo con `--available email`
   para simular el perfil. Revisar `requirements`; no recoger datos reales
   ni asumir que un campo es obligatorio o autorizado.
6. Rellenado local: ejecutar `python -m agent_service.credit.form all` con
   páginas sintéticas y datos ficticios. Comprobar valores y detenerse ante
   cambios de DOM; mantener cerrado el camino de envío real.
7. Integración del recorrido: `python -m agent_service.credit.flow demo 3000 12`
   (páginas sintéticas, pausa y rellenado); después `flow discover 3000 12`
   para búsqueda real, ranking local sin otra llamada a IA y lectura de un
   lote revisado de hasta seis candidatos. Confirmar con `s` o elegir un número.
   Verificar descarte de PDF, intento de siguiente candidato ante un 403,
   una sola búsqueda y límites agregados de seis páginas y cuatro decisiones,
   sin rellenado ni envío real. Las supuestas solicitudes sin evidencia suficiente
   se descartan localmente y el lote continúa (sin pedir otra decisión).
8. Rellenado público controlado: ejecutar `flow URL 3000 12 --fill-test`.
   Revisar el destino y confirmar con `demo`. Mantener los mismos elementos,
   desconectar la red y probar solo datos ficticios sin pulsar enviar ni
   marcar casillas. Revisar campos verificados y errores. No superar
   CAPTCHA/403. Datos reales y envío explícitamente autorizado quedan
   pendientes hasta validar el aislamiento, privacidad y destino.
9. Integración con la aplicación: un flujo de Credit simple; persistencia solo cuando haga falta.

Validar cada etapa antes de ampliar el código. No se necesita una base nueva.
