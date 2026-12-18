# Reconstrucción paso a paso

1. Base limpia: confirmar acceso Google y sesión, revisar `api/main.py`.
2. Navegación: abrir una URL pública y observar texto, enlaces y campos, con
   límites y protecciones de destino. Probar con fixtures y con una página real.
3. Descubrimiento: búsqueda que entrega URLs verificables. No listas fijas.
4. Interpretación: distinguir consulta, simulador y solicitud; recoger solo
   datos indispensables después de confirmar el destino.
5. Ejecución: prueba controlada y consulta explícitamente autorizada en un
   canal permitido. No superar CAPTCHA/403 ni afirmar aprobaciones no recibidas.
6. Integración: un flujo de Credit simple; persistencia solo cuando haga falta.

Validar cada etapa antes de ampliar el código. No se necesita una base nueva.
