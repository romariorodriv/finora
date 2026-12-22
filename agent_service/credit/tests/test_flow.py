"""Offline decision-flow regression tests; no public websites or API credits."""
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from ..flow import available_links, discover_and_explore, explore, rank_candidates, visit_key, _select_candidate


def model_response(action, link=None, fields=None, status="completed"):
    decision = {"action": action, "link_id": link, "fields": fields or [], "reason": "Prueba"}
    return {"status": status, "model": "test-model",
            "output": [{"type": "message", "content": [{"type": "output_text",
                        "text": json.dumps(decision)}]}],
            "usage": {"input_tokens": 120, "output_tokens": 20, "total_tokens": 140}}


def page(url, *, links=None, fields=None, buttons=None, status="PAGE_READ", final=None):
    return {"url": url, "status": status, "http_status": 200 if status == "PAGE_READ" else 403,
            "final_url": final or url, "elapsed_ms": 10,
            "document": {"title": "Crédito", "text_excerpt": "Consulta de crédito preaprobado",
                         "html_forms": 0, "links": links or [], "fields": fields or [],
                         "buttons": buttons or []} if status == "PAGE_READ" else None}


def field(label, kind="text", **extra):
    return {"label": label, "type": kind, "required": False, "disabled": False,
            "form_index": None, **extra}


@patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key", "SARELA_DECISION_MODEL": "test-model"})
class FlowTests(unittest.TestCase):
    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_home_reaches_observed_prequalification_without_html_form(self, inspect, post):
        home = "https://www.example.com/"
        consult = "https://apply.example.com/consult?utm_source=home"
        inspect.side_effect = [
            page(home, links=[{"text": "Inicio", "url": home},
                              {"text": "Pide tu crédito", "url": consult},
                              {"text": "Externo", "url": "https://example.com.attacker.invalid/"}]),
            page(consult, fields=[field("", "select-one", options=["DNI", "CE"]),
                                  field("Número de documento"), field("Correo"),
                                  field("Celular"), field("Privacidad", "checkbox"),
                                  field("Publicidad", "checkbox")], buttons=["Consultar"]),
        ]
        responses = [model_response("FOLLOW_LINK", link=1),
                     model_response("PREQUALIFICATION_FOUND", fields=[
                         {"id": 1, "kind": "document_type"},
                         {"id": 2, "kind": "document_number"},
                         {"id": 3, "kind": "email"},
                         {"id": 4, "kind": "phone"},
                         {"id": 5, "kind": "consent"},
                         {"id": 6, "kind": "marketing"},
                     ])]
        post.side_effect = [MagicMock(**{"json.return_value": response}) for response in responses]
        browser = MagicMock()
        result = explore(browser, home, 3000, 12, available=["email"])
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(result["pages_attempted"], 2)
        self.assertEqual(result["api_requests"], 2)
        self.assertEqual(result["total_tokens"], 280)
        self.assertFalse(result["submitted"])
        self.assertEqual(result["source"], "https://apply.example.com/consult")
        self.assertEqual(result["observed_fields"][0]["options"], ["DNI", "CE"])
        self.assertFalse(result["observed_fields"][0]["html_required"])
        requirements = result["requirements"]
        self.assertEqual([f["kind"] for f in requirements["missing_data"]],
                         ["document_type", "document_number", "phone"])
        self.assertEqual(requirements["available_data"][0]["kind"], "email")
        self.assertEqual(requirements["available_data"][0]["source"], "SIMULATED_PROFILE")
        self.assertEqual(requirements["consents_to_review"][0]["kind"], "consent")
        self.assertEqual(requirements["ignored_marketing"][0]["kind"], "marketing")
        self.assertFalse(requirements["execution_enabled"])
        self.assertEqual(post.call_count, 2)
        for call in post.call_args_list:
            self.assertNotIn("available", json.loads(call.kwargs["json"]["input"]))
            self.assertNotIn("SIMULATED_PROFILE", call.kwargs["json"]["input"])
        self.assertEqual(inspect.call_args_list[1].args, (consult,))
        request = post.call_args_list[0].kwargs["json"]
        self.assertNotIn("tools", request)
        self.assertNotIn("utm_source", request["input"])
        self.assertNotIn("attacker.invalid", request["input"])
        self.assertTrue(request["text"]["format"]["strict"])
        self.assertFalse(request["store"])

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_forbidden_never_calls_model(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, status="HTTP_FORBIDDEN", final=url + "?challenge=private")
        result = explore(MagicMock(), url, 3000, 12)
        self.assertEqual(result["status"], "HTTP_FORBIDDEN")
        self.assertEqual(result["api_requests"], 0)
        self.assertEqual(result["total_tokens"], 0)
        self.assertNotIn("challenge", json.dumps(result))
        self.assertIsNone(result["requirements"])
        post.assert_not_called()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_unobserved_link_cannot_be_executed(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, links=[{"text": "Ver", "url": "https://example.com/loan"}])
        post.return_value.json.return_value = model_response("FOLLOW_LINK", link=999)
        result = explore(MagicMock(), url, 3000, 12)
        self.assertEqual(result["status"], "INVALID_DECISION")
        inspect.assert_called_once()
        post.assert_called_once()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_fake_field_and_empty_form_cannot_be_claimed(self, inspect, post):
        inspect.return_value = page("https://example.com/", fields=[field("Correo")], buttons=["Enviar"])
        post.return_value.json.return_value = model_response("PREQUALIFICATION_FOUND", fields=[{"id": 2, "kind": "email"}])
        result = explore(MagicMock(), "https://example.com/", 3000, 12)
        self.assertEqual(result["status"], "INVALID_DECISION")
        self.assertEqual(result["observed_fields"], [])

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_page_limit_at_three(self, inspect, post):
        urls = [f"https://example.com/{i}" for i in range(4)]
        inspect.side_effect = [page(urls[i], links=[{"text": "Siguiente", "url": urls[i+1]}])
                               for i in range(3)]
        post.return_value.json.return_value = model_response("FOLLOW_LINK", link=1)
        result = explore(MagicMock(), urls[0], 3000, 12)
        self.assertEqual(result["status"], "PAGE_LIMIT")
        self.assertEqual(inspect.call_count, 3)
        self.assertEqual(post.call_count, 3)
        self.assertEqual(result["api_requests"], 3)

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_outside_scope_redirect_not_interpreted(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, final="https://other.example/")
        result = explore(MagicMock(), url, 3000, 12)
        self.assertEqual(result["status"], "OUT_OF_SCOPE")
        post.assert_not_called()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_redirect_back_does_not_repeat_decision(self, inspect, post):
        home = "https://example.com/"
        next_url = "https://example.com/next"
        inspect.side_effect = [page(home, links=[{"text": "Siguiente", "url": next_url}]),
                               page(next_url, final=home)]
        post.return_value.json.return_value = model_response("FOLLOW_LINK", link=1)
        result = explore(MagicMock(), home, 3000, 12)
        self.assertEqual(result["status"], "ALREADY_VISITED")
        post.assert_called_once()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_incomplete_response_stops_without_retry(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url)
        post.return_value.json.return_value = model_response("STOP", status="incomplete")
        result = explore(MagicMock(), url, 3000, 12)
        self.assertEqual(result["status"], "MODEL_INCOMPLETE")
        post.assert_called_once()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_invalid_classification_stops_before_checklist(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, fields=[field("Correo"), field("Publicidad", "checkbox")],
                                    buttons=["Consultar"])
        for choices in (
            [{"id": 1, "kind": "invented"}],
            [{"id": 1, "kind": "email"}, {"id": 1, "kind": "phone"}],
            [{"id": 2, "kind": "phone"}, {"id": 1, "kind": "email"}],
            [{"id": 1, "kind": []}],
        ):
            with self.subTest(choices=choices):
                post.return_value.json.return_value = model_response("PREQUALIFICATION_FOUND", fields=choices)
                result = explore(MagicMock(), url, 3000, 12)
                self.assertEqual(result["status"], "INVALID_DECISION")
                self.assertIsNone(result["requirements"])

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_unsupported_form_claims_never_build_requirements(self, inspect, post):
        url = "https://example.com/"
        cases = [
            ([field("Clave", "password")], ["Consultar"], "authentication", "AUTHENTICATION_PRESENT"),
            ([field("Clave", "password")], ["Consultar"], "email", "AUTHENTICATION_PRESENT"),
            ([field("Código")], ["Continuar"], "authentication", "AUTHENTICATION_PRESENT"),
            ([field("DNI"), field("Clave", "password")], ["Ingresar"], "document_number", "AUTHENTICATION_PRESENT"),
            ([field("Correo")], ["Consultar"], "other", "NO_USABLE_FIELDS"),
            ([field("Correo", disabled=True)], ["Consultar"], "email", "NO_USABLE_FIELDS"),
            ([field("Documento", "file")], ["Consultar"], "document_number", "NO_USABLE_FIELDS"),
            ([field("Buscar", "search")], ["Consultar"], "document_number", "NO_USABLE_FIELDS"),
            ([field("Correo")], [], "email", "NO_VISIBLE_BUTTON"),
        ]
        for fields, buttons, kind, problem in cases:
            with self.subTest(fields=fields, buttons=buttons, kind=kind):
                inspect.return_value = page(url, fields=fields, buttons=buttons)
                post.return_value.json.return_value = model_response(
                    "PREQUALIFICATION_FOUND", fields=[{"id": 1, "kind": kind}])
                result = explore(MagicMock(), url, 3000, 12)
                self.assertEqual(result["status"], "INSUFFICIENT_FORM_EVIDENCE")
                self.assertIsNone(result["source"])
                self.assertIsNone(result["requirements"])
                self.assertEqual(result["api_requests"], 1)
                model = result["steps"][0]["model"]
                self.assertNotIn("decision", model)
                self.assertEqual(model["evidence_error"], problem)
                self.assertEqual(model["rejected_decision"]["reason"], "Prueba")

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_prequalification_with_unlisted_button_label(self, inspect, post):
        # Synthetic labels and the same field types as the previously observed
        # prequalification flow. No dependency on a particular live lender.
        url = "https://example.com/"
        inspect.return_value = page(url, fields=[
            field("", "select-one", options=["DNI", "RUC", "C.E."]),
            field("Nro de documento"), field("Ingresa tu correo", "email"),
            field("Ingresa tu celular", "tel"), field("Política de publicidad", "checkbox"),
        ], buttons=["Ver mi oferta"])
        post.return_value.json.return_value = model_response("PREQUALIFICATION_FOUND", fields=[
            {"id": 1, "kind": "document_type"}, {"id": 2, "kind": "document_number"},
            {"id": 3, "kind": "email"}, {"id": 4, "kind": "phone"}, {"id": 5, "kind": "marketing"},
        ])
        result = explore(MagicMock(), url, 3000, 12, available=["email"])
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual([f["kind"] for f in result["requirements"]["missing_data"]],
                         ["document_type", "document_number", "phone"])
        self.assertEqual(result["requirements"]["available_data"][0]["kind"], "email")
        self.assertEqual(result["requirements"]["ignored_marketing"][0]["kind"], "marketing")
        self.assertFalse(result["submitted"])
        self.assertEqual(result["api_requests"], 1)
        post.assert_called_once()

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_model_stop_on_noncredit_form_is_not_overridden(self, inspect, post):
        url = "https://example.com/"
        for button in ("Suscribirse", "Enviar mensaje", "Iniciar sesión"):
            with self.subTest(button=button):
                result_page = page(url, fields=[field("Correo")], buttons=[button])
                result_page["document"]["text_excerpt"] = "Información general"
                inspect.return_value = result_page
                post.return_value.json.return_value = model_response("STOP")
                result = explore(MagicMock(), url, 3000, 12)
                self.assertEqual(result["status"], "STOP")
                self.assertIsNone(result["requirements"])
                self.assertEqual(result["api_requests"], 1)

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_empty_form_or_contact_as_simulator_is_insufficient(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, fields=[field("Correo")], buttons=["Consultar"])
        for action, fields in [
            ("APPLICATION_FOUND", []),
            ("SIMULATOR_FOUND", [{"id": 1, "kind": "email"}]),
        ]:
            post.return_value.json.return_value = model_response(action, fields=fields)
            result = explore(MagicMock(), url, 3000, 12)
            self.assertEqual(result["status"], "INSUFFICIENT_FORM_EVIDENCE")
            self.assertIsNone(result["requirements"])

    @patch("agent_service.credit.decision.httpx.post")
    @patch("agent_service.credit.flow.ReadSession.read")
    def test_simulator_uses_objective_without_personal_data(self, inspect, post):
        url = "https://example.com/"
        inspect.return_value = page(url, fields=[field("Monto", "number"), field("Plazo", "number"),
                                                 field("Correo")])
        post.return_value.json.return_value = model_response("SIMULATOR_FOUND", fields=[
            {"id": 1, "kind": "amount"}, {"id": 2, "kind": "term"}, {"id": 3, "kind": "email"},
        ])
        result = explore(MagicMock(), url, 3000, 12)
        self.assertEqual(result["status"], "SIMULATOR_FOUND")
        self.assertEqual(result["requirements"]["missing_data"], [])
        self.assertEqual([f["kind"] for f in result["requirements"]["available_data"]], ["amount", "term"])
        self.assertEqual(result["requirements"]["manual_review"][0]["kind"], "email")
        post.assert_called_once()

    def test_dedup_and_scope(self):
        home = "https://www.example.com/"
        document = {"links": [{"text": "Inicio", "url": home + "#menu"},
                              {"text": "A", "url": "https://apply.example.com/loan?utm_source=a"},
                              {"text": "B", "url": "https://apply.example.com/loan?utm_source=b"},
                              {"text": "C", "url": "https://example.com.evil.org/"},
                              {"text": "PDF", "url": "https://example.com/terms.pdf"},
                              {"text": "HTTP", "url": "http://example.com/loan"}]}
        links = available_links(document, "example.com", {visit_key(home)})
        self.assertEqual([link["text"] for link in links], ["A"])


