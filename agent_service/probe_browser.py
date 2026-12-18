"""Read-only first-page browser diagnostics, without invoking any model."""
import argparse
import asyncio
import json

from .core.guardrails import target
from .tools.browser import BrowserEngine


async def probe(urls, engine):
    async def finish(*_args, **_kwargs):
        # A local deterministic decision: inspect the first document and stop.
        return {}

    for url in urls:
        host, _ = target(url)
        scan = await engine.explore(url, {}, instructions="Observe the initial public document only",
                                    ask=finish)
        print(json.dumps({
            "domain": host, "status": scan.status, "pages": len(scan.pages),
            "observed_forms": sum(len(page["forms"]) for page in scan.pages),
            "observed_fields": sum(len(form["fields"]) for page in scan.pages for form in page["forms"]),
            "loaded_resources": dict(scan.loaded_resources),
            "blocked_resources": dict(scan.blocked_resources),
            "requests": scan.requests, "bytes": scan.bytes_received,
            "elapsed_ms": scan.elapsed_ms, "errors": scan.errors,
            "diagnostics": scan.diagnostics, "provider_calls": 0,
        }), flush=True)


async def main(urls):
    engine = BrowserEngine()
    try:
        await probe(urls, engine)
    finally:
        await engine.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="+", help="Public HTTPS documents (no credentials or query)")
    args = parser.parse_args()
    if len(args.urls) > 5:
        parser.error("At most five URLs per run")
    try:
        for url in args.urls:
            target(url)
    except ValueError:
        parser.error("A URL is not an allowed public HTTPS document")
    asyncio.run(main(args.urls))
