"""Poll Spring's durable task queue and execute leased specialists in FastAPI."""
import asyncio
import json
import logging
import os
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from .budget import integer_env
from .checkpoints import DurableResearch
from .research import ResearchPersistenceError
from .tasks import investigate

logger = logging.getLogger(__name__)


class LeaseLost(ResearchPersistenceError):
    pass


class QueueUnavailable(Exception):
    pass


class InvalidResearchState(ResearchPersistenceError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class QueueClient:
    def __init__(self, origin, key):
        parts = urlsplit(origin)
        if (not parts.hostname or parts.username is not None or parts.password is not None
                or parts.path not in {"", "/"} or parts.query or parts.fragment
                or not (parts.scheme == "https" or
                        (parts.scheme == "http" and parts.hostname in {"127.0.0.1", "::1", "localhost"}))):
            raise ValueError("Invalid backend origin for the task worker")
        self.base = origin.rstrip("/") + "/internal/v1/agent-tasks"
        self.key = key

    def _post(self, path, body):
        request = Request(self.base + path, data=json.dumps(body, allow_nan=False).encode(),
                          headers={"Content-Type": "application/json", "X-Sarela-Task-Key": self.key})
        try:
            with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=3) as reply:
                if reply.status == 204:
                    return None
                data = reply.read(2_000_001)
                if len(data) > 2_000_000:
                    raise QueueUnavailable
                return json.loads(data)
        except HTTPError as exc:
            if exc.code == 409:
                raise LeaseLost from None
            if exc.code == 400 and path.endswith("/research"):
                raise InvalidResearchState from None
            raise QueueUnavailable from None
        except (URLError, OSError, ValueError):
            raise QueueUnavailable from None

    async def post(self, path, body):
        try:
            return await asyncio.wait_for(asyncio.to_thread(self._post, path, body), timeout=4)
        except TimeoutError:
            raise QueueUnavailable from None