class DiscoveryIntegrationTests(unittest.TestCase):
    def found(self, status="CANDIDATES_FOUND", tokens=100):
        return {"status": status, "api_requests": 1, "total_tokens": tokens,
                "candidates": [{"url": "https://example.com/one", "title": "Uno"},
                               {"url": "https://example.net/two", "title": "Dos"}]}

    def test_one_search_selected_citation_and_combined_cost(self):
        discover = MagicMock(return_value=self.found())
        read = MagicMock(return_value=page("https://example.net/two"))
        judge = MagicMock(return_value={"decision": {"action": "STOP", "link_id": None,
                          "fields": [], "reason": "Prueba"}, "api_requests": 1, "total_tokens": 50})
        result = discover_and_explore(MagicMock(), 3000, 12, lambda candidates: 2,
                                      search_fn=discover, read_page=read, judge=judge)
        discover.assert_called_once_with(3000, 12)
        read.assert_called_once_with("https://example.net/two")
        judge.assert_called_once()
        self.assertEqual(result["api_requests"], 2)
        self.assertEqual(result["total_tokens"], 150)
        self.assertEqual(result["selected_url"], "https://example.net/two")
        self.assertFalse(result["execution_enabled"])

    def test_partial_search_cancel_and_invalid_selection_never_navigate(self):
        read, judge = MagicMock(), MagicMock()
        for status, selection, expected in (
                ("PROVIDER_INCOMPLETE", 1, "PROVIDER_INCOMPLETE"),
                ("CANDIDATES_FOUND", None, "CANCELLED"),
                ("CANDIDATES_FOUND", 999, "INVALID_SELECTION")):
            with self.subTest(status=status, selection=selection):
                select = MagicMock(return_value=selection)
                result = discover_and_explore(MagicMock(), 3000, 12, select,
                    search_fn=lambda *_: self.found(status), read_page=read, judge=judge)
                self.assertEqual(result["status"], expected)
                self.assertIsNone(result["research"])
                if status == "PROVIDER_INCOMPLETE":
                    select.assert_not_called()
        read.assert_not_called()
        judge.assert_not_called()

    def test_live_flow_rejects_form_callback(self):
        with self.assertRaises(ValueError):
            explore(MagicMock(), "https://example.com/", 3000, 12, on_form=MagicMock())

    def test_unknown_token_usage_stays_unknown(self):
        read = MagicMock(return_value=page("https://example.com/one", status="HTTP_FORBIDDEN"))
        result = discover_and_explore(MagicMock(), 3000, 12, lambda _: 1,
                    search_fn=lambda *_: self.found(tokens=None), read_page=read)
        self.assertEqual(result["status"], "HTTP_FORBIDDEN")
        self.assertEqual(result["api_requests"], 1)
        self.assertIsNone(result["total_tokens"])


