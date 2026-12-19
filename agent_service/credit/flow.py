"""Coordinate public read-only research and the isolated end-to-end demo."""
import argparse
import getpass
import json
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.sync_api import Error, sync_playwright

from .browser import ReadSession, display_url, public_host
from .decision import FORM_ACTIONS, compact_observation, decide, validate_decision
from .requirements import PROFILE_KINDS, build_requirements
from .search import search


MAX_PAGES = 3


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
        if key in seen or urlsplit(url).path.lower().endswith(".pdf"):
            continue
        seen.add(key)
        links.append({"id": len(links) + 1, "text": link["text"][:120], "url": url})
        if len(links) >= 30:
            break
    return links


def explore(browser, start_url, amount, term_months, available=(), *,
            read_page=None, judge=None, on_form=None):
    """Same bounded coordinator for public research and the isolated test."""
    if read_page is None:
        # Live mode always reads only. An offline callback cannot be attached
        # to this path, even accidentally.
        if on_form is not None:
            raise ValueError("El rellenado solo está disponible en la prueba aislada")
        with ReadSession(browser) as session:
            return explore(browser, start_url, amount, term_months, available,
                           read_page=session.read, judge=judge)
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

    for _ in range(MAX_PAGES):
        current_key = visit_key(url)
        visited.add(current_key)
        page = read_page(url)
        final_url = page.get("final_url")
        step = {"url": display_url(url), "status": page["status"],
                "http_status": page.get("http_status"), "elapsed_ms": page.get("elapsed_ms"),
                "blocked": page.get("blocked", {})}
        steps.append(step)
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
            break
        decision = judged["decision"]
        # Check again at the navigation boundary before using any model choice.
        if not validate_decision(decision, observation):
            stop = "INVALID_DECISION"
            break
        action = decision["action"]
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
                         search_fn=None, read_page=None, judge=None, on_form=None):
    """Discover once, review one cited URL, then use the existing navigation loop."""
    search_fn = search if search_fn is None else search_fn
    discovered = search_fn(amount, term_months)
    candidates = []
    seen = set()
    # Citations are not proof of the identity or trustworthiness of a provider.
    if discovered["status"] == "CANDIDATES_FOUND":
        for candidate in discovered["candidates"]:
            url = candidate["url"]
            try:
                public_host(url)
                key = visit_key(url)
            except ValueError:
                continue
            if key not in seen:
                seen.add(key)
                candidates.append(candidate)
            if len(candidates) == 6:
                break
    result = {"status": discovered["status"], "discovery": discovered,
              "selected_url": None, "research": None, "submitted": False,
              "execution_enabled": False, "api_requests": discovered["api_requests"],
              "total_tokens": discovered["total_tokens"]}
    if not candidates:
        if discovered["status"] == "CANDIDATES_FOUND":
            result["status"] = "NO_REVIEWABLE_CANDIDATES"
        return result
    # A human must explicitly choose one of the actual citations (1-based).
    index = select(candidates)
    if index is None:
        return {**result, "status": "CANCELLED"}
    if type(index) is not int or not 1 <= index <= len(candidates):
        return {**result, "status": "INVALID_SELECTION"}
    chosen = candidates[index - 1]["url"]
    research = explore(browser, chosen, amount, term_months, available,
                       read_page=read_page, judge=judge, on_form=on_form)
    tokens = [result["total_tokens"], research["total_tokens"]]
    return {**result, "status": research["status"], "selected_url": display_url(chosen),
            "research": research, "api_requests": result["api_requests"] + research["api_requests"],
            "total_tokens": sum(tokens) if all(type(t) is int for t in tokens) else None}


def run_demo_flow(browser, amount, term_months, confirm):
    """Actual navigation/DOM/filling orchestration with simulated search and AI.

    No network, no user values, and no arbitrary URL. The page, context and
    captured elements remain alive during the deliberate operator pause.
    """
    from .form import DEMOS, DEMO_VALUES, capture_document, _fill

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
            return result

        result = discover_and_explore(browser, amount, term_months, lambda _: 1,
                                      available=["email"], search_fn=demo_search,
                                      read_page=read_page, judge=judge, on_form=on_form)
        continuation = (result["research"] or {}).get("continuation")
        if continuation is not None:
            result["status"] = continuation["status"]
        return {"mode": "OFFLINE_DEMO", **result, "blocked_requests": len(blocked)}
    finally:
        if snapshot is not None:
            snapshot.dispose()
        context.close()


def _select_candidate(candidates):
    print("\nURLs citadas (aún no verificadas). Revisa el destino antes de abrir:", flush=True)
    for i, candidate in enumerate(candidates, 1):
        title = "".join(c for c in str(candidate.get("title", "")) if c.isprintable())[:160]
        print(f"{i}. {title} — {candidate['url']}", flush=True)
    value = input("Elige una URL por número (Enter para cancelar): ").strip()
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
    parser.add_argument("url", help="URL HTTPS revisada, discover (buscar y elegir), o demo (sin red ni IA)")
    parser.add_argument("amount", type=int)
    parser.add_argument("term_months", type=int)
    parser.add_argument("--available", action="append", default=[], choices=sorted(PROFILE_KINDS),
                        help="Simula un tipo de dato disponible en el perfil (sin introducir valores)")
    args = parser.parse_args()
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
                result = run_demo_flow(browser, args.amount, args.term_months, _confirm_demo)
            elif args.url == "discover":
                result = discover_and_explore(browser, args.amount, args.term_months,
                                              _select_candidate, args.available)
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
