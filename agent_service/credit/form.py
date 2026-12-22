"""Form-filling probes. Only fictitious data, never submit or consent."""
import argparse
import json
import re

from playwright.sync_api import Error, sync_playwright

from .browser import FIELD_SCAN_JS, observe
from .decision import FORM_ACTIONS, compact_observation, validate_decision
from .requirements import OBJECTIVE_KINDS, PROFILE_KINDS, build_requirements

# Native controls only in this phase. No checkboxes, passwords, file inputs,
# custom widgets, or clicks on buttons.
FILLABLE = {"text", "email", "tel", "number", "date", "textarea", "select-one"}
WAIT_MS = 200


def capture_document(page):
    """Pin the actual DOM elements and their observed descriptors, not selectors."""
    snapshot = page.evaluate_handle(FIELD_SCAN_JS)
    try:
        document = observe(page)
        document["fields"] = page.evaluate("(items) => items.map(item => item.field)", snapshot)
        return snapshot, document
    except Exception:
        snapshot.dispose()
        raise


def _capture(page):
    snapshot, document = capture_document(page)
    return snapshot, compact_observation(document, [], 3000, 12)


def _unchanged(page, snapshot, expected_url="about:blank"):
    if page.url != expected_url:
        return False
    return page.evaluate("""(original) => {
        const current = (""" + FIELD_SCAN_JS + """)();
        return current.length === original.length && current.every((row, i) =>
            row.element === original[i].element &&
            JSON.stringify(row.field) === JSON.stringify(original[i].field));
    }""", snapshot)


def _element(snapshot, field_id):
    return snapshot.get_property(str(field_id - 1)).get_property("element").as_element()


def _read(element, field_type):
    if field_type == "select-one":
        return element.evaluate("""el => el.selectedOptions.length === 1 ?
            el.selectedOptions[0].text.trim().replace(/\\s+/g, ' ').slice(0, 80) : null""")
    return element.input_value(timeout=2000)


def _matches(kind, actual, expected):
    """Exact values, except harmless presentation separators in phone numbers."""
    if actual == expected:
        return True
    return (kind == "phone" and isinstance(actual, str)
            and re.fullmatch(r"[0-9 ()\u00a0.-]+", actual) is not None
            and "".join(c for c in actual if c.isascii() and c.isdigit()) == expected)


def _mismatch(field_id, kind, actual, expected):
    # Lengths only: no display of a value read from the page.
    return {"field_id": field_id, "kind": kind, "expected_length": len(expected),
            "observed_length": len(actual) if isinstance(actual, str) else None,
            "observed_digits": sum(c.isascii() and c.isdigit() for c in actual)
            if isinstance(actual, str) and kind == "phone" else None}


def _write(element, field_type, value, kind=None):
    if not element.is_visible() or not element.is_enabled():
        return "FIELD_UNAVAILABLE"
    if field_type == "select-one":
        index = element.evaluate("""(el, label) => {
            const matches = [...el.options].filter(option =>
                option.text.trim().replace(/\\s+/g, ' ').slice(0, 80) === label);
            return matches.length === 1 && !matches[0].disabled &&
                !matches[0].closest('optgroup')?.disabled && matches[0].value !== '' ?
                matches[0].index : -1;
        }""", value)
        if index < 0:
            return "OPTION_UNAVAILABLE"
        # The fresh synthetic test may change a native HTML default or a
        # disabled placeholder, but never a non-default pre-existing selection.
        existing = element.input_value(timeout=2000)
        if existing:
            if _read(element, field_type) == value:
                return None
            default_selection = element.evaluate("""el => {
                const selected = el.selectedOptions[0];
                if (!selected) return false;
                const options = [...el.options];
                const defaults = options.filter(option => option.defaultSelected);
                const initial = defaults.length ? defaults[defaults.length - 1] :
                    options.find(option => !option.disabled && !option.closest('optgroup')?.disabled);
                return selected === initial || selected.disabled ||
                    !!selected.closest('optgroup')?.disabled;
            }""")
            if not default_selection:
                return "FIELD_ALREADY_FILLED"
        element.select_option(index=index, timeout=2000)
    else:
        if not element.is_editable():
            return "FIELD_UNAVAILABLE"
        existing = element.input_value(timeout=2000)
        if existing:
            return None if _matches(kind, existing, value) else "FIELD_ALREADY_FILLED"
        # Telephone masks often handle keyboard events instead of a bulk
        # input event. Use ordinary bounded key entry, not a validation bypass.
        if kind == "phone":
            # ElementHandle.type preserves the pinned element identity.
            element.type(value, delay=30, timeout=4000)
        else:
            element.fill(value, timeout=2000)
    return None


