# Arquitectura mínima

Angular (S3/CloudFront) -> FastAPI (AWS) -> PostgreSQL finora.
FastAPI gestiona acceso OAuth de Google, sesión, cuenta, privacidad y feedback.
No hay proceso de agente independiente de momento. Sin servicios nuevos,
colas, memoria, conectores, ni nuevas tablas.

La interfaz se conserva. Credit muestra un estado de reconstrucción, sin
realizar búsquedas ni recoger datos personales. Los módulos de finanzas y Gmail
no activos siguen deshabilitados.

Siguiente paso: un módulo de navegación pública, testable por separado sin
llamadas a un modelo. No se integra hasta que funcione.
