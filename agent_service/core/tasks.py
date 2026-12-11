"""Stateless specialist execution and summary helpers."""
import asyncio
import copy
import math

from .budget import investigation_seconds


async def investigate(agent, objective, report):
    if agent.investigate_objective and objective:
        work = agent.investigate_objective(report, objective)
    elif agent.investigate_with_progress:
        work = agent.investigate_with_progress(report)
    else:
        work = agent.investigate()
    return await asyncio.wait_for(work, timeout=investigation_seconds())


def finish_summary(agent, job, amount, consent, term_months=None):
    if (job["state"] != "WAITING_DATA" or consent is not True or not math.isfinite(amount)
            or not 0.01 <= amount <= 1000000
            or (term_months is not None and (type(term_months) is not int or not 1 <= term_months <= 120))):
        raise ValueError("Invalid state")
    objective = job.get("objective") or {}
    if any(key in objective for key in ("amount", "term_months")) and (
            amount != objective.get("amount") or term_months != objective.get("term_months")):
        raise ValueError("Objective changed; start a new investigation")
    result = copy.deepcopy(job["result"])
    if term_months is not None:
        result["requested_term_months"] = term_months
    return agent.finish(result, amount, consent)
