# Arquitectura mínima

Angular (S3/CloudFront) -> FastAPI (AWS) -> PostgreSQL finora.
FastAPI gestiona acceso OAuth de Google, sesión, cuenta, privacidad y feedback.
No hay proceso de agente independiente de momento. El módulo de descubrimiento
se ejecuta por consola, no desde la API web. Sin servicios nuevos,
colas, memoria, conectores, ni nuevas tablas.

La interfaz se conserva. Credit muestra un estado de reconstrucción, sin
realizar búsquedas ni recoger datos personales. Los módulos de finanzas y Gmail
no activos siguen deshabilitados.

Siguiente paso: validar el descubrimiento por consola; posteriormente, un
módulo independiente de navegación pública. No se integra hasta que funcione.
