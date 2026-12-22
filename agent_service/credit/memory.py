"""Small, shared memory of public credit routes; no applicant or offer data."""
import argparse
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import tempfile
from threading import RLock
from time import time
from urllib.parse import urlsplit

from .browser import display_url, public_host

try:
    import fcntl
except ImportError:  # Windows local tests
    fcntl = None

LOG = logging.getLogger(__name__)
LOCK = RLock()
VERIFIED = {"PREQUALIFICATION_FOUND", "APPLICATION_FOUND"}
UNAVAILABLE = {"HTTP_FORBIDDEN", "HTTP_ERROR", "NAVIGATION_TIMEOUT", "NAVIGATION_ERROR",
               "STOP", "SIMULATOR_FOUND", "INSUFFICIENT_FORM_EVIDENCE", "OUT_OF_SCOPE"}
SUCCESS_TTL = 7 * 86400
FAILURE_TTL = 86400
MAX_ROUTES = 40
MAX_BYTES = 128 * 1024


def route_key(url):
    if not isinstance(url, str) or len(url) > 1000:
        raise ValueError("Invalid route")
    public_host(url)
    return display_url(url) if urlsplit(url).path else display_url(url) + "/"


class RouteMemory:
    def __init__(self, path):
        self.path = Path(path)

    @classmethod
    def configured(cls):
        path = os.getenv("SARELA_CREDIT_MEMORY_PATH")
        return cls(path) if path else None

    @contextmanager
    def _locked(self):
        with LOCK, open(str(self.path) + ".lock", "a", encoding="utf-8") as handle:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self):
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = handle.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError("Memory too large")
                raw = json.loads(data)
        except FileNotFoundError:
            return {}
        if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("routes"), list):
            raise ValueError("Invalid memory format")
        now = time()
        records = {}
        for item in raw["routes"][:MAX_ROUTES]:
            try:
                url = route_key(item["url"])
                status = item["status"]
                checked = item["checked_at"]
                age = now - checked
                if (status not in VERIFIED | UNAVAILABLE or not 0 <= age <
                        (SUCCESS_TTL if status in VERIFIED else FAILURE_TTL)):
                    continue
                records[url] = {"url": url, "status": status, "checked_at": checked}
            except (KeyError, TypeError, ValueError):
                continue
        return records

    def _write(self, records):
        rows = sorted(records.values(), key=lambda row: (row["status"] in VERIFIED,
                      row["checked_at"]), reverse=True)[:MAX_ROUTES]
        handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             delete=False)
        name = handle.name
        try:
            with handle:
                json.dump({"version": 1, "routes": rows}, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def records(self):
        try:
            with self._locked():
                return list(self._read().values())
        except (OSError, ValueError):
            LOG.warning("Credit route memory unavailable; continuing without it")
            return []

    def discovery(self):
        rows = sorted(self.records(), key=lambda row: row["checked_at"], reverse=True)
        candidates = [{"url": row["url"], "domain": public_host(row["url"]),
                       "title": "Canal de crédito · " + public_host(row["url"])}
                      for row in rows if row["status"] in VERIFIED]
        return {"status": "CANDIDATES_FOUND", "candidates": candidates,
                "api_requests": 0, "total_tokens": 0, "discovery_source": "MEMORY"} if candidates else None

    def reviewed_urls(self):
        return [row["url"] for row in self.records()]

    def remember(self, attempts):
        """Persist only actual inspected routes, never unvisited search citations.

        Provider failures do not invalidate a known channel. A later website
        failure does; the route can be rediscovered after its short cooldown.
        """
        try:
            with self._locked():
                records = self._read()
                for attempt in attempts:
                    status = attempt.get("status")
                    if status not in VERIFIED | UNAVAILABLE:
                        continue
                    try:
                        start = route_key(attempt.get("url"))
                        url = route_key(attempt.get("source")) if status in VERIFIED else start
                    except ValueError:
                        continue
                    if status in VERIFIED:
                        # A redirected/followed source is the learned route.
                        records.pop(start, None)
                    records[url] = {"url": url, "status": status, "checked_at": time()}
                self._write(records)
            return True
        except (OSError, ValueError):
            LOG.warning("Could not write credit route memory")
            return False


def fresh_discovery(memory, amount, term_months, search_fn):
    """One discovery call, avoiding recently inspected exact routes if possible."""
    excluded = memory.reviewed_urls() if memory else []
    found = search_fn(amount, term_months, avoid_urls=excluded) if excluded else search_fn(amount, term_months)
    if excluded:
        known = set(excluded)
        def new(candidate):
            try:
                return route_key(candidate["url"]) not in known
            except (ValueError, KeyError):
                return False
        found = {**found, "candidates": [c for c in found["candidates"] if new(c)]}
    return {**found, "discovery_source": "WEB_SEARCH"}


def main():
    """Operator-only supervised learning, using the production read-only browser."""
    from ..api.credit import with_browser
    from .flow import discover_and_explore, explore
    from .search import search

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("verify", "discover"):
        cmd = commands.add_parser(name)
        if name == "verify":
            cmd.add_argument("url")
        cmd.add_argument("amount", type=int)
        cmd.add_argument("term_months", type=int)
    args = parser.parse_args()
    memory = RouteMemory.configured()
    if memory is None:
        parser.error("Configure SARELA_CREDIT_MEMORY_PATH")
    if args.command == "list":
        print(json.dumps(memory.records(), indent=2, ensure_ascii=False))
        return
    if not 0 < args.amount <= 100_000_000 or not 0 < args.term_months <= 360:
        parser.error("Monto o plazo inválido")
    if args.command == "verify":
        url = route_key(args.url)
        if input(f"Revisar públicamente {url}? Escribe s: ").strip().lower() != "s":
            return
        result = with_browser(lambda browser: explore(browser, url, args.amount,
                                                      args.term_months), public=True)
        attempts = [{"url": url, "source": result["source"], "status": result["status"]}]
    else:
        found = fresh_discovery(memory, args.amount, args.term_months, search)
        def select(candidates):
            for i, candidate in enumerate(candidates, 1):
                print(i, display_url(candidate["url"]))
            return list(range(1, len(candidates) + 1)) if input(
                "Autorizar lectura de estas páginas públicas? Escribe s: ").strip().lower() == "s" else None
        result = with_browser(lambda browser: discover_and_explore(
            browser, args.amount, args.term_months, select, search_fn=lambda *_: found), public=True)
        attempts = result["attempts"]
    saved = memory.remember(attempts) if attempts else False
    print(json.dumps({"status": result["status"], "attempts": attempts,
                      "memory_saved": saved, "api_requests": result["api_requests"],
                      "total_tokens": result["total_tokens"], "submitted": False},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
