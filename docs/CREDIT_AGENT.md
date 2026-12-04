# Sarela Credit Agent — piloto de descubrimiento
Angular → Spring Boot autenticado → FastAPI privado → Playwright.
Ejecutar localmente con SARELA_AGENT_INTERNAL_KEY y docker compose -f docker-compose.yml -f docker-compose.agents.yml up --build.
No usar datos reales: solo visita páginas públicas, no llena formularios ni consulta ofertas. No hay LLM todavía. No persiste datos. Antes de habilitar consultas reales: validar permisos, formularios, efectos de envío, privacidad, aislamiento, límites de concurrencia y pruebas de seguridad.
Pruebas pendientes: sesión, consentimiento, DNI, worker deshabilitado, clave interna, timeout, cuatro portales, responsive, regresión Gmail y OAuth.