async def execute_lease(client, registry, worker, lease):
    started = monotonic()
    route = f"/{lease['taskId']}/runs/{lease['runId']}"
    seconds = lease["leaseSeconds"]
    objective = lease["objective"]
    activity = {}

    def report(name, status):
        name = str(name)[:100]
        if len(activity) < 48 or name in activity:
            activity[name] = str(status)[:40]

    async def renew():
        started = monotonic()
        await client.post(route + "/heartbeat", {"worker": worker, "activity": dict(activity)})
        return started + seconds

    # A replayed claim may be about to expire. Confirm it before starting tools.
    try:
        deadline = await renew()
    except (LeaseLost, QueueUnavailable):
        return

    async def maintain():
        nonlocal deadline
        delay = seconds / 3
        while True:
            await asyncio.sleep(min(delay, max(0, deadline - monotonic())))
            if monotonic() >= deadline:
                return
            try:
                async with asyncio.timeout(max(0, deadline - monotonic())):
                    deadline = await renew()
                delay = seconds / 3
            except QueueUnavailable:
                delay = 0.5
            except (LeaseLost, TimeoutError):
                return

    async def run():
        try:
            if lease["agent"] == "application":
                from .actions import execute
                try:
                    result = await execute(objective, lambda: client.post(route + "/intent", {"worker": worker}))
                except Exception as exc:
                    logger.warning("Application interrupted: %s", type(exc).__name__)
                    # Spring knows whether intent was committed. Never retry this operation.
                    result = {"state": "FAILED"}
                report("action_ms", round((monotonic() - started) * 1000))
                return {"outcome": "SUCCEEDED" if result["state"] == "SUBMITTED" else "FAILED",
                        "result": result}
            research = None
            memory = None
            if lease["agent"] == "credit":
                research = DurableResearch(lease, save_research, started)
                await research.save(research.checkpoint)
                context_started = monotonic()
                try:
                    memory = await client.post(route + "/context", {"worker": worker}) or {}
                    memory["recovery_ms"] = round((monotonic() - context_started) * 1000)
                except QueueUnavailable:
                    logger.info("Task memory context unavailable")
            result = await investigate(registry.get(lease["agent"]), objective, report, research, memory)
            if research:
                research.ensure_writable()
        except LeaseLost:
            return None
        except InvalidResearchState:
            return {"outcome": "FAILED", "errorCode": "INVALID_RESEARCH_STATE"}
        except ResearchPersistenceError:
            return {"outcome": "RETRY", "errorCode": "CHECKPOINT_UNAVAILABLE"}
        except TimeoutError:
            return {"outcome": "RETRY", "errorCode": "INVESTIGATION_TIMEOUT"}
        except Exception:
            logger.warning("Task specialist failed")
            return {"outcome": "RETRY", "errorCode": "SPECIALIST_ERROR"}
        if result.get("mode") == "busy" or result.get("completion") == "SERVICE_UNAVAILABLE":
            return {"outcome": "RETRY", "errorCode": "SPECIALIST_UNAVAILABLE"}
        if result.get("mode") != "discovery":
            return {"outcome": "FAILED", "result": result, "errorCode": "NO_PUBLIC_EVIDENCE"}
        return {"outcome": "SUCCEEDED" if objective.get("research_only") else "WAITING_FOR_USER", "result": result}

    async def save_research(revision, state):
        body = {"worker": worker, "writeId": str(uuid4()), "revision": revision, "state": state}
        for _ in range(2):
            try:
                await client.post(route + "/research", body)
                return
            except QueueUnavailable:
                continue
            except (TypeError, ValueError):
                raise InvalidResearchState from None
        raise ResearchPersistenceError("Checkpoint unavailable")

    action = asyncio.create_task(run())
    heartbeat = asyncio.create_task(maintain())
    try:
        await asyncio.wait({action, heartbeat}, return_when=asyncio.FIRST_COMPLETED)
        if heartbeat.done() or monotonic() >= deadline:
            return
        result = action.result()
        if result is None:
            return
        outcome = {"worker": worker, "activity": dict(activity), **result}
    finally:
        for task in (action, heartbeat):
            if not task.done():
                task.cancel()
        await asyncio.gather(action, heartbeat, return_exceptions=True)
    try:
        if len(json.dumps(outcome.get("result"), ensure_ascii=False, allow_nan=False).encode()) > 1_048_576:
            raise ValueError("Result size")
    except (TypeError, ValueError):
        outcome = {"worker": worker, "activity": dict(activity), "outcome": "FAILED", "errorCode": "INVALID_RESULT"}
    while monotonic() < deadline:
        try:
            await client.post(route + "/complete", outcome)
            return
        except LeaseLost:
            return
        except QueueUnavailable:
            await asyncio.sleep(min(.5, max(0, deadline - monotonic())))


async def poll(client, registry):
    worker = str(uuid4())
    agents = registry.names()
    if os.getenv("SARELA_ACTION_MODE") == "SIMULATION":
        agents = [*agents, "application"]
    while True:
        try:
            lease = await client.post("/claim", {"worker": worker, "agents": agents})
            if lease:
                await execute_lease(client, registry, worker, lease)
            else:
                await asyncio.sleep(1)
        except (QueueUnavailable, LeaseLost):
            await asyncio.sleep(2)
        except Exception:
            logger.warning("Durable worker could not process an attempt")
            await asyncio.sleep(2)


def start_workers(registry):
    origin = os.getenv("SARELA_TASK_BACKEND_URL", "")
    key = os.getenv("SARELA_TASK_WORKER_KEY", "")
    if not origin or not key.strip():
        logger.warning("Durable task worker disabled because its backend origin or credential is missing")
        return []
    client = QueueClient(origin, key)
    return [asyncio.create_task(poll(client, registry))
            for _ in range(integer_env("SARELA_TASK_WORKER_SLOTS", 1, 1, 8))]
