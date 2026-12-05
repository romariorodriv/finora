"""Growth workflow: collect comparable periods, analyze, optionally synthesize."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from .search_console import SearchConsole, PROPERTY
from .analysis import evaluate
from ...core import llm

def run(days=28, end=None, client=None, use_ai=False):
    if not 7 <= days <= 90:
        raise ValueError("days must be 7–90")
    # GSC dates use Pacific Time. Leave a conservative final-data buffer.
    latest = datetime_today() - timedelta(days=3)
    end = date.fromisoformat(end) if end else latest
    if end > latest:
        raise ValueError("Use a final-data period ending at least three days ago")
    start = end - timedelta(days=days-1)
    prior_end = start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=days-1)
    client = client or SearchConsole()
    def fetch(a, b, dims=()):
        return client.query(a.isoformat(), b.isoformat(), dims)
    now = fetch(start, end)
    old = fetch(prior_start, prior_end)
    pages = fetch(start, end, ("page",))
    queries = fetch(start, end, ("query",))
    report = evaluate((now["rows"] or [{}])[0], (old["rows"] or [{}])[0], pages["rows"], queries["rows"])
    report.update({"agent": "growth", "property": PROPERTY, "source": "search_console_api",
                   "period": {"start": str(start), "end": str(end)},
                   "previous_period": {"start": str(prior_start), "end": str(prior_end)},
                   "row_cap_reached": any(x["row_cap_reached"] for x in (now, old, pages, queries)),
                   "ai_status": "disabled"})
    if not now["rows"]:
        report["limitations"].append("No finalized property rows returned; verify data availability before interpreting zero.")
        report["actions"] = [a for a in report["actions"] if a["kind"] != "traffic_drop"]
        report["action_count"] = len(report["actions"])
    if use_ai:
        if not llm.configured():
            report["ai_status"] = "not_configured"
        else:
            # No raw queries, URLs, credentials, or user financial data sent to the model.
            import json
            evidence = {"current": report["current"], "previous": report["previous"],
                        "actions": [{"kind": a["kind"], "priority": a["priority"], "evidence": a["evidence"]}
                                    for a in report["actions"][:15]]}
            try:
                answer = llm.complete([{"role": "system", "content": "You are an internal SEO analyst for Sarela in Peru. In Spanish, summarize supplied aggregate evidence, propose three review actions, distinguish uncertainty. Never invent rankings, demand, citations or guarantees. No publishing."},
                                       {"role": "user", "content": json.dumps(evidence)}],
                                      timeout=20, max_tokens=600)
                report["ai_summary"] = answer["content"]
                report["ai_status"] = "completed"
            except Exception:
                report["ai_status"] = "unavailable"
    return report

def datetime_today():
    from datetime import datetime
    return datetime.now(ZoneInfo("America/Los_Angeles")).date()
