"""Offline form policy and rendered DOM regression tests."""
import os
from collections import Counter
import unittest
from unittest.mock import MagicMock, create_autospec, patch

from playwright.sync_api import ElementHandle, sync_playwright

from ..form import DEMOS, DEMO_VALUES, _capture, _fill, _matches, _mismatch, _write, fill_public_test, run_demo
from ..flow import run_demo_flow, run_public_fill_test
from ..browser import ReadSession


def choice(*kinds):
    return {"action": "PREQUALIFICATION_FOUND", "link_id": None,
            "fields": [{"id": i, "kind": kind} for i, kind in enumerate(kinds, 1)],
            "reason": "Fixture"}


class FormPolicyTests(unittest.TestCase):
    def test_external_page_refused_before_any_interaction(self):
        page = MagicMock(url="https://example.invalid/")
        result = _fill(page, None, {}, {}, DEMO_VALUES)
        self.assertEqual(result["status"], "OFFLINE_ONLY")
        self.assertFalse(result["submitted"])
        self.assertEqual(page.method_calls, [])

    def test_invalid_decision_and_unrecognized_values_stop(self):
        page = MagicMock(url="about:blank")
        result = _fill(page, None, {}, {}, DEMO_VALUES)
        self.assertEqual(result["status"], "INVALID_DECISION")
        result = _fill(page, None, {}, {}, {"consent": "true"})
        self.assertEqual(result["status"], "INVALID_DEMO_VALUES")
        self.assertEqual(page.method_calls, [])


    @patch("agent_service.credit.form._fill_pinned")
    def test_live_test_never_writes_if_network_freeze_fails(self, fill):
        session = MagicMock()
        session.freeze.return_value = False
        observation = {"fields": [{"id": 1, "type": "email", "disabled": False}], "buttons": ["Consultar"]}
        result = fill_public_test(session, "https://example.com/", None, observation, choice("email"), 3000, 12)
        self.assertEqual(result["status"], "NETWORK_FREEZE_FAILED")
        self.assertFalse(result["submitted"])
        fill.assert_not_called()

    @patch("agent_service.credit.form._fill_pinned", return_value={"status": "FILLED_PENDING_REVIEW"})
    def test_live_test_only_passes_synthetic_values_after_freeze(self, fill):
        session = MagicMock()
        session.freeze.return_value = True
        session.blocked = Counter()
        observation = {"fields": [{"id": 1, "type": "email", "disabled": False}], "buttons": ["Consultar"]}
        url = "https://example.com/"
        snapshot = object()
        decision = choice("email")

        def verify(*args):
            session.freeze.assert_called_once_with(url)
            self.assertEqual(args, (session.page, snapshot, observation, decision,
                                    {**DEMO_VALUES, "amount": "3000", "term": "12"}, url))
            return {"status": "FILLED_PENDING_REVIEW"}

        fill.side_effect = verify
        result = fill_public_test(session, url, snapshot, observation, decision, 3000, 12)
        self.assertTrue(result["network_frozen"])
        self.assertTrue(result["synthetic_data"])
        fill.assert_called_once()

    @patch("agent_service.credit.form.fill_public_test")
    @patch("agent_service.credit.form.capture_document")
    @patch("agent_service.credit.flow.ReadSession")
    def test_public_mode_cancellation_keeps_same_observation_and_never_fills(self, session_cls, capture, fill):
        session = session_cls.return_value.__enter__.return_value
        url = "https://example.com/"
        session.page.url = url
        session.read.return_value = {"status": "PAGE_READ", "final_url": url, "http_status": 200}
        snapshot = MagicMock()
        document = {"fields": [{"label": "Correo", "type": "email", "required": True, "disabled": False}],
                    "links": [], "buttons": ["Consultar"]}
        capture.return_value = snapshot, document
        judge = MagicMock(return_value={"decision": choice("email"), "api_requests": 1, "total_tokens": 100})
        confirm = MagicMock(return_value=False)
        result = run_public_fill_test(None, url, 3000, 12, confirm, judge=judge)
        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["research_status"], "PREQUALIFICATION_FOUND")
        self.assertFalse(result["submitted"])
        self.assertFalse(result["execution_enabled"])
        session.read.assert_called_once_with(url)
        capture.assert_called_once_with(session.page)
        snapshot.dispose.assert_called_once()
        confirm.assert_called_once()
        fill.assert_not_called()
        judge.assert_called_once()
        session_cls.return_value.__exit__.assert_called_once()

    @patch("agent_service.credit.form.fill_public_test", return_value={"status": "FILLED_PENDING_REVIEW"})
    @patch("agent_service.credit.form.capture_document")
    @patch("agent_service.credit.flow.ReadSession")
    def test_public_mode_uses_the_same_pinned_snapshot_after_confirmation(self, session_cls, capture, fill):
        session = session_cls.return_value.__enter__.return_value
        url = "https://example.com/"
        session.page.url = url
        session.read.return_value = {"status": "PAGE_READ", "final_url": url, "http_status": 200}
        snapshot = MagicMock()
        document = {"fields": [{"label": "Correo", "type": "email", "required": True, "disabled": False}],
                    "links": [], "buttons": ["Consultar"]}
        capture.return_value = snapshot, document
        decision = choice("email")
        judge = MagicMock(return_value={"decision": decision, "api_requests": 1, "total_tokens": 100})
        confirm = MagicMock(return_value=True)
        result = run_public_fill_test(None, url, 3000, 12, confirm, judge=judge)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(result["api_requests"], 1)
        self.assertEqual(result["total_tokens"], 100)
        self.assertFalse(result["submitted"])
        fill.assert_called_once_with(session, url, snapshot, judge.call_args.args[0], decision, 3000, 12)
        session.read.assert_called_once_with(url)
        snapshot.dispose.assert_called_once()
        session_cls.return_value.__exit__.assert_called_once()


    def test_fixture_submit_never_clicks_a_public_page_or_without_confirmation(self):
        from ..submission import submit_demo
        ready = {"status": "FILLED_PENDING_REVIEW"}
        page = MagicMock(url="https://example.invalid/")
        confirm = MagicMock(return_value=True)
        self.assertEqual(submit_demo(page, None, ready, confirm)["status"], "DEMO_NOT_READY")
        confirm.assert_not_called()
        page.locator.assert_not_called()
        page.url = "about:blank"
        confirm.return_value = False
        self.assertEqual(submit_demo(page, None, ready, confirm)["status"], "CANCELLED")
        page.locator.assert_not_called()

    @patch("agent_service.credit.submission._unchanged", return_value=True)
    def test_fixture_submit_counts_only_confirmed_receipt(self, unchanged):
        from ..submission import submit_demo
        ready = {"status": "FILLED_PENDING_REVIEW"}
        page = MagicMock(url="about:blank")
        button = page.locator.return_value
        button.count.return_value = 1
        button.is_enabled.return_value = True
        page.evaluate.return_value = "DEMO_RECEIVED"
        result = submit_demo(page, None, ready, lambda: True)
        self.assertTrue(result["fixture_submitted"])
        self.assertFalse(result["submitted"])
        button.click.assert_called_once_with(timeout=2000)

    def test_phone_verification_only_accepts_identical_digits(self):
        expected = "900000000"
        self.assertTrue(_matches("phone", "(900) 000-000", expected))
        self.assertTrue(_matches("phone", "900 000 000", expected))
        self.assertFalse(_matches("phone", "+51 900000000", expected))
        self.assertFalse(_matches("phone", "900000001", expected))
        self.assertFalse(_matches("phone", "90000000", expected))
        self.assertFalse(_matches("document_number", "900 000 000", expected))
        diagnostic = _mismatch(4, "phone", "90000000", expected)
        self.assertEqual(diagnostic, {"field_id": 4, "kind": "phone", "expected_length": 9,
                                     "observed_length": 8, "observed_digits": 8})
        self.assertNotIn(expected, str(diagnostic))

    def test_phone_uses_keyboard_events_only_for_empty_control(self):
        element = create_autospec(ElementHandle, instance=True, spec_set=True)
        element.is_visible.return_value = True
        element.is_enabled.return_value = True
        element.is_editable.return_value = True
        element.input_value.return_value = ""
        self.assertIsNone(_write(element, "tel", DEMO_VALUES["phone"], "phone"))
        element.type.assert_called_once_with(DEMO_VALUES["phone"], delay=30, timeout=4000)
        element.fill.assert_not_called()
        element.reset_mock()
        element.input_value.return_value = "123456789"
        self.assertEqual(_write(element, "tel", DEMO_VALUES["phone"], "phone"), "FIELD_ALREADY_FILLED")
        element.type.assert_not_called()

    def test_nonempty_select_changes_only_if_html_default(self):
        for default in (True, False):
            with self.subTest(default=default):
                element = MagicMock()
                element.input_value.return_value = "0"
                element.evaluate.side_effect = [1, "Inicial", default]
                result = _write(element, "select-one", "DNI", "document_type")
                if default:
                    self.assertIsNone(result)
                    element.select_option.assert_called_once_with(index=1, timeout=2000)
                else:
                    self.assertEqual(result, "FIELD_ALREADY_FILLED")
                    element.select_option.assert_not_called()


class RenderedFormTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        options = {}
        if os.getenv("SARELA_TEST_CHROMIUM"):
            options["executable_path"] = os.environ["SARELA_TEST_CHROMIUM"]
        cls.browser = cls.playwright.chromium.launch(headless=True, **options)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(offline=True, service_workers="block")
        self.addCleanup(self.context.close)
        self.context.route("**/*", lambda route: route.abort())
        self.context.route_web_socket("**/*", lambda ws: ws.close())
        self.page = self.context.new_page()

    def load(self, html):
        self.page.set_content(html)
        snapshot, observation = _capture(self.page)
        self.addCleanup(snapshot.dispose)
        return snapshot, observation

    @patch("httpx.post")
    def test_integrated_demo_pauses_continues_in_same_document(self, post):
        def confirm(requirements):
            self.assertEqual([item["kind"] for item in requirements["missing_data"]],
                             ["document_type", "document_number"])
            self.assertEqual(requirements["available_data"][0]["kind"], "email")
            return True
        result = run_demo_flow(self.browser, 3000, 12, confirm)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(result["research"]["pages_attempted"], 2)
        self.assertEqual(len(result["research"]["continuation"]["filled_fields"]), 3)
        self.assertEqual(result["api_requests"], 0)
        self.assertEqual(result["total_tokens"], 0)
        self.assertFalse(result["submitted"])
        self.assertFalse(result["execution_enabled"])
        self.assertNotIn(DEMO_VALUES["email"], str(result))
        post.assert_not_called()

    @patch("agent_service.credit.browser.check_host", return_value=None)
    def test_live_https_fixture_fills_only_after_network_freeze(self, dns):
        url = "https://form-fixture.invalid/"
        html, kinds = DEMOS["html"]
        html += """<script>
          document.querySelector('input[name=identity]').addEventListener('input', () => {
            fetch('/attempt-get?test=fixture').catch(() => {});
            fetch('/attempt-post', {method: 'POST', body: 'fixture'}).catch(() => {});
          });
        </script>"""
        original_route = ReadSession._route
        unexpected = []

        def fixture_route(session, route):
            if session.frozen:
                original_route(session, route)
            elif route.request.url == url and route.request.method == "GET":
                route.fulfill(status=200, content_type="text/html", body=html)
            else:
                unexpected.append(route.request.method)
                route.abort()

        with patch.object(ReadSession, "_route", autospec=True, side_effect=fixture_route):
            result = run_public_fill_test(self.browser, url, 3000, 12, lambda *_: True,
                       judge=lambda _: {"decision": choice(*kinds), "api_requests": 0, "total_tokens": 0})
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertTrue(result["continuation"]["network_frozen"])
        self.assertEqual(len(result["continuation"]["filled_fields"]), 3)
        self.assertFalse(result["submitted"])
        self.assertFalse(result["execution_enabled"])
        self.assertNotIn(DEMO_VALUES["email"], str(result))
        self.assertEqual(unexpected, [])

    def test_offline_demo_submission_requires_second_confirmation(self):
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                result = run_demo_flow(self.browser, 3000, 12, lambda _: True,
                                       confirm_submit=lambda: allowed)
                self.assertEqual(result["status"], "DEMO_RECEIVED" if allowed else "CANCELLED")
                self.assertEqual(result["fixture_submitted"], allowed)
                self.assertFalse(result["submitted"])
                self.assertEqual(result["api_requests"], 0)
                self.assertEqual(result["blocked_requests"], 0)

    def test_cancelled_demo_never_fills(self):
        result = run_demo_flow(self.browser, 3000, 12, lambda _: False)
        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["research"]["continuation"]["filled_fields"], [])
        self.assertFalse(result["submitted"])

    def test_three_demo_scenarios(self):
        for scenario in DEMOS:
            with self.subTest(scenario=scenario):
                result = run_demo(self.browser, scenario)
                self.assertFalse(result["submitted"])
                self.assertFalse(result["execution_enabled"])
                self.assertEqual(result["api_requests"], 0)
                if scenario == "progressive":
                    self.assertEqual(result["status"], "FORM_CHANGED")
                    self.assertEqual(len(result["attempted_fields"]), 1)
                    self.assertEqual(result["filled_fields"], [])
                    self.assertIn("Correo adicional", [f["label"] for f in result["current_fields"]])
                else:
                    self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
                    self.assertEqual(len(result["filled_fields"]), 3)

    def test_native_fill_verifies_values_but_never_touches_consents_or_submits(self):
        html, kinds = DEMOS["html"]
        snapshot, observation = self.load(html + """<script>
          window.submissions = 0;
          document.querySelector('form').addEventListener('submit', event => {
            event.preventDefault(); window.submissions++;
          });
        </script>""")
        result = _fill(self.page, snapshot, observation, choice(*kinds), DEMO_VALUES)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(self.page.locator("select").input_value(), "d1")
        self.assertEqual(self.page.locator("input[name=identity]").input_value(), DEMO_VALUES["document_number"])
        self.assertEqual(self.page.locator("input[type=email]").input_value(), DEMO_VALUES["email"])
        self.assertEqual(self.page.locator("input:checked").count(), 0)
        self.assertEqual(self.page.evaluate("window.submissions"), 0)
        self.assertNotIn(DEMO_VALUES["email"], str(result))
        self.assertNotIn(DEMO_VALUES["document_number"], str(result))

    def test_mismatched_observation_refused(self):
        snapshot, observation = self.load('<input aria-label="Correo"><button>Consultar</button>')
        observation["fields"][0]["label"] = "Otro campo"
        result = _fill(self.page, snapshot, observation, choice("email"), DEMO_VALUES)
        self.assertEqual(result["status"], "OBSERVATION_MISMATCH")
        self.assertEqual(self.page.locator("input").input_value(), "")

    def test_replaced_element_with_identical_metadata_refused(self):
        snapshot, observation = self.load('<input aria-label="Correo"><button>Consultar</button>')
        self.page.evaluate("""() => {
            const field = document.querySelector('input');
            field.replaceWith(field.cloneNode(true));
        }""")
        result = _fill(self.page, snapshot, observation, choice("email"), DEMO_VALUES)
        self.assertEqual(result["status"], "FORM_CHANGED")
        self.assertEqual(self.page.locator("input").input_value(), "")

    def test_unsupported_secret_and_conflicting_existing_values_not_overwritten(self):
        snapshot, observation = self.load('<input type="password" aria-label="Clave"><button>Consultar</button>')
        result = _fill(self.page, snapshot, observation, choice("document_number"), DEMO_VALUES)
        self.assertEqual(result["status"], "MANUAL_REVIEW_REQUIRED")
        self.assertEqual(self.page.locator("input").input_value(), "")
        snapshot, observation = self.load('<input aria-label="Correo" value="existing@example.invalid"><button>Consultar</button>')
        result = _fill(self.page, snapshot, observation, choice("email"), DEMO_VALUES)
        self.assertEqual(result["status"], "FIELD_ALREADY_FILLED")
        self.assertEqual(self.page.locator("input").input_value(), "existing@example.invalid")

    def test_ambiguous_choice_and_duplicate_kind_never_guess(self):
        snapshot, observation = self.load("""<select aria-label="Tipo">
          <option value="">Elige</option><option value="1">DNI</option><option value="2">DNI</option>
        </select><button>Consultar</button>""")
        result = _fill(self.page, snapshot, observation, choice("document_type"), DEMO_VALUES)
        self.assertEqual(result["status"], "OPTION_UNAVAILABLE")
        self.assertEqual(self.page.locator("select").input_value(), "")
        snapshot, observation = self.load('<input aria-label="Email"><input aria-label="Otro email"><button>Consultar</button>')
        result = _fill(self.page, snapshot, observation, choice("email", "email"), DEMO_VALUES)
        self.assertEqual(result["status"], "AMBIGUOUS_DUPLICATE_KIND")
        self.assertEqual(self.page.locator("input").first.input_value(), "")

    def test_native_select_with_nonempty_default_can_be_changed(self):
        snapshot, observation = self.load("""<select aria-label="Tipo documento">
          <option value="0" selected>Tipo documento</option>
          <option value="1">DNI</option><option value="2">RUC</option>
        </select><button>Consultar</button>""")
        result = _fill(self.page, snapshot, observation, choice("document_type"), DEMO_VALUES)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(self.page.locator("select").input_value(), "1")

    def test_nondefault_select_is_not_overwritten(self):
        snapshot, observation = self.load("""<select aria-label="Tipo documento">
          <option value="0" selected>Tipo documento</option>
          <option value="1">DNI</option><option value="2">RUC</option>
        </select><button>Consultar</button>
        <script>document.querySelector('select').value = '2';</script>""")
        result = _fill(self.page, snapshot, observation, choice("document_type"), DEMO_VALUES)
        self.assertEqual(result["status"], "FIELD_ALREADY_FILLED")
        self.assertEqual(self.page.locator("select").input_value(), "2")

    def test_phone_mask_observes_keyboard_events_and_preserves_digits(self):
        snapshot, observation = self.load("""<input type="tel" aria-label="Celular">
          <button>Consultar</button><script>
          const phone = document.querySelector('input');
          let keys = 0;
          phone.addEventListener('keydown', () => keys++);
          phone.addEventListener('input', () => {
            if (keys === 0) { phone.value = ''; return; }
            if (phone.value.length === 9) {
              phone.value = phone.value.slice(0, 3) + ' ' + phone.value.slice(3, 6)
                            + ' ' + phone.value.slice(6);
            }
          });
          </script>""")
        result = _fill(self.page, snapshot, observation, choice("phone"), DEMO_VALUES)
        self.assertEqual(result["status"], "FILLED_PENDING_REVIEW")
        self.assertEqual(self.page.locator("input").input_value(), "900 000 000")
        self.assertTrue(result["filled_fields"][0]["verified"])

    def test_value_changed_after_fill_is_not_success(self):
        snapshot, observation = self.load("""<input aria-label="Correo" id="mail">
          <button>Consultar</button><script>
          document.querySelector('#mail').addEventListener('input', e => {
            e.target.value = 'altered';
          });
        </script>""")
        result = _fill(self.page, snapshot, observation, choice("email"), DEMO_VALUES)
        self.assertEqual(result["status"], "VALUE_MISMATCH")
        self.assertEqual(result["filled_fields"], [])
        self.assertEqual(result["mismatch"]["kind"], "email")
        self.assertEqual(result["mismatch"]["observed_length"], len("altered"))
        self.assertNotIn("altered", str(result))
