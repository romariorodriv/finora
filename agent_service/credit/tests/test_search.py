"""Offline tests: no API credits or database required."""
import os
import unittest
from unittest.mock import patch

import httpx

from ..search import search


def citation(url, title="Préstamo personal"):
    return {"type": "url_citation", "url": url, "title": title}


def provider_response(*annotations, search_completed=True, status="completed"):
    return {
        "status": status,
        "model": "test-model",
        "output": [
            {"type": "web_search_call", "status": "completed" if search_completed else "failed"},
            {"type": "message", "content": [
                {"type": "output_text", "text": "https://invented.invalid",
                 "annotations": list(annotations)}
            ]},
        ],
        "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
    }


class SearchTests(unittest.TestCase):
    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret", "SARELA_SEARCH_MODEL": "test-model"})
    @patch("agent_service.credit.search.httpx.post")
    def test_one_request_and_cited_urls_only(self, post):
        response = provider_response(
            citation("https://example.com/credito"),
            citation("https://example.com/credito#form"),
            citation("https://other.example/solicita"),
            citation("http://other.example/insecure"),
            citation("https://user@other.example/private"),
            citation("https://other.example:444/invalid"),
        )
        post.return_value.json.return_value = response
        result = search(3000, 12)
        post.assert_called_once()
        request = post.call_args.kwargs
        self.assertEqual(request["json"]["max_tool_calls"], 2)
        self.assertEqual(request["json"]["tools"][0]["search_context_size"], "low")
        self.assertEqual(request["json"]["tool_choice"], "required")
        self.assertFalse(request["json"]["store"])
        self.assertFalse(request["follow_redirects"])
        self.assertIn("3000", request["json"]["input"])
        self.assertIn("12 meses", request["json"]["input"])
        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(result["total_tokens"], 120)
        self.assertEqual(result["web_search_calls_observed"], 1)
        self.assertEqual([p["url"] for p in result["candidates"]], [
            "https://example.com/credito", "https://other.example/solicita"
        ])

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret"})
    @patch("agent_service.credit.search.httpx.post")
    def test_no_completed_search_is_not_success(self, post):
        post.return_value.json.return_value = provider_response(
            citation("https://example.com/credito"), search_completed=False
        )
        result = search(3000, 12)
        self.assertEqual(result["status"], "NO_COMPLETED_SEARCH")
        self.assertEqual(result["candidates"], [])

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret"})
    @patch("agent_service.credit.search.httpx.post")
    def test_incomplete_keeps_citations_without_claiming_success(self, post):
        post.return_value.json.return_value = provider_response(
            citation("https://example.com/credito"), status="incomplete"
        )
        result = search(3000, 12)
        self.assertEqual(result["status"], "PROVIDER_INCOMPLETE")
        self.assertEqual(len(result["candidates"]), 1)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret"})
    @patch("agent_service.credit.search.httpx.post")
    def test_no_citations_and_unknown_usage(self, post):
        data = provider_response()
        data.pop("usage")
        post.return_value.json.return_value = data
        result = search(3000, 12)
        self.assertEqual(result["status"], "NO_CITATIONS")
        self.assertIsNone(result["total_tokens"])

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret"})
    @patch("agent_service.credit.search.httpx.post")
    def test_http_error_no_retry_no_sensitive_message(self, post):
        post.return_value = httpx.Response(
            429, request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
            json={"error": {"message": "sensitive"}},
        )
        with self.assertRaisesRegex(RuntimeError, "^OpenAI HTTP 429$"):
            search(3000, 12)
        post.assert_called_once()

    @patch("agent_service.credit.search.httpx.post")
    def test_invalid_objective_and_missing_key_no_request(self, post):
        with self.assertRaises(ValueError):
            search(-100, 12)
        with self.assertRaises(ValueError):
            search(3000, 0)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
                search(3000, 12)
        post.assert_not_called()
