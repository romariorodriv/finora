"""Internal worker HTTP contract (same paths and header as Spring)."""
import os
import secrets
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from .queue import CreditQueue


class Claim(BaseModel):
    worker: UUID
    agents: list[str] = Field(min_length=1,max_length=32)


class Work(BaseModel):
    worker: UUID


class Heartbeat(Work):
    activity: dict | None = None


class Research(Work):
    writeId: UUID
    revision: int = Field(ge=0)
    state: dict


class Complete(Heartbeat):
    outcome: Literal["SUCCEEDED","WAITING_FOR_USER","FAILED","RETRY"]
    result: dict | None = None
    errorCode: str | None = Field(default=None,pattern=r"^[A-Z][A-Z0-9_]{0,39}$")


def router(db, queue=None):
    queue = queue if queue is not None else CreditQueue(db)

    def authorize(x_sarela_task_key: str = Header(default="")):
        expected = os.environ.get("SARELA_TASK_WORKER_KEY","")
        if not expected.strip() or not secrets.compare_digest(expected.encode(),x_sarela_task_key.encode()):
            raise HTTPException(401,"TASK_WORKER_AUTH_REQUIRED")

    routes = APIRouter(prefix="/internal/v1/agent-tasks",dependencies=[Depends(authorize)])

    @routes.post("/claim")
    def claim(body: Claim):
        result = queue.claim(body.worker,body.agents)
        return result if result else Response(status_code=204)

    @routes.post("/{task}/runs/{run}/heartbeat",status_code=204)
    def heartbeat(task: UUID,run: UUID,body: Heartbeat):
        queue.heartbeat(task,run,body.worker,body.activity)
        return Response(status_code=204)

    @routes.post("/{task}/runs/{run}/research",status_code=204)
    def research(task: UUID,run: UUID,body: Research):
        queue.research(task,run,body.worker,body.writeId,body.revision,body.state)
        return Response(status_code=204)

    @routes.post("/{task}/runs/{run}/context")
    def context(task: UUID,run: UUID,body: Work):
        return queue.context(task,run,body.worker)

    @routes.post("/{task}/runs/{run}/complete",status_code=204)
    def complete(task: UUID,run: UUID,body: Complete):
        queue.complete(task,run,body.worker,body.model_dump(exclude={"worker"}))
        return Response(status_code=204)

    @routes.post("/{task}/runs/{run}/intent")
    def intent(task: UUID,run: UUID,body: Work):
        # The old simulation protocol must never authorize a live submission.
        raise HTTPException(409,"APPLICATION_INTENT_DISABLED")

    return routes
