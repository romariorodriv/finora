# Arquitectura mínima

Angular (S3/CloudFront) -> FastAPI (AWS) -> PostgreSQL finora.
FastAPI gestiona acceso OAuth de Google, sesión, cuenta, privacidad y feedback.
No hay proceso de agente independiente de momento. Descubrimiento y
navegación de diagnóstico se ejecutan por consola, no desde la API web. Sin servicios nuevos,
colas, memoria, conectores, ni nuevas tablas.

La interfaz se conserva. Credit muestra un estado de reconstrucción, sin
realizar búsquedas ni recoger datos personales. Los módulos de finanzas y Gmail
no activos siguen deshabilitados.

Siguiente paso: validar el navegador de diagnóstico con URLs previamente
descubiertas. No se integra hasta que funcione y exista aislamiento de red.