class CandidateRankingTests(unittest.TestCase):
    def test_rank_filter_and_group_without_lender_directory(self):
        urls = [
            ("https://www.alpha.com.pe/", "Préstamo personal"),
            ("https://products.alpha.com.pe/pre-aprobado?utm_source=search", "Consulta tu oferta"),
            ("https://products.alpha.com.pe/pre-aprobado?utm_source=other", "Consulta tu oferta"),
            ("https://beta.pe/solicita", "Solicita tu crédito"),
            ("https://gamma.pe/archivo%2EPDF?download=1", "Consulta preaprobada"),
            ("https://delta.pe/personal", "Préstamo personal"),
            ("http://bad.pe/consulta", "Consulta"),
        ]
        candidates, counts = rank_candidates([{"url": url, "title": title} for url, title in urls])
        self.assertEqual([c["url"] for c in candidates], [urls[i][0] for i in (1, 3, 5)])
        self.assertEqual(counts, {"documents": 1, "invalid_urls": 1,
                                  "duplicate_urls": 1, "duplicate_sites": 1})

    @patch("builtins.input", return_value="s")
    @patch("builtins.print")
    def test_review_menu_approves_all_six(self, _print, _input):
        candidates = [{"url": f"https://entity{i}.pe/"} for i in range(6)]
        self.assertEqual(_select_candidate(candidates), [1, 2, 3, 4, 5, 6])


