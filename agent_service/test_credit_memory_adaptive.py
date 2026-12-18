"""No live institution access or model credits: exercise the actual research orchestration."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from time import monotonic
from unittest.mock import AsyncMock, patch

from .agents.credit.autonomous_browser import build_application_plan, describe
from .agents.credit.classification import apply_model_form_advice, form_kind
from .agents.credit.discovery import discover, _discover
from .agents.credit.market import research_market
from .api.public_knowledge import navigation_observations, observations
from .core.agent import Agent
from .core.checkpoints import DurableResearch
from .core.memory import credit_knowledge, navigation_knowledge
from .core.tasks import investigate

NOW = datetime.now(timezone.utc)
URLS = [f"https://{name}.example/prestamo-personal" for name in ("alpha", "beta", "gamma")]
OBJ = {"amount": 1000, "term_months": 12, "purpose": "personal"}


def entry(url, kind, content, *, fresh=True):
    return {"sourceUrl":url,"kind":kind,"topic":"personal","content":content,
            "verifiedAt":(NOW-timedelta(minutes=1) if fresh else NOW-timedelta(days=3)).isoformat(),
            "expiresAt":(NOW+timedelta(hours=1) if fresh else NOW-timedelta(days=1)).isoformat(),
            "verification":"PUBLICLY_OBSERVED" if fresh else "EXPIRED"}


def product(url):
    return entry(url, "PRODUCT_TERMS", {"product_observed":True,"evidence_schema":2,
        "statements":{"amount":["Desde S/ 500 hasta S/ 3000"],"term":["De 3 a 36 meses"]}})


def form(url):
    return {"kind":"CREDIT_EVALUATION","source":url,"fields":["dni","amount"],"required_fields":["dni"],
            "verification_status":"PUBLIC_PURPOSE_VERIFIED","requires_intervention":False,
            "authorized_fields":[],"execution_authorized":False}


def live(url, *, compatible=True, channel=True):
    return {"url":url,"status":"CHANNEL_REVIEW_REQUIRED","fields":[],"observed_at":NOW.isoformat(),
            "observed_products":[url],"observed_forms":[form(url)] if channel else [],
            "public_evidence":[{"kind":"amount","text":"Desde S/ 500 hasta S/ 3000","source":url},
                               {"kind":"term","text":"De 3 a 36 meses" if compatible else "De 24 a 36 meses","source":url}],
            "navigation":{"stop_reason":"FINISHED","errors":[],"pages_inspected":1,
                          "page_urls":[url],"attempted_urls":[url],"domains_visited":1}}


class MemoryAdaptiveTests(unittest.IsolatedAsyncioTestCase):
    async def durable(self, memory, scan, market):
        specialist=Agent("credit","Fixture",None,None,investigate_objective=discover)
        budget=DurableResearch({"attempt":1,"elapsedMillis":0,"researchRevision":0},AsyncMock(),monotonic())
        with patch("agent_service.agents.credit.discovery.research_market",market), \
             patch("agent_service.agents.credit.discovery.inspect",scan):
            return await investigate(specialist, OBJ, None, budget, memory)

    async def test_memory_first_sufficient_with_one_live_channel_no_paid_search(self):
        memory={"publicKnowledge":[*(product(url) for url in URLS),
            entry(URLS[0],"FORM",{"forms":[{"kind":"CREDIT_EVALUATION","fields":["dni"],"required_fields":["dni"]}]})]}
        market=AsyncMock(side_effect=AssertionError("No search needed after public evidence is sufficient"))
        scan=AsyncMock(side_effect=lambda url,*args,**kwargs:live(url))
        result=await self.durable(memory,scan,market)
        market.assert_not_awaited()
        self.assertEqual([call.args[0] for call in scan.await_args_list],[URLS[0]])
        self.assertEqual(result["memory_metrics"]["public_reused"],2)
        self.assertTrue(result["memory_metrics"]["memory_first"])
        self.assertEqual(result["market_metrics"]["search_requests"],0)
        self.assertEqual(result["research_plan"]["gaps"],[])
        self.assertEqual(result["browser_metrics"]["stop_reason"],"EVIDENCE_SUFFICIENT")
        self.assertEqual(result["research_usage"]["calls"],0)
        plan=build_application_plan({"id":"fixture","objective":OBJ,"result":result,"state":"COMPLETED"})
        self.assertEqual(plan["attempted_count"],1)
        self.assertEqual(plan["inspected_count"],1)
        self.assertEqual(plan["ready_count"],0)

    async def test_expired_memory_at_first_checkpoint_recovers_before_entries_exist(self):
        class Interrupted(Exception):
            pass
        state = None
        async def save(_revision, snapshot):
            nonlocal state
            state = snapshot
            if snapshot["checkpoint"] and snapshot["checkpoint"].get("entries") is None:
                raise Interrupted()
        lease = {"attempt":1,"elapsedMillis":0,"researchRevision":0}
        specialist=Agent("credit","Fixture",None,None,investigate_objective=discover)
        budget=DurableResearch(lease,save,monotonic())
        market=AsyncMock(return_value={"leads":[],"search_requests":1,"stop_reason":"FINISHED",
                                       "refinement_stop_reason":"SATURATION"})
        scan=AsyncMock(side_effect=lambda url,*args,**kwargs:live(url))
        with patch("agent_service.agents.credit.discovery.research_market",market), \
             patch("agent_service.agents.credit.discovery.inspect",scan):
            with self.assertRaises(Interrupted):
                await investigate(specialist,OBJ,None,budget,{"publicKnowledge":[product(URLS[0])]})
            self.assertIsNone(state["checkpoint"]["entries"])
            self.assertEqual(len(state["checkpoint"]["cached"]),1)
            resumed=DurableResearch({**lease,"attempt":2,"researchState":state},
                                    AsyncMock(),monotonic())
            outdated=entry(URLS[0],"PRODUCT_TERMS",product(URLS[0])["content"],fresh=False)
            result=await investigate(specialist,OBJ,None,resumed,{"publicKnowledge":[outdated]})
        self.assertEqual([c.args[0] for c in scan.await_args_list],[URLS[0]])
        self.assertEqual(result["memory_metrics"]["public_reused"],0)

    async def test_recent_exact_failure_deferred_and_gaps_trigger_discovery(self):
        bad=URLS[0]
        # An expired product is a navigation hint, but a recent explicit refusal
        # defers that exact URL; never suppress another provider's website.
        old=entry(bad,"PRODUCT_TERMS",product(bad)["content"],fresh=False)
        memory={"publicKnowledge":[old,entry(bad,"ROUTE",{"stop_reason":"HTTP_FORBIDDEN","pages":[]})]}
        market=AsyncMock(return_value={"leads":[{"url":bad},{"url":URLS[1]}],
              "search_requests":1,"stop_reason":"FINISHED","refinement_stop_reason":"SATURATION"})
        scan=AsyncMock(side_effect=lambda url,*args,**kwargs:live(url,compatible=False))
        result=await self.durable(memory,scan,market)
        market.assert_awaited_once()
        self.assertEqual([c.args[0] for c in scan.await_args_list],[URLS[1]])
        self.assertEqual(result["memory_metrics"]["recent_failed_urls_deferred"],1)
        self.assertEqual(result["memory_metrics"]["public_reused"],0)
        self.assertIn("product_domains",result["research_plan"]["gaps"])
        self.assertIn("credit_channels",result["research_plan"]["gaps"])

    async def test_unverified_amount_or_forms_never_finish_early(self):
        async def scan(url,*args,**kwargs):
            row=live(url)
            row["observed_forms"][0]["verification_status"]="POSSIBLY_CREDIT_RELATED"
            row["public_evidence"]=[row["public_evidence"][0]]
            return row
        market=AsyncMock(return_value={"leads":[{"url":u} for u in URLS],
               "search_requests":1,"stop_reason":"FINISHED","refinement_stop_reason":"SATURATION"})
        with patch("agent_service.agents.credit.discovery.research_market",market), \
             patch("agent_service.agents.credit.discovery.inspect",side_effect=scan):
            result=await _discover(None,OBJ)
        self.assertEqual(result["completion"],"PARTIAL")
        self.assertEqual(set(result["research_plan"]["gaps"]),{"product_domains","credit_channels"})
        self.assertNotEqual(result["browser_metrics"]["stop_reason"],"EVIDENCE_SUFFICIENT")

    def test_structured_memory_and_expired_or_legacy_facts(self):
        url=URLS[0]; nested=url+"/requisitos"; blocked=url+"/consulta"
        item=live(url)
        item["navigation"]["page_urls"].append(nested)
        item["navigation"]["route_outcomes"]={blocked:"HTTP_FORBIDDEN","https://other.example/credit":"FINISHED"}
        item["observed_forms"].append({**form(nested),"fields":["dni","private-string"],"required_fields":["dni"]})
        item["observed_forms"][0]["evidence"]={"fields":[{"label":"fake private value","value":"12345678"}]}
        records,pages=navigation_observations({"results":[item]},NOW)
        self.assertEqual(records[(url,"FORM")][1],{"forms":[{"kind":"CREDIT_EVALUATION","fields":["amount","dni"],"required_fields":["dni"]}]})
        self.assertEqual(records[(nested,"FORM")][1],{"forms":[]})
        self.assertEqual(records[(blocked,"ROUTE")][1]["stop_reason"],"HTTP_FORBIDDEN")
        self.assertNotIn("private",str(records))
        self.assertNotIn("12345678",str(records))
        self.assertNotIn("other.example",str(records))
        self.assertEqual(observations({"results":[item]},NOW)[url][1]["evidence_schema"],2)
        legacy=product(URLS[1]); legacy["content"].pop("evidence_schema")
        facts,reverify=credit_knowledge({"publicKnowledge":[product(url),legacy,
            entry(URLS[2],"PRODUCT_TERMS",product(URLS[2])["content"],fresh=False)]})
        self.assertEqual(set(facts),{url})
        self.assertEqual(reverify,set(URLS[1:]))

    def test_forms_comparator_selector_and_advisory(self):
        raw={"heading":"Crédito personal. Cómo comparar","has_restricted_action":False,
             "source":URLS[0],"fields":[{"type":"select-one","label":"","required":False}],
             "buttons":[],"context":"Solicitar un préstamo"}
        self.assertEqual(form_kind(raw),"UNKNOWN")
        comparison={**raw,"fields":[{"type":"range","label":"Monto"},{"type":"text","label":"Plazo"}],
                    "buttons":["Compara"],"context":""}
        self.assertEqual(form_kind(comparison),"COMPARISON")
        ambiguous={**raw,"fields":[{"type":"email","label":"Correo","required":True}],"buttons":["Continuar"],"context":""}
        self.assertEqual(form_kind(ambiguous),"UNKNOWN")
        self.assertEqual(apply_model_form_advice(json.dumps({"forms":[{"index":0,"kind":"CREDIT_EVALUATION","field_index":0,"button_index":0}]}),[ambiguous]),1)
        observed,=describe([ambiguous],URLS[0])
        self.assertEqual(observed["kind"],"UNKNOWN")
        self.assertEqual(observed["model_suggestion"]["kind"],"CREDIT_EVALUATION")
        self.assertFalse(observed["execution_authorized"])
        self.assertEqual(observed["authorized_fields"],[])
        self.assertEqual(apply_model_form_advice('{"forms":[{"index":0,"kind":"CREDIT_EVALUATION","field_index":99,"button_index":0}]}',[ambiguous]),0)

    async def test_search_is_broad_not_literal_amount_term(self):
        lookup=AsyncMock(return_value=[{"url":URLS[0],"title":"Préstamo personal"}])
        await research_market({**OBJ,"amount":123456,"term_months":37}, lookup=lookup,max_requests=1)
        query=lookup.await_args.args[0]
        self.assertNotIn("123456",query)
        self.assertNotIn("37 meses",query)
        self.assertIn("página oficial",query)
