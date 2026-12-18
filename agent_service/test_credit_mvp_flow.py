"""End-to-end MVP fixture. No real lender, applicant or external POST."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from .agents.credit.discovery import _discover, inspect
from .agents.credit.sources import consultation_forms
from .agents.credit.web_consultation import WebPolicy, reviewed_channel
from .api.applications import ApplicationAttempts, Approval
from .core.guardrails import target
from .tools.browser import BrowserEngine
from .test_browser_engine import choice

PRODUCT = "https://nuevo.example.org/prestamo-personal"
PAGE = "https://nuevo.example.org/solicitud-de-prestamo"
ENDPOINT = "https://nuevo.example.org/consulta"
OBJ = {"amount": 3000, "term_months": 12, "purpose": "personal"}
PRODUCT_HTML = """<meta charset="utf-8"><h1>Préstamo personal</h1>
<a href="/solicitud-de-prestamo">Consulta tu crédito preaprobado</a>"""
FORM_HTML = """<meta charset="utf-8"><h1>Consulta tu crédito preaprobado</h1>
<form method="post" action="/consulta">
<label>DNI<input name="doc" required></label><label>Correo<input name="email" type="email" required></label>
<label>Fecha de nacimiento<input name="birth" type="date" required></label>
<label>Monto en soles<input name="amount" type="number" min="100" max="10000" required></label>
<label>Plazo en meses<input name="months" type="number" min="3" max="36" required></label>
<button>Consultar</button></form>"""
FIELDS = frozenset({"dni", "email", "birth_date", "amount", "term"})


class MVPFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_discover_linked_native_form_and_authorized_consultation(self):
        served = []
        def transport(url, origin, method, ip, **_):
            served.append((url, method))
            if url == PRODUCT:
                return 200, {"content-type":"text/html; charset=utf-8"}, PRODUCT_HTML.encode()
            if url == PAGE:
                return 200, {"content-type":"text/html; charset=utf-8"}, FORM_HTML.encode()
            raise AssertionError("Unexpected destination")

        async def model(messages, **_):
            data = json.loads(messages[-1]["content"])
            self.assertIn("page", data)
            link, = data["page"]["links"]
            self.assertEqual(link["path"], target(PAGE)[1])
            return choice("follow_public_link", {"index":link["index"]}, 1)

        engine = BrowserEngine(resolve=lambda _: ["93.184.216.34"], fetch=transport, sandbox=False)
        class InjectedModel:
            async def explore(self, *args, **kwargs):
                return await engine.explore(*args, **kwargs, ask=model)
        async def scan(url, objective, **kwargs):
            return await inspect(url, objective, engine=InjectedModel(), **kwargs)
        market = AsyncMock(return_value={"leads":[{"url":PRODUCT}],"search_requests":1,
                                          "stop_reason":"READY_TO_NAVIGATE"})
        try:
            with patch("agent_service.agents.credit.discovery.research_market",market), \
                 patch("agent_service.agents.credit.discovery.inspect",scan):
                result = await _discover(None,OBJ)
        finally:
            await engine.close()
        market.assert_awaited_once()
        self.assertEqual(served,[(PRODUCT,"GET"),(PAGE,"GET")])
        self.assertEqual(result["browser_metrics"]["stop_reason"],"EVIDENCE_SUFFICIENT")
        self.assertEqual(result["research_plan"]["evidence"]["credit_channels"],1)
        self.assertEqual(result["research_plan"]["evidence"]["product_domains"],0)
        item, = result["results"]
        self.assertEqual(item["public_screening"]["status"],"PENDING")
        self.assertEqual(item["navigation"]["linked_pages"],[{"from":PRODUCT,"to":PAGE}])
        form, = consultation_forms(item,PRODUCT)
        self.assertEqual(set(form["required_fields"]),FIELDS)
        self.assertFalse(form["execution_authorized"])

        job = {"id":str(uuid4()),"state":"COMPLETED","objective":OBJ,"result":result}
        absent = ApplicationAttempts(Mock(), registry={}, web_policies=[])
        plan = absent.plan(job)
        self.assertEqual(plan["ready_count"],0)
        self.assertEqual(plan["entities"][0]["execution_status"],"FORM_DISCOVERED")

        policy = WebPolicy("Entidad de prueba",PRODUCT,"https://nuevo.example.org/privacy",PAGE,ENDPOINT,
                           "fixture-v1",FIELDS,{"WAITING_EMAIL":"Te responderemos por correo electrónico"})
        service = ApplicationAttempts(Mock(),registry={},web_policies=[policy])
        plan = service.plan(job)
        self.assertEqual(plan["ready_count"],1)
        scope, = plan["scopes"]
        self.assertEqual(set(scope["fields"]),FIELDS)
        self.assertEqual(scope["objective"]["amount"],"3000.00")
        self.assertEqual(scope["web_endpoint"],ENDPOINT)

        post = Mock(return_value="<p>Te responderemos por correo electrónico</p>")
        channel = reviewed_channel(policy,FIELDS,get=Mock(return_value=FORM_HTML),post=post)
        row = {"id":uuid4(),"provider":policy.provider,"state":"WAITING_EMAIL",
               "reference":"fixture","authorized_at":datetime.now(timezone.utc),"completed_at":None}
        service.reserve = Mock(side_effect=[(row,channel,scope),(row,None,scope)])
        service.finish = Mock(return_value={"state":"WAITING_EMAIL"})
        profile = {"dni":"12345678","email":"fixture@example.invalid","birth_date":"1990-01-02"}
        approval = Approval(provider=scope["provider"],scope_id=scope["scope_id"],authorize=True,profile=profile)
        self.assertEqual((await service.submit(7,job["id"],approval))["state"],"WAITING_EMAIL")
        await service.submit(7,job["id"],approval)
        post.assert_called_once()
        self.assertEqual(post.call_args.args[1],{"doc":"12345678","email":"fixture@example.invalid",
                                              "birth":"1990-01-02","amount":"3000.00","months":"12"})
        # Lost or unrelated provenance isn't sufficient for a new policy scope.
        item["navigation"]["linked_pages"] = []
        self.assertEqual(service.plan(job)["ready_count"],0)
        self.assertFalse(consultation_forms(item,PRODUCT))

    async def test_public_config_renders_dynamic_fields_without_network_writes(self):
        url = "https://nuevo.example.org/prestamo-personal"
        served = []
        markup = """<meta charset="utf-8"><h1>Consulta tu crédito preaprobado</h1>
        <div id="pane"></div><script>
        fetch('/assets/form-config.json').then(r=>r.json()).then(config=>{
          document.getElementById('pane').innerHTML='<form><label>'+config.label+
          '<input type="email" required></label><button>Consultar</button></form>';
        });fetch('/api/private',{method:'GET'}).catch(()=>{});
        fetch('/enviar',{method:'POST'}).catch(()=>{});
        </script>"""
        def transport(destination, origin, method, ip, **_):
            served.append((destination, method))
            if destination == url:
                return 200, {"content-type":"text/html; charset=utf-8"}, markup.encode()
            if destination.endswith("/assets/form-config.json"):
                return 200, {"content-type":"application/json"}, b'{"label":"Correo"}'
            raise AssertionError("Unsafe request")
        engine = BrowserEngine(resolve=lambda _: ["93.184.216.34"], fetch=transport, sandbox=False)
        try:
            scan = await engine.explore(url,OBJ,instructions="Inspect",
                                        ask=AsyncMock(return_value={}))
            self.assertTrue(scan.pages)
            self.assertIn("Correo",[field["label"] for form in scan.pages[0]["forms"] for field in form["fields"]])
            self.assertEqual(scan.loaded_resources["fetch"],1)
            self.assertEqual(served,[(url,"GET"),(url.rsplit("/",1)[0]+"/assets/form-config.json","GET")])
        finally:
            await engine.close()