class BatchFlowTests(unittest.TestCase):
    def candidates(self, n=3):
        return {"status": "CANDIDATES_FOUND", "api_requests": 1, "total_tokens": 100,
                "candidates": [{"url": f"https://entity{i}.pe/consultar",
                                "title": "Consulta pública"} for i in range(n)]}

    def decision(self, action, link_id=None, choices=None):
        return {"api_requests": 1, "total_tokens": 50,
                "decision": {"action": action, "link_id": link_id, "fields": choices or [],
                             "reason": "Prueba"}}

    def test_forbidden_fallback_and_stop_at_form(self):
        found = self.candidates()
        urls = [c["url"] for c in found["candidates"]]
        discover = MagicMock(return_value=found)
        read = MagicMock(side_effect=[
            page(urls[0], status="HTTP_FORBIDDEN"),
            page(urls[1], fields=[field("Correo")], buttons=["Consultar"]),
        ])
        judge = MagicMock(return_value=self.decision("PREQUALIFICATION_FOUND",
                          choices=[{"id": 1, "kind": "email"}]))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                                      search_fn=discover, read_page=read, judge=judge)
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(result["stop_reason"], "EVIDENCE_FOUND")
        self.assertEqual(result["selected_url"], urls[1])
        self.assertEqual([attempt["status"] for attempt in result["attempts"]],
                         ["HTTP_FORBIDDEN", "PREQUALIFICATION_FOUND"])
        self.assertEqual(result["pages_attempted"], 2)
        self.assertEqual(result["decision_requests"], 1)
        self.assertEqual(result["api_requests"], 2)
        self.assertEqual(result["total_tokens"], 150)
        self.assertFalse(result["submitted"])
        discover.assert_called_once()
        judge.assert_called_once()
        self.assertEqual([call.args[0] for call in read.call_args_list], urls[:2])

    def test_integrated_fill_uses_existing_budget_and_stops_at_form(self):
        found = self.candidates()
        urls = [c["url"] for c in found["candidates"]]
        discover = MagicMock(return_value=found)
        runner = MagicMock(side_effect=[
            {"status": "HTTP_FORBIDDEN", "source": None, "pages_attempted": 1,
             "api_requests": 0, "total_tokens": 0},
            {"status": "FILLED_PENDING_REVIEW", "research_status": "PREQUALIFICATION_FOUND",
             "source": urls[1], "pages_attempted": 2, "api_requests": 2, "total_tokens": 500},
        ])
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                                     search_fn=discover, candidate_runner=runner)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(result["pending_candidate_indices"], [3])
        self.assertEqual(result["api_requests"], 3)
        self.assertEqual(result["total_tokens"], 600)
        self.assertEqual(result["remaining_budget"], {"pages": 3, "decisions": 2})
        self.assertFalse(result["submitted"])
        self.assertEqual([call.args[1] for call in runner.call_args_list], urls[:2])
        discover.assert_called_once()

    def test_insufficient_evidence_falls_through_without_retries(self):
        found = self.candidates()
        urls = [c["url"] for c in found["candidates"]]
        read = MagicMock(side_effect=[
            page(urls[0], fields=[field("Clave", "password")], buttons=["Ingresar"]),
            page(urls[1], fields=[field("Número documento"), field("Correo")], buttons=["Consultar"]),
        ])
        judge = MagicMock(side_effect=[
            self.decision("APPLICATION_FOUND", choices=[{"id": 1, "kind": "authentication"}]),
            self.decision("PREQUALIFICATION_FOUND", choices=[
                {"id": 1, "kind": "document_number"}, {"id": 2, "kind": "email"}]),
        ])
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                        search_fn=lambda *_: found, read_page=read, judge=judge)
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(result["stop_reason"], "EVIDENCE_FOUND")
        self.assertEqual([attempt["status"] for attempt in result["attempts"]],
                         ["INSUFFICIENT_FORM_EVIDENCE", "PREQUALIFICATION_FOUND"])
        self.assertEqual(result["decision_requests"], 2)
        self.assertEqual(result["total_tokens"], 200)
        self.assertEqual(result["pending_candidate_indices"], [3])
        diag = result["attempts"][0]["diagnostic"]
        self.assertEqual(diag["evidence_error"], "AUTHENTICATION_PRESENT")
        self.assertEqual(diag["rejected_decision"]["action"], "APPLICATION_FOUND")
        self.assertEqual(diag["rejected_decision"]["reason"], "Prueba")
        self.assertEqual(read.call_count, 2)
        self.assertFalse(result["submitted"])

    def test_invalid_structure_stops_entire_batch(self):
        found = self.candidates()
        url = found["candidates"][0]["url"]
        read = MagicMock(return_value=page(url, fields=[field("Correo")], buttons=["Consultar"]))
        judge = MagicMock(return_value=self.decision("APPLICATION_FOUND",
                          choices=[{"id": 99, "kind": "email"}]))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                        search_fn=lambda *_: found, read_page=read, judge=judge)
        self.assertEqual(result["status"], "INVALID_DECISION")
        self.assertEqual(result["stop_reason"], "DECISION_ERROR")
        read.assert_called_once()
        judge.assert_called_once()

    def test_simulator_retained_without_claiming_prequalification(self):
        found = self.candidates(2)
        urls = [c["url"] for c in found["candidates"]]
        read = MagicMock(side_effect=[
            page(urls[0], fields=[field("Monto", "number"), field("Plazo", "number")]),
            page(urls[1], status="HTTP_FORBIDDEN"),
        ])
        judge = MagicMock(return_value=self.decision("SIMULATOR_FOUND", choices=[
            {"id": 1, "kind": "amount"}, {"id": 2, "kind": "term"}]))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2],
                        search_fn=lambda *_: found, read_page=read, judge=judge)
        self.assertEqual(result["status"], "SIMULATOR_FOUND")
        self.assertEqual(result["selected_url"], urls[0])
        self.assertEqual(result["stop_reason"], "AUTHORIZED_CANDIDATES_EXHAUSTED")
        self.assertEqual(len(result["attempts"]), 2)
        judge.assert_called_once()

    def test_total_decision_budget(self):
        found = self.candidates()
        def read(url):
            return page(url, links=[{"text": "Continuar", "url": url + "/next"}])
        reader = MagicMock(side_effect=read)
        judge = MagicMock(return_value=self.decision("FOLLOW_LINK", link_id=1))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                        search_fn=lambda *_: found, read_page=reader, judge=judge)
        self.assertEqual(result["status"], "NO_ACTIONABLE_CHANNEL")
        self.assertEqual(result["stop_reason"], "BUDGET_EXHAUSTED")
        self.assertEqual([a["pages_attempted"] for a in result["attempts"]], [3, 1])
        self.assertEqual(result["api_requests"], 5)
        self.assertEqual(result["decision_requests"], 4)
        self.assertEqual(result["total_tokens"], 300)
        self.assertEqual(reader.call_count, 4)
        self.assertEqual(judge.call_count, 4)

    def test_total_page_budget_includes_failed_loads(self):
        found = self.candidates()
        def read(url):
            if url.endswith("/next"):
                return page(url, status="HTTP_FORBIDDEN")
            return page(url, links=[{"text": "Consultar", "url": url + "/next"}])
        reader = MagicMock(side_effect=read)
        judge = MagicMock(return_value=self.decision("FOLLOW_LINK", link_id=1))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                        search_fn=lambda *_: found, read_page=reader, judge=judge)
        self.assertEqual(result["pages_attempted"], 6)
        self.assertEqual(result["decision_requests"], 3)
        self.assertEqual(result["status"], "NO_ACTIONABLE_CHANNEL")
        self.assertEqual(reader.call_count, 6)

    def test_provider_error_does_not_trigger_fallback(self):
        found = self.candidates()
        read = MagicMock(return_value=page(found["candidates"][0]["url"]))
        judge = MagicMock(return_value={"error": "OPENAI_HTTP_429",
                                        "api_requests": 1, "total_tokens": None})
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3],
                        search_fn=lambda *_: found, read_page=read, judge=judge)
        self.assertEqual(result["status"], "OPENAI_HTTP_429")
        self.assertEqual(result["stop_reason"], "DECISION_ERROR")
        self.assertIsNone(result["total_tokens"])
        read.assert_called_once()
        judge.assert_called_once()

    def test_only_approved_candidates_are_read(self):
        found = self.candidates()
        read = MagicMock(side_effect=lambda url: page(url, status="HTTP_FORBIDDEN"))
        result = discover_and_explore(None, 3000, 12, lambda _: [3, 1],
                       search_fn=lambda *_: found, read_page=read)
        self.assertEqual([a["url"] for a in result["attempts"]],
                         [found["candidates"][i]["url"] for i in (0, 2)])
        self.assertEqual(result["api_requests"], 1)
        self.assertEqual(result["status"], "NO_ACTIONABLE_CHANNEL")
        self.assertEqual(result["candidate_counts"]["not_authorized"], 1)
        self.assertEqual(result["candidate_counts"]["pending_authorized"], 0)
        self.assertEqual(result["authorized_candidate_indices"], [1, 3])

    def test_invalid_batch_and_documents_only_do_not_navigate(self):
        read = MagicMock()
        for selection in ([1, 1], [1, 2, 3, 4], [True], [], [4]):
            result = discover_and_explore(None, 3000, 12, lambda _: selection,
                           search_fn=lambda *_: self.candidates(), read_page=read)
            self.assertEqual(result["status"], "INVALID_SELECTION")
        found = self.candidates(0)
        found["candidates"] = [{"url": "https://example.pe/document.pdf"}]
        select = MagicMock()
        result = discover_and_explore(None, 3000, 12, select,
                       search_fn=lambda *_: found, read_page=read)
        self.assertEqual(result["status"], "NO_REVIEWABLE_CANDIDATES")
        self.assertEqual(result["excluded_candidates"]["documents"], 1)
        select.assert_not_called()
        read.assert_not_called()


    def test_reproduces_two_forbidden_timeout_and_later_form(self):
        found = self.candidates(5)
        urls = [c["url"] for c in found["candidates"]]
        search = MagicMock(return_value=found)
        read = MagicMock(side_effect=[
            page(urls[0], status="HTTP_FORBIDDEN"),
            page(urls[1], status="HTTP_FORBIDDEN"),
            page(urls[2], links=[{"text": "Continuar", "url": urls[2] + "/next"}]),
            page(urls[2] + "/next", status="NAVIGATION_TIMEOUT"),
            page(urls[3], status="HTTP_FORBIDDEN"),
            page(urls[4], fields=[field("Correo")], buttons=["Consultar"]),
        ])
        judge = MagicMock(side_effect=[
            self.decision("FOLLOW_LINK", link_id=1),
            self.decision("PREQUALIFICATION_FOUND", choices=[{"id": 1, "kind": "email"}]),
        ])
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3, 4, 5],
                        search_fn=search, read_page=read, judge=judge)
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(result["selected_url"], urls[4])
        self.assertEqual(result["stop_reason"], "EVIDENCE_FOUND")
        self.assertEqual(result["candidate_counts"], {
            "discovered": 5, "reviewable": 5, "authorized": 5, "attempted": 5,
            "pending_authorized": 0, "not_authorized": 0})
        self.assertEqual(result["remaining_budget"], {"pages": 0, "decisions": 2})
        self.assertEqual(result["pages_attempted"], 6)
        self.assertEqual(result["api_requests"], 3)
        self.assertEqual(result["total_tokens"], 200)
        self.assertEqual(result["pending_candidate_indices"], [])
        self.assertEqual([a["candidate_index"] for a in result["attempts"]], [1, 2, 3, 4, 5])
        search.assert_called_once_with(3000, 12)
        self.assertEqual(read.call_count, 6)
        self.assertEqual(judge.call_count, 2)
        self.assertFalse(result["submitted"])

    def test_six_destinations_reserve_last_page_for_later_form(self):
        found = self.candidates(6)
        urls = [c["url"] for c in found["candidates"]]
        read = MagicMock(side_effect=[
            page(urls[0], status="HTTP_FORBIDDEN"),
            page(urls[1], status="HTTP_FORBIDDEN"),
            page(urls[2], links=[{"text": "Continuar", "url": urls[2] + "/next"}]),
            page(urls[3], status="HTTP_FORBIDDEN"),
            page(urls[4], status="HTTP_ERROR"),
            page(urls[5], fields=[field("Correo")], buttons=["Consultar"]),
        ])
        discover = MagicMock(return_value=found)
        judge = MagicMock(side_effect=[
            self.decision("FOLLOW_LINK", link_id=1),
            self.decision("PREQUALIFICATION_FOUND", choices=[{"id": 1, "kind": "email"}]),
        ])
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3, 4, 5, 6],
                        search_fn=discover, read_page=read, judge=judge)
        self.assertEqual(result["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(result["selected_url"], urls[5])
        self.assertEqual(result["stop_reason"], "EVIDENCE_FOUND")
        self.assertEqual(result["candidate_counts"]["attempted"], 6)
        self.assertEqual(result["pending_candidate_indices"], [])
        self.assertEqual(result["remaining_budget"], {"pages": 0, "decisions": 2})
        self.assertEqual(result["pages_attempted"], 6)
        self.assertEqual(result["decision_requests"], 2)
        self.assertEqual(result["api_requests"], 3)
        self.assertEqual(result["total_tokens"], 200)
        self.assertEqual([call.args[0] for call in read.call_args_list], urls)
        discover.assert_called_once()
        self.assertFalse(result["submitted"])

    def test_six_forbidden_candidates_use_no_decisions(self):
        found = self.candidates(6)
        read = MagicMock(side_effect=lambda url: page(url, status="HTTP_FORBIDDEN"))
        judge = MagicMock()
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3, 4, 5, 6],
                        search_fn=lambda *_: found, read_page=read, judge=judge)
        self.assertEqual(result["candidate_counts"]["attempted"], 6)
        self.assertEqual(result["remaining_budget"], {"pages": 0, "decisions": 4})
        self.assertEqual(result["stop_reason"], "AUTHORIZED_CANDIDATES_EXHAUSTED")
        self.assertEqual(result["status"], "NO_ACTIONABLE_CHANNEL")
        self.assertEqual(result["api_requests"], 1)
        judge.assert_not_called()

    def test_budget_exhaustion_reports_unvisited_authorized_candidates(self):
        found = self.candidates(6)
        reader = MagicMock(side_effect=lambda url: page(url,
                             links=[{"text": "Continuar", "url": url + "/next"}]))
        judge = MagicMock(return_value=self.decision("FOLLOW_LINK", link_id=1))
        result = discover_and_explore(None, 3000, 12, lambda _: [1, 2, 3, 4, 5, 6],
                        search_fn=lambda *_: found, read_page=reader, judge=judge)
        self.assertEqual(result["stop_reason"], "BUDGET_EXHAUSTED")
        self.assertEqual(result["remaining_budget"], {"pages": 2, "decisions": 0})
        self.assertEqual(result["authorized_candidate_indices"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(result["pending_candidate_indices"], [5, 6])
        self.assertEqual(result["candidate_counts"]["attempted"], 4)
        self.assertEqual(result["candidate_counts"]["pending_authorized"], 2)
        self.assertEqual(reader.call_count, 4)
        self.assertEqual(judge.call_count, 4)

