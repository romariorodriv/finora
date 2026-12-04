# Sarela Credit Agent — piloto de descubrimiento
Angular → Spring Boot autenticado → FastAPI privado → Playwright.

## Catálogo inicial
Prestamype, Merite, Solventa, Scotiabank y Wandoo. Las URLs se mantienen en credit.py, sin parámetros publicitarios. Sustituyen temporalmente el catálogo anterior para esta prueba.

## Diagnóstico local
Instalar pip install -r agent_service/requirements.txt y python -m playwright install chromium.
Configurar SARELA_AGENT_INTERNAL_KEY con una clave local de prueba.
Opcional (CMD Windows): set SARELA_AGENT_VISIBLE=1 para observar Chromium. Por defecto es invisible.
Arrancar python -m uvicorn agent_service.main:app --host 127.0.0.1 --port 8001.

Consultar POST /internal/v1/credit/search con datos ficticios y la clave interna.
La respuesta incluye código HTTP, URL final sin query, título, campos públicos visibles (incluidos iframes accesibles) y errores categorizados.
Los campos detectados son candidatos, no un formulario de préstamo confirmado. No se leen valores, no se rellenan campos ni se envían solicitudes. No hay LLM todavía.
La inspección es paralela, con límites de tiempo para mantener compatibilidad con el timeout del backend. El modo visible es solo para desarrollo local.

## Pendientes
Validar acceso y permisos de cada entidad, identificar formularios de crédito, revisar requisitos y efectos de envío, proteger datos personales, limitar concurrencia global y ejecutar pruebas de seguridad, integración y regresión Gmail/OAuth.
No desplegar como buscador de ofertas reales.
