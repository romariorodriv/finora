# Arquitectura mínima

Angular (S3/CloudFront) -> FastAPI (AWS) -> PostgreSQL finora.
FastAPI gestiona acceso OAuth de Google, sesión, cuenta, privacidad y feedback.
No hay proceso de agente independiente de momento. Descubrimiento,
navegación de diagnóstico e interpretación limitada se ejecutan por consola,
no desde la API web. Ver [módulos de Credit](../agent_service/credit/README.md).
Sin servicios nuevos,
colas, memoria, conectores, ni nuevas tablas.

La interfaz se conserva. Credit muestra un estado de reconstrucción, sin
realizar búsquedas ni recoger datos personales. Los módulos de finanzas y Gmail
no activos siguen deshabilitados.

Siguiente paso: validar las decisiones reales a partir de una página pública
confiable; el flujo no rellena formularios. No se integra hasta que funcione y
exista aislamiento de red.
