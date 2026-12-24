"""Coordinate public research and explicitly authorized, synthetic fill probes."""
import argparse
import getpass
import json
import os
import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from playwright.sync_api import Error, sync_playwright

from .browser import ReadSession, display_url, public_host
from .decision import FORM_ACTIONS, compact_observation, decide, decision_rejection
from .requirements import PROFILE_KINDS, build_requirements
from .search import search
from ..observability import emit, domain, identifier, number


MAX_PAGES = 3
MAX_CANDIDATES = 6
MAX_TOTAL_PAGES = 6
MAX_TOTAL_DECISIONS = 4
DOCUMENT_EXTENSIONS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip")
ACTIONABLE = {"PREQUALIFICATION_FOUND", "APPLICATION_FOUND"}


def is_document(url):
    return unquote(urlsplit(url).path).lower().rstrip("/").endswith(DOCUMENT_EXTENSIONS)


def candidate_group(url):
    """Approximate site grouping for cost only, never a trust or navigation policy."""
    host = public_host(url).lower().rstrip(".")
    parts = host.split(".")
    if len(parts) >= 3 and parts[-1] == "pe" and parts[-2] in (
            "com", "net", "org", "edu", "gob", "nom", "mil"):
        return ".".join(parts[-3:])
    if len(parts) >= 2 and parts[-1] in ("pe", "com", "net", "org"):
        return ".".join(parts[-2:])
    return host.removeprefix("www.")


def candidate_score(candidate):
    """Order by observable URL/title clues; this does not validate a form."""
    raw = unquote(urlsplit(candidate["url"]).path) + " " + str(candidate.get("title", ""))
    normalized = unicodedata.normalize("NFKD", raw.lower())
    words = re.sub(r"[^a-z0-9]+", " ", "".join(c for c in normalized if not unicodedata.combining(c)))
    if re.search(r"pre ?aprob|pre ?calific|pre ?evalu|consult", words):
        return 3
    if re.search(r"solicit|pide (tu|un)|pedir|credito en linea|prestamo online", words):
        return 2
    if re.search(r"credito personal|prestamo personal|libre disponibilidad|credito|prestamo", words):
        return 1
    return 0


def rank_candidates(candidates):
    """Retain the strongest cited page per approximate site, with stable ties."""
    valid = []
    seen = set()
    counts = {"documents": 0, "invalid_urls": 0, "duplicate_urls": 0, "duplicate_sites": 0}
    for candidate in candidates:
        url = candidate["url"]
        try:
            public_host(url)
            key = visit_key(url)
        except ValueError:
            counts["invalid_urls"] += 1
            continue
        if is_document(url):
            counts["documents"] += 1
            continue
        if key in seen:
            counts["duplicate_urls"] += 1
            continue
        seen.add(key)
        valid.append(candidate)
    ranked = sorted(valid, key=candidate_score, reverse=True)
    chosen, groups = [], set()
    for candidate in ranked:
        group = candidate_group(candidate["url"])
        if group in groups:
            counts["duplicate_sites"] += 1
            continue
        groups.add(group)
        chosen.append(candidate)
    return chosen[:MAX_CANDIDATES], counts