def _fill_result(status="NOT_FILLED"):
    return {"status": status, "attempted_fields": [], "filled_fields": [], "review_fields": [],
            "current_fields": [], "api_requests": 0, "total_tokens": 0,
            "submitted": False, "execution_enabled": False}


def _fill(page, snapshot, observation, decision, values):
    """Offline demo entry point; never accept arbitrary live destinations."""
    if page.url != "about:blank":
        return _fill_result("OFFLINE_ONLY")
    return _fill_pinned(page, snapshot, observation, decision, values, "about:blank")


def _fill_pinned(page, snapshot, observation, decision, values, expected_url):
    """Fill pinned controls only after the caller has isolated the session.

    A changed element set invalidates the observation, including same-looking
    replacements. Stop and do not guess new IDs.
    """
    result = _fill_result()
    if page.url != expected_url:
        return {**result, "status": "FORM_CHANGED"}
    if (not isinstance(values, dict) or not set(values) <= PROFILE_KINDS | OBJECTIVE_KINDS
            or any(not isinstance(value, str) or not value or len(value) > 200
                   for value in values.values())):
        return {**result, "status": "INVALID_DEMO_VALUES"}
    if (not validate_decision(decision, observation)
            or decision["action"] not in FORM_ACTIONS):
        return {**result, "status": "INVALID_DECISION"}
    try:
        raw_fields = page.evaluate("(items) => items.map(item => item.field)", snapshot)
        pinned_fields = compact_observation({"fields": raw_fields}, [], 3000, 12)["fields"]
        if observation["fields"] != pinned_fields:
            return {**result, "status": "OBSERVATION_MISMATCH"}
        fields = {field["id"]: field for field in observation["fields"]}
        selected = [fields[choice["id"]] for choice in decision["fields"]]
        plan = build_requirements(selected, decision["fields"], decision["action"],
                                  set(values) & PROFILE_KINDS)
        result["review_fields"] = plan["consents_to_review"] + plan["ignored_marketing"] + plan["manual_review"]
        if plan["manual_review"]:
            return {**result, "status": "MANUAL_REVIEW_REQUIRED"}
        if plan["missing_data"] or any(item["kind"] not in values for item in plan["available_data"]):
            return {**result, "status": "MISSING_VALUES"}
        targets = plan["available_data"]
        if not targets:
            return {**result, "status": "NO_FILLABLE_FIELDS"}
        if any(fields[item["field_id"]]["type"] not in FILLABLE for item in targets):
            return {**result, "status": "UNSUPPORTED_FIELD"}
        if len({item["kind"] for item in targets}) != len(targets):
            return {**result, "status": "AMBIGUOUS_DUPLICATE_KIND"}

        def changed():
            result["status"] = "FORM_CHANGED"
            # On a real portal the new DOM could echo entered values.
            # Only expose changed descriptors for the bundled offline demo.
            if expected_url == "about:blank" and page.url == expected_url:
                result["current_fields"] = compact_observation(observe(page), [], 3000, 12)["fields"]
            return result

        verified = []
        for item in targets:
            if not _unchanged(page, snapshot, expected_url):
                return changed()
            field_id, kind = item["field_id"], item["kind"]
            field_type = fields[field_id]["type"]
            element = _element(snapshot, field_id)
            result["attempted_fields"].append({"field_id": field_id, "kind": kind})
            error = _write(element, field_type, values[kind], kind)
            if error:
                return {**result, "status": error}
            page.wait_for_timeout(WAIT_MS)
            if not _unchanged(page, snapshot, expected_url):
                # The action ran, but the new layout must be classified again.
                return changed()
            actual = _read(element, field_type)
            if not _matches(kind, actual, values[kind]):
                return {**result, "status": "VALUE_MISMATCH",
                        "mismatch": _mismatch(field_id, kind, actual, values[kind])}
            verified.append((element, field_type, kind, field_id))
            result["filled_fields"].append({"field_id": field_id, "kind": kind, "verified": True})
        if not _unchanged(page, snapshot, expected_url):
            return changed()
        for element, field_type, kind, field_id in verified:
            actual = _read(element, field_type)
            if not _matches(kind, actual, values[kind]):
                return {**result, "status": "VALUE_MISMATCH",
                        "mismatch": _mismatch(field_id, kind, actual, values[kind])}
        return {**result, "status": "FILLED_PENDING_REVIEW"}
    except Error:
        # Playwright errors may include input values; do not echo them.
        return {**result, "status": "FORM_INTERACTION_FAILED"}


