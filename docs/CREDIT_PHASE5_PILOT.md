# Sarela Credit — piloto fase 5
Base: feature/sarela-credit-agent-v1. No fusionar a main ni desplegar sin revisión.
## Flujo
Monto y plazo → perfil declarado → investigación pública → autorización de almacenamiento → simulación y resumen → historial y feedback.
El perfil permanece en Angular hasta finalizar; Java lo guarda junto al resultado tras autorización. Python calcula una cuota ilustrativa con TEA supuesta de 25%, no usa el perfil en Playwright ni en OpenAI. No consulta centrales ni determina aprobación. La clasificación de evidencia no combina requisitos de productos distintos.
## Preparación
Aplicar backend/sql/V2_7__credit_pilot.sql en PostgreSQL de staging tras respaldo. Validar esquema, eliminación de cuenta, aislamiento de usuarios, autenticación, recuperación ante errores y disponibilidad de portales. Ejecutar mvn clean verify, npm ci y build de frontend, y python -m unittest agent_service.test_workflow agent_service.test_engine agent_service.test_credit_phase5.
## Sesión de 20 usuarios
Invitar voluntarios que realmente buscan crédito. Explicar que es investigación pública y simulación, no intermediación ni evaluación bancaria. Medir búsquedas completas, utilidad 1-5, información incorrecta y resultados declarados después de 3 y 7 días. Evitar DNI, credenciales y datos bancarios en comentarios. La oferta declarada por el usuario no es una oferta verificada.
## Alcance pendiente
Catálogo de cinco portales de V1; no se añaden proveedores sin revisión. Conversación guiada, no chat libre con LLM. No hay motor de elegibilidad individual de prestamistas; los requisitos publicados no están estructurados por producto. Historial de resultados finalizados, no recuperación de tareas en ejecución. No hay dashboard agregado de administrador ni recontacto automático. Revisar retención, cifrado en reposo, límites, logs y aislamiento antes del piloto con datos reales.