def visit_key(url):
    """Ignore fragments and campaign tracking for duplicate detection only."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_") and k.lower() not in ("gclid", "fbclid")])
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", query, ""))


def permitted_site(url, scope):
    """Conservative site family for an operator-selected starting hostname."""
    try:
        host = public_host(url)
        return host == scope or host.endswith("." + scope)
    except ValueError:
        return False


def available_links(document, scope, visited):
    """Select observed, same-site HTTPS links; no fabricated destinations."""
    links = []
    seen = set(visited)
    for link in document.get("links", []):
        url = link["url"]
        if not permitted_site(url, scope):
            continue
        key = visit_key(url)
        if key in seen or is_document(url):
            continue
        seen.add(key)
        links.append({"id": len(links) + 1, "text": link["text"][:120], "url": url})
        if len(links) >= 30:
            break
    return links


def explore(browser, start_url, amount, term_months, available=(), *,
            read_page=None, judge=None, on_form=None, max_pages=MAX_PAGES):
    """Same bounded coordinator for public research and the isolated test."""
    if read_page is None:
        # Live mode always reads only. An offline callback cannot be attached
        # to this path, even accidentally.
        if on_form is not None:
            raise ValueError("El rellenado solo está disponible en la prueba aislada")
        with ReadSession(browser) as session:
            return explore(browser, start_url, amount, term_months, available,
                           read_page=session.read, judge=judge, max_pages=max_pages)
    judge = decide if judge is None else judge
    if (type(amount) is not int or type(term_months) is not int
            or not 0 < amount <= 100_000_000 or not 0 < term_months <= 360):
        raise ValueError("Monto o plazo inválido")
    available = frozenset(available)
    if not available <= PROFILE_KINDS:
        raise ValueError("Tipo de dato disponible no reconocido")
    host = public_host(start_url)
    # A manually reviewed www root may refer to its siblings; otherwise stay
    # under the selected host. Never infer permission from a lookalike domain.
    scope = host.removeprefix("www.")
    url = start_url
    visited = set()
    steps = []
    stop = "PAGE_LIMIT"
    fields = []
    source = None
    requirements = None
    continuation = None

    for _ in range(min(MAX_PAGES, max_pages)):
        current_key = visit_key(url)
        visited.add(current_key)
        page = read_page(url)
        final_url = page.get("final_url")
        step = {"url": display_url(url), "status": page["status"],
                "http_status": page.get("http_status"), "elapsed_ms": page.get("elapsed_ms"),
                "blocked": page.get("blocked", {})}
        steps.append(step)
        emit("credit.page.read", domain=domain(url), final_domain=domain(final_url),
             status=identifier(page.get("status")), http_status=number(page.get("http_status")),
             elapsed_ms=number(page.get("elapsed_ms")))
        if page["status"] != "PAGE_READ":
            stop = page["status"]
            break
        if not final_url or not permitted_site(final_url, scope):
            stop = "OUT_OF_SCOPE"
            break
        final_key = visit_key(final_url)
        if final_key != current_key and final_key in visited:
            stop = "ALREADY_VISITED"
            break
        visited.add(final_key)
        step["final_url"] = display_url(final_url)
        document = page["document"]
        links = available_links(document, scope, visited)
        observation = compact_observation(document, links, amount, term_months)
        judged = judge(observation)
        step["model"] = judged
        if "decision" not in judged:
            stop = judged["error"]
            emit("credit.decision", domain=domain(final_url), status=identifier(stop))
            break
        decision = judged["decision"]
        # Check again at the navigation boundary before using any model choice.
        rejected = decision_rejection(decision, observation)
        if rejected:
            step["model"] = {k: v for k, v in judged.items() if k != "decision"} | rejected
            stop = rejected["error"]
            emit("credit.decision", domain=domain(final_url), status=identifier(stop))
            break
        action = decision["action"]
        emit("credit.decision", domain=domain(final_url), status=identifier(action))
        if action == "FOLLOW_LINK":
            link = next(link for link in links if link["id"] == decision["link_id"])
            step["selected_link"] = {"text": link["text"], "url": display_url(link["url"])}
            url = link["url"]
            continue
        stop = action
        if action in FORM_ACTIONS:
            field_ids = {choice["id"] for choice in decision["fields"]}
            fields = [field for field in observation["fields"] if field["id"] in field_ids]
            requirements = build_requirements(fields, decision["fields"], action, available)
            source = display_url(final_url)
            if on_form is not None:
                continuation = on_form(observation, decision, requirements)
        break

    calls = [step["model"] for step in steps if step.get("model", {}).get("api_requests")]
    tokens = [call.get("total_tokens") for call in calls]
    return {
        "objective": {"amount_pen": amount, "term_months": term_months},
        "status": stop,
        "pages_attempted": len(steps),
        "api_requests": sum(call["api_requests"] for call in calls),
        "total_tokens": sum(tokens) if all(type(t) is int for t in tokens) else None,
        "source": source,
        "observed_fields": fields,
        "requirements": requirements,
        "continuation": continuation,
        "steps": steps,
        "submitted": False,
    }


def discover_and_explore(browser, amount, term_months, select, available=(), *,
                         search_fn=None, read_page=None, judge=None, on_form=None, candidate_runner=None):
    """Search once, rank locally, and try only candidates approved by the operator."""
    search_fn = search if search_fn is None else search_fn
    discovered = search_fn(amount, term_months)
    candidates, exclusions = rank_candidates(
        discovered["candidates"] if discovered["status"] == "CANDIDATES_FOUND" else [])
    result = {"status": discovered["status"], "discovery": discovered,
              "ranked_candidates": candidates, "excluded_candidates": exclusions,
              "selected_url": None, "research": None, "submitted": False,
              "execution_enabled": False, "api_requests": discovered["api_requests"],
              "total_tokens": discovered["total_tokens"], "attempts": [],
              "pages_attempted": 0, "decision_requests": 0,
              "candidate_counts": {"discovered": len(discovered["candidates"]),
                                   "reviewable": len(candidates), "authorized": 0,
                                   "attempted": 0, "pending_authorized": 0,
                                   "not_authorized": len(candidates)},
              "authorized_candidate_indices": [], "pending_candidate_indices": [],
              "remaining_budget": {"pages": MAX_TOTAL_PAGES, "decisions": MAX_TOTAL_DECISIONS},
              "stop_reason": None}
    if not candidates:
        if discovered["status"] == "CANDIDATES_FOUND":
            result["status"] = "NO_REVIEWABLE_CANDIDATES"
        result["stop_reason"] = result["status"]
        return result
    # A single number still works (including the offline demo). A batch must
    # be explicitly approved, bounded and traversed in priority order.
    selection = select(candidates)
    if selection is None:
        return {**result, "status": "CANCELLED", "stop_reason": "CANCELLED"}
    indices = [selection] if type(selection) is int else selection
    if (not isinstance(indices, (list, tuple)) or not 1 <= len(indices) <= len(candidates)
            or any(type(i) is not int or not 1 <= i <= len(candidates) for i in indices)
            or len(set(indices)) != len(indices) or (on_form is not None and len(indices) != 1)):
        return {**result, "status": "INVALID_SELECTION", "stop_reason": "INVALID_SELECTION"}

    indices = sorted(indices)
    result["authorized_candidate_indices"] = indices
    result["pending_candidate_indices"] = indices.copy()
    counts = result["candidate_counts"]
    counts.update(authorized=len(indices), pending_authorized=len(indices),
                  not_authorized=len(candidates) - len(indices))
    best = None
    last = None
    for position, index in enumerate(indices):
        # Reserve one page per remaining reviewed destination before following
        # links within the current site. Failed reads still consume a page;
        # the global decision budget is unchanged.
        budget = result["remaining_budget"]
        unvisited = len(indices) - position - 1
        remaining = min(MAX_PAGES, budget["pages"], budget["decisions"],
                        max(1, budget["pages"] - unvisited))
        if remaining <= 0:
            result["stop_reason"] = "BUDGET_EXHAUSTED"
            break
        chosen = candidates[index - 1]["url"]
        research = (candidate_runner(browser, chosen, amount, term_months, remaining)
                    if candidate_runner is not None else
                    explore(browser, chosen, amount, term_months, available,
                            read_page=read_page, judge=judge, on_form=on_form, max_pages=remaining))
        last = (display_url(chosen), research)
        result["attempts"].append({
            "candidate_index": index, "url": last[0], "status": research["status"], "source": research["source"],
            "pages_attempted": research["pages_attempted"],
            "api_requests": research["api_requests"], "total_tokens": research["total_tokens"],
        })
        if research["status"] == "INSUFFICIENT_FORM_EVIDENCE":
            diagnostic = research["steps"][-1].get("model", {})
            result["attempts"][-1]["diagnostic"] = {
                key: diagnostic[key] for key in ("evidence_error", "rejected_decision")
                if key in diagnostic
            }
        result["pages_attempted"] += research["pages_attempted"]
        result["decision_requests"] += research["api_requests"]
        budget["pages"] -= research["pages_attempted"]
        budget["decisions"] -= research["api_requests"]
        counts["attempted"] += 1
        result["pending_candidate_indices"].remove(index)
        counts["pending_authorized"] = len(result["pending_candidate_indices"])
        result["api_requests"] += research["api_requests"]
        tokens = [result["total_tokens"], research["total_tokens"]]
        result["total_tokens"] = sum(tokens) if all(type(t) is int for t in tokens) else None
        status = research.get("research_status", research["status"])
        if status in ACTIONABLE:
            best = last
            result["stop_reason"] = "EVIDENCE_FOUND"
            break
        if status == "SIMULATOR_FOUND" and best is None:
            best = last
        # Provider/decision errors are not evidence against a lender; do not
        # spend more calls retrying them against other pages.
        if (status.startswith("OPENAI_HTTP_") or status in {
                "MISSING_API_KEY", "MODEL_INCOMPLETE", "MODEL_REQUEST_FAILED",
                "INVALID_MODEL_RESPONSE", "INVALID_DECISION"}):
            result["stop_reason"] = "DECISION_ERROR"
            break
    if result["stop_reason"] is None:
        result["stop_reason"] = "AUTHORIZED_CANDIDATES_EXHAUSTED"
    chosen_url, research = best or last
    result.update(selected_url=chosen_url, research=research, status=research["status"])
    if best is None and len(indices) > 1 and result["stop_reason"] != "DECISION_ERROR":
        result["status"] = "NO_ACTIONABLE_CHANNEL"
    return result


def run_demo_flow(browser, amount, term_months, confirm, *, confirm_submit=None):
    """Actual navigation/DOM/filling orchestration with simulated search and AI.

    No network, no user values, and no arbitrary URL. The page, context and
    captured elements remain alive during the deliberate operator pause.
    """
    from .form import DEMOS, DEMO_VALUES, capture_document, _fill
    from .submission import prepare_demo_submission, submit_demo

    home = "https://credit-demo.invalid/"
    target = home + "consultar"
    html, kinds = DEMOS["html"]
    context = browser.new_context(offline=True, service_workers="block", accept_downloads=False)
    snapshot = None
    blocked = []

    def block(route):
        blocked.append(route.request.method)
        route.abort()

    def demo_search(amount, term_months):
        return {"status": "CANDIDATES_FOUND", "api_requests": 0, "total_tokens": 0,
                "candidates": [{"domain": "credit-demo.invalid", "title": "Demo local", "url": home}],
                "simulated": True}

    try:
        context.route("**/*", block)
        context.route_web_socket("**/*", lambda ws: ws.close())
        page = context.new_page()

        def read_page(url):
            nonlocal snapshot
            if snapshot is not None:
                snapshot.dispose()
                snapshot = None
            if url == home:
                page.set_content(f'<h1>Crédito de prueba</h1><a href="{target}">Consultar</a>')
            elif url == target:
                page.set_content(html)
                if confirm_submit is not None:
                    prepare_demo_submission(page)
            else:
                return {"status": "DEMO_ROUTE_UNKNOWN", "final_url": url, "http_status": None}
            snapshot, document = capture_document(page)
            return {"status": "PAGE_READ", "http_status": None, "final_url": url,
                    "document": document, "blocked": {}, "elapsed_ms": None}

        def judge(observation):
            if not observation["fields"]:
                decision = {"action": "FOLLOW_LINK", "link_id": 1, "fields": [],
                            "reason": "Enlace del escenario de prueba"}
            else:
                decision = {"action": "PREQUALIFICATION_FOUND", "link_id": None,
                            "fields": [{"id": i, "kind": kind} for i, kind in enumerate(kinds, 1)],
                            "reason": "Clasificación simulada para prueba local"}
            return {"decision": decision, "api_requests": 0, "total_tokens": 0,
                    "simulated": True}

        def on_form(observation, decision, requirements):
            # Only the demo's fictitious email was initially available. Pause
            # for the remaining data; no prompt accepts an actual personal value.
            if not confirm(requirements):
                return {"status": "CANCELLED", "submitted": False, "execution_enabled": False,
                        "filled_fields": []}
            values = {**DEMO_VALUES, "amount": str(amount), "term": str(term_months)}
            result = _fill(page, snapshot, observation, decision, values)
            if confirm_submit is not None and result["status"] == "FILLED_PENDING_REVIEW":
                result = submit_demo(page, snapshot, result, confirm_submit)
            return result

        result = discover_and_explore(browser, amount, term_months, lambda _: 1,
                                      available=["email"], search_fn=demo_search,
                                      read_page=read_page, judge=judge, on_form=on_form)
        continuation = (result["research"] or {}).get("continuation")
        if continuation is not None:
            result["status"] = continuation["status"]
        return {"mode": "OFFLINE_DEMO", **result, "blocked_requests": len(blocked),
                "fixture_submitted": bool(continuation and continuation.get("fixture_submitted"))}
    finally:
        if snapshot is not None:
            snapshot.dispose()
        context.close()


def run_public_fill_test(browser, url, amount, term_months, confirm, *, judge=None, max_pages=MAX_PAGES):
    """Read a reviewed public URL and test filling the exact observed document.

    The regular research path remains read-only. This opt-in test owns one
    disposable session, uses a fictitious profile, and never submits.
    """
    from .form import capture_document, fill_public_test, _fill_result

    with ReadSession(browser) as session:
        snapshot = None
        expected_url = None

        def dispose():
            nonlocal snapshot
            if snapshot is not None:
                try:
                    snapshot.dispose()
                except Error:
                    pass
                snapshot = None

        def read_page(target):
            nonlocal snapshot, expected_url
            dispose()
            result = session.read(target)
            if result["status"] != "PAGE_READ":
                return result
            expected_url = result["final_url"]
            if session.page.url != expected_url:
                return {**result, "status": "FORM_CHANGED", "document": None}
            try:
                # The model receives descriptors of the very elements pinned
                # here, before any pause, and never receives the test values.
                snapshot, document = capture_document(session.page)
            except Error:
                return {**result, "status": "FORM_SNAPSHOT_FAILED", "document": None}
            if session.page.url != expected_url:
                dispose()
                return {**result, "status": "FORM_CHANGED", "document": None}
            return {**result, "document": document}

        def on_form(observation, decision, requirements):
            source = display_url(expected_url)
            if not confirm(source, requirements):
                return _fill_result("CANCELLED")
            return fill_public_test(session, expected_url, snapshot, observation, decision,
                                    amount, term_months)

        try:
            result = explore(browser, url, amount, term_months, available=["email"],
                             read_page=read_page, judge=judge, on_form=on_form, max_pages=max_pages)
            continuation = result["continuation"]
            return {**result, "mode": "PUBLIC_FILL_TEST", "synthetic_data": True,
                    "research_status": result["status"],
                    "status": continuation["status"] if continuation is not None else result["status"],
                    "execution_enabled": False}
        finally:
            dispose()


def _confirm_public_fill(source, requirements):
    print("\nFormulario observado en:", source, flush=True)
    print(json.dumps(requirements, ensure_ascii=False, indent=2), flush=True)
    print("Solo se usarán datos ficticios con el navegador desconectado. "
          "No se marcarán casillas ni se enviará la solicitud.", flush=True)
    return input("Escribe demo para autorizar la prueba (Enter cancela): ").strip() == "demo"


def _select_candidate(candidates):
    print("\nURLs citadas, ordenadas por posible utilidad (aún no verificadas):", flush=True)
    batch_size = len(candidates)
    for i, candidate in enumerate(candidates, 1):
        title = "".join(c for c in str(candidate.get("title", "")) if c.isprintable())[:160]
        print(f"{i}. {title} — {candidate['url']}", flush=True)
    value = input(f"Revisa los destinos 1 a {batch_size}. Escribe s para autorizar ese lote "
                  "en orden, un número para revisar solo una URL, o Enter para cancelar: ").strip().lower()
    if value == "s":
        return list(range(1, batch_size + 1))
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return 0


def _confirm_demo(requirements):
    print("\nPausa del agente: datos candidatos faltantes (solo prueba ficticia):", flush=True)
    print(json.dumps(requirements["missing_data"], ensure_ascii=False, indent=2), flush=True)
    return input("Escribe demo para continuar con datos ficticios (Enter cancela): ").strip() == "demo"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="URL HTTPS revisada, discover (buscar y revisar candidatos), o demo (sin red ni IA)")
    parser.add_argument("amount", type=int)
    parser.add_argument("term_months", type=int)
    parser.add_argument("--available", action="append", default=[], choices=sorted(PROFILE_KINDS),
                        help="Simula un tipo de dato disponible en el perfil (sin introducir valores)")
    parser.add_argument("--fill-test", action="store_true",
                        help="Prueba explícita con URL revisada y datos ficticios sin red ni envío durante el rellenado")
    parser.add_argument("--submit-demo", action="store_true",
                        help="Solo demo offline: permite confirmar el envío a nuestra página ficticia")
    args = parser.parse_args()
    if args.submit_demo and (args.url != "demo" or args.fill_test):
        parser.error("--submit-demo solo se admite con demo")
    if args.fill_test and (args.url in ("demo", "discover") or args.available):
        parser.error("--fill-test requiere una sola URL HTTPS revisada y usa un perfil ficticio fijo")
    if args.url not in ("discover", "demo"):
        try:
            public_host(args.url)
        except ValueError:
            parser.error("Se requiere URL HTTPS pública sin credenciales, discover o demo")
    if not (0 < args.amount <= 100_000_000 and 0 < args.term_months <= 360):
        parser.error("Monto o plazo inválido")
    if args.url == "demo" and args.available:
        parser.error("El demo usa un perfil ficticio fijo sin aceptar datos del usuario")
    if args.url != "demo" and not os.environ.get("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = getpass.getpass("OpenAI API key: ").strip()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True)
        except Error:
            parser.exit(1, "ERROR: Chromium no inició con sandbox. No se desactiva automáticamente.\n")
        try:
            if args.url == "demo":
                result = run_demo_flow(browser, args.amount, args.term_months, _confirm_demo,
                    confirm_submit=(lambda: input(
                        "Formulario ficticio rellenado. Escribe enviar-demo para confirmar el envío local: "
                    ).strip() == "enviar-demo") if args.submit_demo else None)
            elif args.url == "discover":
                result = discover_and_explore(browser, args.amount, args.term_months,
                                              _select_candidate, args.available)
            elif args.fill_test:
                result = run_public_fill_test(browser, args.url, args.amount, args.term_months,
                                              _confirm_public_fill)
            else:
                result = explore(browser, args.url, args.amount, args.term_months, args.available)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except (ValueError, RuntimeError) as error:
            parser.exit(1, f"ERROR: {error}\n")
        except (EOFError, KeyboardInterrupt):
            parser.exit(1, "Prueba cancelada; sesión cerrada.\n")
        finally:
            browser.close()


if __name__ == "__main__":
    main()