# The mappings below are test fixtures simulating decision.py output, not bank
# rules. They deliberately use different DOM structures and selector names.
DEMOS = {
    "html": (
        """
        <h1>Consulta de crédito preaprobado (demo)</h1>
        <form action="https://example.invalid/never-send" method="post">
          <label>Tipo documento <select required>
            <option value="">Elige</option><option value="d1">DNI</option>
          </select></label>
          <label>Documento <input required name="identity"></label>
          <label>Correo <input type="email" required></label>
          <label><input type="checkbox">Privacidad</label>
          <label><input type="checkbox">Publicidad</label>
          <button type="submit">Consultar</button>
        </form>
        """,
        ["document_type", "document_number", "email", "consent", "marketing"],
    ),
    "javascript": (
        """
        <main id="app"></main>
        <script>
          document.querySelector('#app').innerHTML =
            '<input aria-label="Teléfono" type="tel">' +
            '<input aria-label="Monto" type="number">' +
            '<select aria-label="Plazo"><option value="">Elige</option>' +
            '<option value="p12">12</option></select>' +
            '<button type="button">Consultar</button>';
        </script>
        """,
        ["phone", "amount", "term"],
    ),
    "progressive": (
        """
        <input aria-label="Documento" id="identity">
        <div id="next"></div><button type="button">Consultar</button>
        <script>
          document.querySelector('#identity').addEventListener('input', () => {
            setTimeout(() => { document.querySelector('#next').innerHTML =
              '<input aria-label="Correo adicional" type="email">'; }, 30);
          });
        </script>
        """,
        ["document_number"],
    ),
}
DEMO_VALUES = {
    "document_type": "DNI", "document_number": "00000000",
    "email": "demo@example.invalid", "phone": "900000000",
    "amount": "3000", "term": "12",
}


def fill_public_test(session, expected_url, snapshot, observation, decision, amount, term_months):
    """Only same-document synthetic filling after a successful network freeze.

    No input accepts real profile values. No clicks, consent, submission, or
    later re-enabling networking. The owner must close the session.
    """
    from .decision import decision_rejection
    if decision_rejection(decision, observation) or decision["action"] not in FORM_ACTIONS:
        return _fill_result("INVALID_DECISION")
    if not session.freeze(expected_url):
        return _fill_result("NETWORK_FREEZE_FAILED")
    values = {**DEMO_VALUES, "amount": str(amount), "term": str(term_months)}
    before = session.blocked["FILL_NETWORK_BLOCKED"]
    result = _fill_pinned(session.page, snapshot, observation, decision, values, expected_url)
    return {**result, "network_frozen": True,
            "blocked_during_fill": session.blocked["FILL_NETWORK_BLOCKED"] - before,
            "synthetic_data": True}


def run_demo(browser, scenario):
    """Own a disposable offline context; absolutely no arbitrary URL or values."""
    html, kinds = DEMOS[scenario]
    context = browser.new_context(offline=True, service_workers="block", accept_downloads=False)
    blocked = []
    try:
        def block(route):
            blocked.append(route.request.method)
            route.abort()

        context.route("**/*", block)
        context.route_web_socket("**/*", lambda ws: ws.close())
        page = context.new_page()
        page.set_content(html, wait_until="domcontentloaded")
        snapshot, observation = _capture(page)
        try:
            decision = {"action": "PREQUALIFICATION_FOUND", "link_id": None,
                        "fields": [{"id": i, "kind": kind} for i, kind in enumerate(kinds, 1)],
                        "reason": "Clasificación simulada para prueba local"}
            result = _fill(page, snapshot, observation, decision, DEMO_VALUES)
            return {"demo": scenario, **result, "blocked_requests": len(blocked)}
        finally:
            snapshot.dispose()
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["all", *DEMOS], default="all", nargs="?")
    args = parser.parse_args()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True)
        except Error:
            parser.exit(1, "ERROR: Chromium no inició con sandbox; no se desactiva automáticamente.\n")
        try:
            scenarios = DEMOS if args.scenario == "all" else [args.scenario]
            results = [run_demo(browser, scenario) for scenario in scenarios]
            print(json.dumps(results, ensure_ascii=False, indent=2))
            if any(result["status"] != ("FORM_CHANGED" if result["demo"] == "progressive"
                                        else "FILLED_PENDING_REVIEW") for result in results):
                parser.exit(1, "ERROR: alguna prueba no obtuvo el estado esperado.\n")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
