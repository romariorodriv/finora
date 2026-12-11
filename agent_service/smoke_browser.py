"""Optional OpenAI smoke test. The browser only sees two synthetic pages."""
import asyncio
import json
from urllib.parse import urlsplit

from .core.llm import configured
from .tools.browser import BrowserEngine


def transport(url, _origin, _method, _ip):
    path = urlsplit(url).path
    if path == "/":
        body = b'<a href="/company">About the company</a><a href="/product">Public product terms</a>'
    elif path == "/product":
        body = b'<h1>Public product terms</h1><p>Example principal range: 500 to 3000 units.</p>'
    else:
        body = b'<p>Company information only.</p>'
    return 200, {"content-type": "text/html"}, body


async def main():
    if not configured():
        raise SystemExit("MODEL_NOT_CONFIGURED")
    engine = BrowserEngine(resolve=lambda _host: ["93.184.216.34"], fetch=transport)
    try:
        result = await engine.explore("https://fixture.example/", {"product": "synthetic product"},
                                     instructions="Find the public principal range. Follow the relevant product link.")
        print(json.dumps({"status": result.status, "pages": len(result.pages), "model": result.model,
                          "elapsed_ms": result.elapsed_ms, "requests": result.requests,
                          "service_memory_bytes": result.memory_bytes, "errors": result.errors}))
        if not result.model.get("responses") or not any(page["url"].endswith("/product") for page in result.pages):
            raise SystemExit(1)
    finally:
        await engine.close()


if __name__ == "__main__":
    asyncio.run(main())
