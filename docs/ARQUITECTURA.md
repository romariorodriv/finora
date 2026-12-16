# Arquitectura de Sarela
Angular (S3/CloudFront) → Nginx → FastAPI pública (8080) → PostgreSQL.
El worker Python (8001) reclama tareas durables mediante la API interna y ejecuta Credit con OpenAI y Playwright. Ambos procesos comparten código Python, no un backend Java. PostgreSQL conserva sesiones, tareas, resultados, consentimientos y registros históricos.
No existe chat Brain activo. Credit se inicia desde su módulo y Mis trabajos consulta resultados. Las solicitudes reales requieren una integración revisada y autorización explícita; el descubrimiento público no acredita aprobación.
Las migraciones históricas permanecen en backend/sql. No reinicializar datos existentes.
