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

Credit: véase [guía de Credit](../credit/README.md#puntos-9-y-10-autorización-envío-de-prueba-e-integración-local).
`SARELA_CREDIT_SEARCH=1` habilita la búsqueda autenticada con `OPENAI_API_KEY`.
`SARELA_CREDIT_LOCAL_RESEARCH=1` habilita las pruebas del navegador solo con
cookies locales y la API ligada a loopback. No usar ese ajuste en producción.
No se crea ninguna tabla ni se activa el envío real.
