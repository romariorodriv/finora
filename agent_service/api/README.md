# API de cuenta

Un proceso FastAPI. Entrada: `main.py:create_app`. El flujo de autenticación
permanece en `accounts.py`, `security.py`, `config.py`; PostgreSQL en
`database.py`. La privacidad y feedback quedan en `privacy.py`.

Instalar `python -m pip install -r agent_service/requirements.txt` y configurar
`DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `GOOGLE_LOGIN_REDIRECT_URI`, `FRONTEND_BASE_URL`,
`TOKEN_ENCRYPTION_KEY`. No utilizar secretos de producción en pruebas.

```bash
python -m agent_service.api.preflight
python -m unittest agent_service.api.test_api -v
python -m uvicorn agent_service.api.main:create_app --factory --host 127.0.0.1 --port 8080 --no-access-log
```

El preflight es de solo lectura; la API no aplica migraciones. El backend
requiere el esquema de cuenta/privacidad existente.
