import os
import secrets
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from .credit import discover

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

class Request(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    dni: str | None = Field(default=None, pattern=r"^[0-9]{8}$")
    consent: bool

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/internal/v1/credit/search")
async def search(body: Request, x_sarela_agent_key: str = Header(default="")):
    key = os.getenv("SARELA_AGENT_INTERNAL_KEY", "")
    if not key or not secrets.compare_digest(key, x_sarela_agent_key):
        raise HTTPException(401, "Unauthorized")
    if not body.consent:
        raise HTTPException(400, "Consent required")
    # Personal data is deliberately not forwarded during discovery.
    return await discover()
