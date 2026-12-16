# Sarela

Plataforma de agentes financieros especializados. El producto activo es Sarela Credit: objetivo estructurado, investigación y seguimiento de trabajos.

## Repositorio
- `frontend/`: Angular, dashboard, movimientos, Gmail, administración, landing/SEO y espacio de agentes.
- `agent_service/api/`: API pública FastAPI, autenticación Google, permisos y cola persistente.
- `agent_service/`: FastAPI, motor compartido y especialista Credit.
- `backend/sql/`: migraciones y verificaciones de esquema. No eliminar aunque sean antiguas.
- `docs/`: documentación técnica vigente.

## Desarrollo
Node 20/22 compatible con Angular 19, Python 3.10+ y Chromium de Playwright. Configurar variables privadas; ver ejemplos y [operación](docs/OPERACION.md).
```bash
python -m pip install -r agent_service/requirements.txt -r agent_service/api/requirements.txt
# Configurar PostgreSQL y variables según agent_service/api/README.md
python -m uvicorn agent_service.api.main:create_app --factory --host 127.0.0.1 --port 8080 --no-access-log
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
Frontend localhost:4200; FastAPI localhost:8080/api/v1; FastAPI privado localhost:8001.
El esquema PostgreSQL debe existir antes de iniciar la API. Las migraciones históricas se conservan en backend/sql.

## Validación
Desde la raíz: `python -m unittest agent_service.test_workflow agent_service.test_engine`; API: `python -m unittest agent_service.api.test_api agent_service.api.test_queue agent_service.api.test_applications`; en frontend: `npm run build`, `npm test -- --watch=false --browsers=ChromeHeadless` y scripts qa definidos en package.json.
## Documentación
- [Arquitectura](docs/ARQUITECTURA.md)
- [API](docs/API.md)
- [Agentes](docs/AGENTES.md)
- [Operación y despliegue](docs/OPERACION.md)
- [Seguridad, Gmail y administración](docs/SEGURIDAD.md)

La documentación describe el código, no certifica el estado de producción. El piloto de crédito no verifica elegibilidad ni ofertas personalizadas.

- [Ruta de aprendizaje](docs/APRENDIZAJE.md)
- [Marcha blanca](docs/MARCHA_BLANCA.md)

## Dirección del producto

El usuario abre Sarela Credit, indica monto, plazo y destino; la interfaz crea una tarea directamente con `POST /api/v1/agents/credit/jobs`. Mis trabajos recupera las tareas del usuario desde `GET /api/v1/agents/tasks`. No hay chat ni orquestador conversacional.

El motor de investigación, navegación pública, cola durable, controles de consentimiento y seguimiento se conservan. Las postulaciones reales y la recuperación automatizada de respuestas aún no están habilitadas. La simulación local es exclusivamente de QA. Las migraciones históricas se conservan; esta revisión no elimina datos en producción. Los módulos anteriores de finanzas/Gmail quedan fuera de la navegación de este producto.
