"""Bounded research policy; select only configured public portals."""
from ...core.engine import run_loop
from ...core.tools import Tool, ToolRegistry

async def plan(objective, banks, *, ask=None):
    selected = []
    names = list(banks)
    async def choose(index):
        selected.append(names[index])
        return {"selected": names[index], "remaining": [n for n in names if n not in selected]}
    registry = ToolRegistry([Tool("choose_portal", "Prioritize an approved public portal",
        {"type":"object","properties":{"index":{"type":"integer"}},"required":["index"],"additionalProperties":False},
        choose, lambda a: set(a)=={"index"} and type(a["index"]) is int and 0<=a["index"]<len(names) and names[a["index"]] not in selected)])
    result = await run_loop(
        "Prioritize Peruvian credit portals according to amount, term and purpose. Do not infer eligibility, rates or availability. Select up to two portals to inspect first; remaining portals will also be checked.",
        {"objective":objective,"portals":[{"index":i,"name":n,"url":banks[n]} for i,n in enumerate(names)]},
        registry,max_steps=2,timeout=10,ask=ask)
    return {"mode":result.status,"ordered_portals":selected+[n for n in names if n not in selected]}
