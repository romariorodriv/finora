"""Deterministic recommendations; never invent volume, rankings or conversions."""
from urllib.parse import urlsplit
import math

def metrics(row):
    clicks = float(row.get("clicks", 0))
    impressions = float(row.get("impressions", 0))
    position = float(row.get("position", 0))
    if not all(math.isfinite(v) and v >= 0 for v in (clicks, impressions, position)):
        raise ValueError("Invalid metrics")
    if clicks > impressions:
        raise ValueError("Clicks exceed impressions")
    return {"clicks": clicks, "impressions": impressions,
            "ctr": clicks / impressions if impressions else None,
            "position": position if impressions and position else None}

def evaluate(current, previous, pages, queries):
    total = metrics(current)
    before = metrics(previous)
    actions = []
    for dimension, rows in (("page", pages), ("query", queries)):
        for row in rows:
            key = row["keys"][0]
            m = metrics(row)
            i, p, ctr = m["impressions"], m["position"], m["ctr"]
            if dimension == "page":
                u = urlsplit(key)
                if u.scheme != "https" or u.hostname != "sarelaapp.com" or u.query or u.path.startswith("/en"):
                    actions.append({"priority": "review", "kind": "url_variant",
                                    "dimension": dimension, "target": key, "evidence": m,
                                    "action": "Inspect redirects, canonical and language intent; historical variants do not prove duplication."})
            if dimension == "query" and key.strip().casefold() == "sarela":
                continue
            if p is None or i < 20:
                continue
            if 4 <= p <= 20 and ctr < 0.02:
                kind, action = "low_ctr", "Review search intent, title and snippet; compare like-for-like positions."
            elif 8 <= p <= 30:
                kind, action = "ranking_opportunity", "Strengthen the existing page or identify its matching URL before creating content."
            else:
                continue
            actions.append({"priority": "high" if i >= 100 else "medium", "kind": kind,
                            "dimension": dimension, "target": key, "evidence": m, "action": action})
    for field in ("clicks", "impressions"):
        old, new = before[field], total[field]
        if old >= 20 and new <= old * 0.7:
            actions.append({"priority": "high", "kind": "traffic_drop", "dimension": "property",
                            "target": field, "evidence": {"previous": old, "current": new},
                            "action": "Investigate comparable periods, indexing, deployment and demand changes."})
    order = {"high": 0, "medium": 1, "review": 2}
    actions.sort(key=lambda a: (order[a["priority"]], -a["evidence"].get("impressions", 0), a["target"]))
    return {"current": total, "previous": before, "actions": actions[:50],
            "action_count": len(actions), "thresholds": {"minimum_impressions": 20, "low_ctr": 0.02},
            "limitations": ["Query rows may omit anonymized searches; do not sum them for property totals.",
                            "Thresholds are heuristics, not statistical proof; low-volume queries need more observations.",
                            "No live SERP, index status, conversions or AI citations are measured."]}
