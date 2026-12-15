# Sarela

Plataforma financiera personal: movimientos, Gmail opcional y agentes especializados.

## Repositorio
- `frontend/`: Angular, dashboard, movimientos, Gmail, administración, landing/SEO y espacio de agentes.
- `backend/`: Spring Boot, autenticación Google, datos financieros, Gmail, permisos, API privada hacia agentes.
- `agent_service/`: FastAPI, motor compartido y especialista Credit.
- `backend/sql/`: migraciones y verificaciones de esquema. No eliminar aunque sean antiguas.
- `docs/`: documentación técnica vigente.

## Desarrollo
JDK 21, Maven, Node 20/22 compatible con Angular 19, Python 3.10+ y Chromium de Playwright. Configurar variables privadas; ver ejemplos y [operación](docs/OPERACION.md).
```bash
cd backend
mvn spring-boot:run -Dspring-boot.run.profiles=local
```
En otra terminal, desde la raíz:
```bash
python -m pip install -r agent_service/requirements.txt
python -m playwright install chromium
python -m uvicorn agent_service.main:app --host 127.0.0.1 --port 8001
```
En otra terminal:
```bash
cd frontend
npm ci
npm start
```
Frontend localhost:4200; Spring localhost:8080/api/v1; FastAPI privado localhost:8001.
Docker local opcional: `docker compose -f docker-compose.yml -f docker-compose.agents.yml up --build`. Angular se ejecuta por separado.

## Validación
Desde la raíz: `python -m unittest agent_service.test_workflow agent_service.test_engine`; en backend: `mvn clean verify`; en frontend: `npm run build`, `npm test -- --watch=false --browsers=ChromeHeadless` y scripts qa definidos en package.json.
## Documentación
- [Arquitectura](docs/ARQUITECTURA.md)
- [API](docs/API.md)
- [Agentes](docs/AGENTES.md)
- [Operación y despliegue](docs/OPERACION.md)
- [Seguridad, Gmail y administración](docs/SEGURIDAD.md)

La documentación describe el código, no certifica el estado de producción. El piloto de crédito no verifica elegibilidad ni ofertas personalizadas.

- [Ruta de aprendizaje](docs/APRENDIZAJE.md)
- [Marcha blanca](docs/MARCHA_BLANCA.md)

## Hoja de ruta de Sarela

La entrega H5 a H8.1 amplía Brain, limita el acceso público a Credit y prueba solicitudes locales con consentimiento. Consulta [estado y límites](REPORTE_HITO_8_1_ACTION_ENGINE.md) y [operación](DESPLIEGUE_SARELA_H5_H8_1.md). Antes de habilitar canales reales quedan la evaluación de seguridad, revisión legal y aprobación de cada proveedor. H8.2 incorporará recuperación de respuestas verificables. La investigación comercial con 1,000 personas queda pendiente.

## Estabilización 8.1.1 · entrega local

La [entrega de estabilización](REPORTE_HITO_8_1_1_ESTABILIZACION.md) incluye contexto persistente, consultas fundamentadas y recuperación tras reintentos. Aplicar V2_17 después de V2_16 en una base autorizada antes de iniciar esta revisión con JPA validate. Mantener SARELA_INTERNAL_DEBT=false y SARELA_ACTION_MODE=DISABLED. La simulación con receptor local es exclusiva de QA.

- [Diagnóstico y límites de atribución](DIAGNOSTICO_HITO_8_1_1.md)
- [Resultados, criterios y capturas](RESULTADOS_QA_HITO_8_1_1.md)
- [Guía de auditoría y evaluación presupuestada](GUIA_AUDITORIA_HITO_8_1_1.md)
- [Despliegue, diagnóstico y recuperación](DESPLIEGUE_HITO_8_1_1.md)

La evaluación del modelo real y la auditoría independiente de producción siguen pendientes.
