import asyncio
import json
import threading
import time
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch

from .agents.credit.discovery import inspect
from .tools.browser import BrowserEngine


def choice(name, arguments, turn):
    return {"tool_calls": [{
        "id": f"turn-{turn}", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


class BrowserEngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_model_chooses_different_observed_links_after_navigation_error(self):
        pages = {
            "/": """<h1>Public catalogue</h1><a href="/about">About</a>
                <script>window.addEventListener('load',()=>setTimeout(()=>{
                  const a=document.createElement('a');a.href='/details';a.textContent='Details';
                  document.body.append(a);},100));</script>""",
            "/details": '<h2>Product details</h2><a href="/unavailable">Unavailable</a><a href="/overview">Overview</a>',
            "/overview": """<p>Desde S/ 500 hasta S/ 3,000</p><iframe src="/pane"></iframe>
                <iframe src="https://third.example/widget"></iframe>
                <script type="application/json">private script literal</script>
                <script>fetch('/external-write',{method:'POST'}).catch(()=>{});</script>""",
            "/pane": """<form method="post"><label>Correo<input type="email" required></label>
                <label>DNI<input name="dni"></label><button>Consultar</button></form>""",
        }
        served = []

        def transport(url, origin, method, ip):
            path = urlsplit(url).path
            served.append((path, method))
            return (200 if path in pages else 404, {"content-type": "text/html"}, pages.get(path, "").encode())

        actions = iter(("Details", "Unavailable", "Overview", None))
        observed = []

        async def model(messages, **kwargs):
            payload = json.loads(messages[-1]["content"])
            page = payload.get("page", payload)
            observed.append(page)
            action = next(actions)
            if action is None:
                return {}
            link = next(item for item in page["links"] if item["label"] == action)
            return choice("follow_public_link", {"index": link["index"]}, len(observed))

        engine = BrowserEngine(resolve=lambda host: ["93.184.216.34"], fetch=transport, sandbox=False)
        # The production adapter uses exactly the same engine entry point.
        class InjectedModel:
            async def explore(self, *args, **kwargs):
                return await engine.explore(*args, **kwargs, ask=model)
        try:
            with patch.dict("os.environ", {"SARELA_BROWSER_STEPS": "4"}):
                item = await inspect("https://example.org/", {"amount": 1000}, engine=InjectedModel())
            self.assertEqual(item["navigation"]["pages_inspected"], 3)
            self.assertIn("PAGE_UNAVAILABLE", item["navigation"]["errors"])
            self.assertEqual(item["observed_forms"][0]["fields"], ["dni", "email"])
            self.assertEqual(item["observed_forms"][0]["required_fields"], ["email"])
            self.assertEqual(item["observed_forms"][0]["authorized_fields"], [])
            self.assertEqual(item["public_evidence"][0]["source"], "https://example.org/overview")
            self.assertEqual(observed[2]["navigation_error"], "PAGE_UNAVAILABLE")
            self.assertNotIn("private script literal", observed[3]["text"])
            self.assertIn(("/pane", "GET"), served)
            self.assertNotIn(("/about", "GET"), served)
            self.assertNotIn(("/widget", "GET"), served)
            self.assertFalse(any(method != "GET" for _, method in served))
        finally:
            await engine.close()

    async def test_global_capacity_reuses_browser_and_stops_on_challenge(self):
        active = peak = 0
        lock = threading.Lock()

        def transport(url, origin, method, ip):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            markup = (b'<input autocomplete="one-time-code">' if url.endswith("/page0")
                      else b'<iframe src="https://third.example/captcha"></iframe>')
            return 200, {"content-type": "text/html"}, markup

        async def model(*args, **kwargs):
            self.fail("A challenge must stop the navigation before consulting the model")

        engine = BrowserEngine(concurrency=1, resolve=lambda host: ["93.184.216.34"], fetch=transport, sandbox=False)
        try:
            chromium = await engine._chromium()
            scans = await asyncio.gather(*(
                engine.explore(f"https://example.org/page{i}", {}, instructions="Test", ask=model)
                for i in range(2)
            ))
            self.assertTrue(all(scan.status == "USER_ACTION_REQUIRED" for scan in scans))
            self.assertEqual(peak, 1)
            self.assertIs(engine.browser, chromium)
        finally:
            await engine.close()

    async def test_model_cannot_supply_an_unobserved_destination(self):
        with self.assertRaisesRegex(ValueError, "requires the Chromium sandbox"):
            BrowserEngine(sandbox=False)
        visited = []

        def transport(url, origin, method, ip):
            visited.append(url)
            return 200, {"content-type": "text/html"}, b'<a href="/info">Info</a>'

        async def model(*args, **kwargs):
            return choice("follow_public_link", {"index": 0, "url": "https://untrusted.example/"}, 1)

        engine = BrowserEngine(resolve=lambda host: ["93.184.216.34"], fetch=transport, sandbox=False)
        try:
            scan = await engine.explore("https://example.org", {}, instructions="Test", ask=model)
            self.assertEqual(scan.status, "INVALID_TOOL")
            self.assertEqual(visited, ["https://example.org/"])
        finally:
            await engine.close()
