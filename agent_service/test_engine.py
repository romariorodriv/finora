import unittest
from .core.agent import Agent
from .core.engine import run_loop
from .core.tools import Tool,ToolRegistry
from .core.tasks import finish_summary, investigate

class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_loop_observes_tool_result(self):
        async def tool(index): return {"index":index}
        registry=ToolRegistry([Tool("read","Read",{"type":"object"},tool,lambda a:a=={"index":0})])
        seen=[]
        async def ask(messages,**kw):
            seen.append(list(messages))
            return {"tool_calls":[{"id":"1","type":"function","function":{"name":"read","arguments":"{\"index\":0}"}}]} if len(seen)==1 else {"content":"done"}
        result=await run_loop("test",{},registry,ask=ask)
        self.assertEqual(result.status,"FINISHED")
        self.assertEqual(result.observations,[{"index":0}])
        self.assertEqual(seen[1][-1]["role"],"tool")
    async def test_unknown_tool_blocked(self):
        async def ask(messages,**kw):
            return {"tool_calls":[{"id":"1","function":{"name":"shell","arguments":"{}"}}]}
        result=await run_loop("test",{},ToolRegistry(),ask=ask)
        self.assertEqual(result.status,"INVALID_TOOL")
    async def test_progress_is_reported_and_term_saved(self):
        async def with_progress(report):
            report("Example","INVESTIGATING")
            report("Example","REVIEWED")
            return {"mode":"discovery"}
        specialist = Agent("demo", "demo", None, lambda r,a,c:{**r,"amount":a}, with_progress)
        activity = {}
        result = await investigate(specialist, {}, activity.__setitem__)
        self.assertEqual(activity, {"Example": "REVIEWED"})
        current = {"state": "WAITING_DATA", "result": result}
        self.assertEqual(finish_summary(specialist, current, 100, True, 12)["requested_term_months"], 12)

    async def test_objective_reaches_specialist_and_cannot_change_at_finish(self):
        seen=[]
        async def with_objective(report, objective):
            seen.append(objective)
            return {"mode":"discovery"}
        specialist = Agent("demo", "demo", None, lambda r,a,c:r, investigate_objective=with_objective)
        objective={"amount":5000,"term_months":12,"purpose":"vehicle"}
        result = await investigate(specialist, objective, None)
        self.assertEqual(seen,[objective])
        job = {"state": "WAITING_DATA", "objective": objective, "result": result}
        with self.assertRaises(ValueError): finish_summary(specialist, job, 6000, True, 12)
        self.assertEqual(finish_summary(specialist, job, 5000, True, 12)["requested_term_months"], 12)

    async def test_planner_prioritizes_only_configured_portals(self):
        import json
        from .agents.credit.planning import plan
        async def ask(messages,**kw):
            if messages[-1]["role"]=="tool": return {"content":"done"}
            return {"tool_calls":[{"id":"1","type":"function","function":{"name":"choose_portal","arguments":json.dumps({"index":1})}}]}
        result=await plan({"amount":5000,"term_months":12,"purpose":"vehicle"},{"A":"https://a.example","B":"https://b.example"},ask=ask)
        self.assertEqual(result["ordered_portals"],["B","A"])

    async def test_intake_natural_language_and_privacy(self):
        from .agents.credit.conversation import intake
        async def model(messages,**kwargs):
            return {"content":'{"amount":5000,"term_months":12,"purpose":"business"}'}
        result=await intake("Necesito S/ 5000 para mi negocio en 12 meses",{},ask=model)
        self.assertTrue(result["ready"])
        self.assertEqual(result["objective"]["purpose"],"business")
        async def forbidden(*args,**kwargs): self.fail("Sensitive message reached model")
        result=await intake("mi DNI es 12345678",{},ask=forbidden)
        self.assertEqual(result["mode"],"privacy")
        self.assertFalse(result["ready"])

    async def test_intake_fallback_preserves_context(self):
        from .agents.credit.conversation import intake
        async def unavailable(*args,**kwargs): raise TimeoutError()
        result=await intake("24 meses para un carro",{"amount":15000},ask=unavailable)
        self.assertEqual(result["objective"],{"amount":15000,"term_months":24,"purpose":"vehicle"})
        self.assertTrue(result["ready"])

    async def test_market_discovers_unknown_sources(self):
        from .agents.credit.market import discover_market
        async def search(query):
            return [{"url":"https://new.example/credit","title":"New entity"},{"url":"http://bad.example","title":"bad"}]
        results=await discover_market({"amount":5000},lookup=search)
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]["status"],"UNVERIFIED_LEAD")

    async def test_general_credit_intent_requires_objective_or_explicit_flexibility(self):
        from .agents.credit.conversation import intake
        async def unavailable(*a,**kw): raise TimeoutError()
        result=await intake("Necesito un préstamo",{},ask=unavailable)
        self.assertFalse(result["ready"])
        self.assertEqual(result["objective"],{})
        result=await intake("S/ 1000",{},ask=unavailable)
        self.assertFalse(result["ready"])
        result=await intake("12 meses",result["objective"],ask=unavailable)
        self.assertTrue(result["ready"])
        self.assertEqual(result["objective"],{"amount":1000,"term_months":12})
        result=await intake("Busco un préstamo sin monto definido",{},ask=unavailable)
        self.assertTrue(result["ready"])

    async def test_market_stops_on_saturation_not_entity_count(self):
        from .agents.credit.market import research_market
        calls=[]
        async def lookup(query):
            calls.append(query)
            return [{"url":f"https://lender{i}.example/credit","title":str(i)} for i in range(55)]
        result=await research_market({},lookup=lookup,seconds=10,max_requests=12)
        self.assertEqual(result["domains_discovered"],55)
        self.assertEqual(len(result["leads"]),55)
        self.assertEqual(result["stop_reason"],"SATURATION")
        self.assertEqual(len(calls),4)

    async def test_market_provider_failure_is_visible(self):
        from .agents.credit.market import research_market
        async def lookup(query): raise RuntimeError()
        result=await research_market({},lookup=lookup,seconds=10,max_requests=12)
        self.assertEqual(result["stop_reason"],"PROVIDER_UNAVAILABLE")
        self.assertEqual(result["search_failures"],2)

    async def test_debt_budget(self):
        from .agents.debt.specialist import analyze
        result=await analyze(objective={"income":3500,"expenses":2000,"debts":[{"label":"Banco","balance":5000,"payment":800},{"label":"Familiar","balance":1000,"payment":200}]})
        self.assertEqual(result["total"],6000)
        self.assertEqual(result["monthly_margin"],500)
        result=await analyze(objective={"income":3500,"expenses":2000,"debts":[{"label":"Banco","balance":5000}]})
        self.assertIsNone(result["monthly_margin"])

    async def test_public_verification_blocks_private_and_unsafe(self):
        from .core.guardrails import target, public_addresses
        from unittest.mock import patch
        for url in ("http://example.com","https://127.0.0.1/","https://example.com/login","https://example.com/?token=1"):
            with self.assertRaises(ValueError): target(url)
        with patch("socket.getaddrinfo",return_value=[(2,1,6,"",("169.254.169.254",443))]):
            with self.assertRaises(ValueError): public_addresses("example.com")
        self.assertEqual(target("https://example.com/credito"),("example.com","/credito"))

    async def test_catalog_public_only_persistence_and_expiry(self):
        from .agents.credit import catalog
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as directory:
            path=Path(directory)/"catalog.db"
            item={"bank":"Example","url":"https://example.com/credit","status":"CHANNEL_REVIEW_REQUIRED","public_evidence":[{"kind":"amount","text":"Desde S/ 500 hasta S/ 3000","source":"https://example.com/credit"}],"owner":"private","objective":{"amount":1000}}
            catalog.save(item,path,now=100000)
            rows=catalog.load(path,now=100001)
            self.assertEqual(len(rows),1)
            self.assertTrue(rows[0]["cached"])
            self.assertNotIn("owner",rows[0])
            self.assertNotIn("objective",rows[0])
            self.assertEqual(catalog.load(path,now=100000+catalog.TTL+1),[])

    async def test_matched_range_links_to_exact_evidence(self):
        from .agents.credit.comparison import compare,range_evidence
        item={"status":"CHANNEL_REVIEW_REQUIRED","public_evidence":[{"kind":"amount","text":"Desde S/ 500 hasta S/ 3000","source":"https://example.com/product"}]}
        compare({"results":[item]},1000,None)
        self.assertEqual(range_evidence(item,1000),{"minimum":500.0,"maximum":3000.0,"source":"https://example.com/product"})
        compare({"results":[item]},4000,None)
        self.assertIsNone(range_evidence(item,4000))

    async def test_directory_exact_domain_and_grounded_followup(self):
        from .agents.credit.directory import identity
        from .agents.credit.followup import answer
        self.assertEqual(identity("https://www.viabcp.com/creditos")["name"],"BCP")
        self.assertIsNone(identity("https://viabcp.com.fake.example"))
        self.assertIn("No podemos confirmar",answer({"result":{"results":[]}},"¿Me aprueban?"))
        self.assertIn("No hay tasas",answer({"result":{"results":[]}},"¿Qué tasas hay?"))
