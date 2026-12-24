"""Memory contract tests without network, model calls or actual financial data."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ..memory import RouteMemory, fresh_discovery, SUCCESS_TTL, FAILURE_TTL


GOOD = "https://one.example/credit/"
BAD = "https://two.example/credit/"
OTHER = "https://three.example/credit/"


def attempt(url, status="PREQUALIFICATION_FOUND", source=None):
    return {"url": url, "status": status, "source": source or url,
            "requirements": {"email": "do-not-save"}, "amount": 3000}


class MemoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "memory.json"
        self.memory = RouteMemory(self.path)

    def test_only_real_public_attempt_facts_and_persistence(self):
        self.assertIsNone(self.memory.discovery())
        self.assertTrue(self.memory.remember([
            attempt(GOOD, source=GOOD + "?utm_source=test"),
            attempt(BAD, "HTTP_FORBIDDEN"),
            attempt("https://127.0.0.1/"),
            attempt(OTHER, "MODEL_REQUEST_FAILED"),
        ]))
        saved = json.loads(self.path.read_text())
        self.assertEqual(len(saved["routes"]), 2)
        self.assertNotIn("do-not-save", self.path.read_text())
        self.assertNotIn("utm_source", self.path.read_text())
        restored = RouteMemory(self.path).discovery()
        self.assertEqual(restored["discovery_source"], "MEMORY")
        self.assertEqual(restored["api_requests"], 0)
        self.assertEqual(restored["total_tokens"], 0)
        self.assertEqual([c["url"] for c in restored["candidates"]], [GOOD])

    def test_recheck_invalidation_and_provider_error(self):
        self.memory.remember([attempt(GOOD)])
        self.memory.remember([attempt(GOOD, "MODEL_REQUEST_FAILED")])
        self.assertIsNotNone(self.memory.discovery())
        self.memory.remember([attempt(GOOD, "HTTP_FORBIDDEN")])
        self.assertIsNone(self.memory.discovery())
        self.memory.remember([attempt(GOOD)])
        self.assertIsNotNone(self.memory.discovery())

    def test_ttl_and_route_refresh(self):
        with patch("agent_service.credit.memory.time", return_value=1000):
            self.memory.remember([attempt(GOOD), attempt(BAD, "HTTP_FORBIDDEN")])
        with patch("agent_service.credit.memory.time", return_value=1000 + FAILURE_TTL + 1):
            self.assertEqual(self.memory.reviewed_urls(), [GOOD])
            self.memory.remember([attempt(GOOD)])
        with patch("agent_service.credit.memory.time", return_value=1000 + SUCCESS_TTL + 1):
            self.assertIsNotNone(self.memory.discovery())
        with patch("agent_service.credit.memory.time", return_value=1000 + FAILURE_TTL + SUCCESS_TTL + 2):
            self.assertIsNone(self.memory.discovery())

    def test_fresh_avoids_recent_exact_routes_not_whole_entities(self):
        self.memory.remember([attempt(GOOD), attempt(BAD, "HTTP_FORBIDDEN")])
        alternate = "https://two.example/other/"
        search = Mock(return_value={"status": "CANDIDATES_FOUND", "api_requests": 1,
                      "total_tokens": 123, "candidates": [
                          {"url": url} for url in (GOOD, BAD, alternate, OTHER)]})
        result = fresh_discovery(self.memory, 3000, 12, search)
        self.assertEqual(set(search.call_args.kwargs["avoid_urls"]), {GOOD, BAD})
        self.assertEqual([row["url"] for row in result["candidates"]], [alternate, OTHER])
        self.assertEqual(result["api_requests"], 1)

    def test_corrupt_or_missing_directory_degrades_to_web_search(self):
        self.path.write_text("not json")
        self.assertIsNone(self.memory.discovery())
        self.assertFalse(self.memory.remember([attempt(GOOD)]))
        self.assertIsNone(RouteMemory(self.path.parent / "missing" / "file").discovery())
