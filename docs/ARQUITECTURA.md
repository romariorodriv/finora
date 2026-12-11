# Arquitectura de Sarela
```mermaid
flowchart LR
 A[Angular] --> B[Spring Boot]
 B --> D[(PostgreSQL)]
 B --> G[Google OAuth y Gmail API]
 B --> P[FastAPI privado]
 P --> E[Agent Engine]
 E --> C[Credit]
 E --> T[Debt]
 C --> W[Browser Engine compartido]
 W --> X[Playwright y HTTPS fijado]
 W --> L
 E --> L[OpenAI opcional]
```
## Capas
- Frontend: app.component mantiene la portada y la sesión. WorkspaceComponent carga bajo demanda y administra la experiencia privada. Dashboard financiero y movimientos son funcionalidades existentes.
- Middle: Spring Boot organiza auth, transaction, dashboard, gmail, importer, admin, privacy, feedback y agents. Assistant es un endpoint de analítica determinista existente; no es el orquestador LLM. Planning conserva entidades y datos históricos utilizados por esquema y eliminación de cuentas.
- Agentes: runtime registra Credit y Debt; core contiene Agent, Orchestrator, TaskManager, ToolRegistry, LLM y guardrails. El especialista contiene descubrimiento, clasificación y resumen. FastAPI escucha en interfaz privada.
- Investigación: el plan de Credit selecciona semillas desde búsqueda pública. El motor compartido observa y navega con acciones limitadas, y Credit añade significado financiero, evidencia y estados. Spring transmite el contrato JSON y Angular presenta una conversación con cobertura desplegable.
- Datos: PostgreSQL en producción, H2 local; jobs de agentes en RAM, no persistentes. Gmail tiene su propia cola persistente. No confundir ambos.
- Infraestructura vigente: frontend estático S3/CloudFront; Spring y FastAPI en Lightsail mediante systemd. Redis, workers distribuidos y scheduler de agentes son propuestas futuras, no servicios actuales.
## Principios
Autenticación y propiedad en Spring; clave interna y propietario en FastAPI; datos financieros y Gmail permanecen en backend. Herramientas de agente explícitas, límites de tiempo y pasos, sin envíos de solicitudes crediticias. No se habilitan agentes futuros hasta disponer de implementación real.
