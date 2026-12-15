"""Shared model transport. Never log prompts, keys or personal data."""
import asyncio
import json
import os
import urllib.request
from .research import provider_usage

def configured():
    return bool(os.getenv("OPENAI_API_KEY", "").strip())

def complete(messages, *, model=None, timeout=7, **options):
    key=os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    payload={"model":model or os.getenv("SARELA_AGENT_MODEL","gpt-4.1-mini"),
             "messages":messages,**options}
    request=urllib.request.Request("https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload,ensure_ascii=False).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        data = json.loads(response.read(2_000_001))
    message = data["choices"][0]["message"]
    return {**message, "_finish_reason": data["choices"][0].get("finish_reason"),
            "_usage": provider_usage(data), "_model": data.get("model", payload["model"])}

async def ask(messages, *, timeout=7, **options):
    return await asyncio.wait_for(asyncio.to_thread(complete,messages,timeout=timeout,**options),timeout=timeout+1)
