"""Coordinate read-only navigation of a reviewed public credit URL."""
import argparse
import getpass
import json
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.sync_api import Error, sync_playwright

from .browser import display_url, inspect, public_host
from .decision import FORM_ACTIONS, compact_observation, decide, validate_decision
from .requirements import PROFILE_KINDS, build_requirements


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


def explore(browser, start_url, amount, term_months, available=()):
    """At most three page reads/decisions, stopping at the first consultation candidate."""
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

    for _ in range(MAX_PAGES):
        current_key = visit_key(url)
        visited.add(current_key)
        page = inspect(browser, url)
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
        judged = decide(observation)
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
        "steps": steps,
        "submitted": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="URL HTTPS inicial revisada por el operador")
    parser.add_argument("amount", type=int)
    parser.add_argument("term_months", type=int)
    parser.add_argument("--available", action="append", default=[], choices=sorted(PROFILE_KINDS),
                        help="Simula un tipo de dato disponible en el perfil (sin introducir valores)")
    args = parser.parse_args()
    try:
        public_host(args.url)
    except ValueError:
        parser.error("Se requiere URL HTTPS pública sin credenciales")
    if not os.environ.get("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = getpass.getpass("OpenAI API key: ").strip()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True)
        except Error:
            parser.exit(1, "ERROR: Chromium no inició con sandbox. No se desactiva automáticamente.\n")
        try:
            print(json.dumps(explore(browser, args.url, args.amount, args.term_months, args.available),
                             ensure_ascii=False, indent=2))
        except ValueError as error:
            parser.exit(1, f"ERROR: {error}\n")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
