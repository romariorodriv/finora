"""Discover cited public credit pages. No navigation or eligibility assessment."""
import argparse
import getpass
import json
import os
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

import httpx

from ..observability import record_provider


DEFAULT_MODEL = "gpt-6-luna"


def cited_pages(data):
    """Use only URLs supplied by the provider as web citations."""
    pages = {}
    for item in data.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if content.get("type") != "output_text":
                continue
            for annotation in content.get("annotations", []):
                if annotation.get("type") != "url_citation":
                    continue
                url = annotation.get("url")
                if not isinstance(url, str) or any(c.isspace() for c in url):
                    continue
                try:
                    parts = urlsplit(url)
                    if (parts.scheme != "https" or not parts.hostname
                            or parts.username or parts.password
                            or parts.port not in (None, 443)):
                        continue
                    url = urlunsplit(parts._replace(fragment=""))
                except ValueError:
                    continue
                pages.setdefault(url, {
                    "domain": parts.hostname,
                    "title": annotation.get("title", ""),
                    "url": url,
                })
    return list(pages.values())


def search(amount: int, term_months: int, *, avoid_urls=()):
    """One API request for a public objective in PEN; no personal data."""
    if (type(amount) is not int or type(term_months) is not int
            or not 0 < amount <= 100_000_000 or not 0 < term_months <= 360):
        raise ValueError("Monto o plazo inválido")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Falta OPENAI_API_KEY")
    model = os.environ.get("SARELA_SEARCH_MODEL", DEFAULT_MODEL)
    instructions = (
        "Busca en la web páginas oficiales de entidades financieras en Perú "
        f"para investigar préstamos personales en soles por S/ {amount} "
        f"a {term_months} meses. Descubre entidades distintas, sin lista fija. "
        "El objetivo principal es hallar una pantalla web pública donde consultar una "
        "oferta preaprobada, precalificar o iniciar una solicitud de crédito personal. "
        "Prioriza enlaces directos a esas pantallas sobre fichas de producto y simuladores; "
        "usa la ficha oficial si no encuentras un canal directo. Busca variedad entre "
        "bancos, cajas, financieras y cooperativas, sin repetir la misma entidad. "
        "No descartes una entidad solo por no publicar el monto o plazo exacto. "
        "No cites PDF, archivos descargables, comparadores, promociones, páginas de "
        "autenticación ni páginas genéricas si existe una más específica. "
        "Devuelve hasta seis entidades distintas con nombre, producto y una cita web por entidad. "
        "No afirmes que el usuario califica, ni inventes URLs o condiciones."
    )
    if avoid_urls:
        instructions += (" Evita repetir estas rutas públicas ya revisadas recientemente; "
                         "busca otras rutas oficiales, incluso de la misma entidad si son distintas: "
                         + json.dumps(list(avoid_urls)[:20], ensure_ascii=False))
    payload = {
        "model": model,
        "tools": [{"type": "web_search", "search_context_size": "low"}],
        "tool_choice": "required",
        "max_tool_calls": 2,
        "max_output_tokens": 1200,
        "store": False,
        "input": instructions,
    }
    # Low reasoning for the efficient default; an alternate model is configurable.
    if model == DEFAULT_MODEL:
        payload["reasoning"] = {"effort": "low"}

    started = monotonic()
    # A fixed provider endpoint, no redirects and no automatic retry.
    try:
        response = httpx.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": f"Bearer {key}"},
            json=payload,
            timeout=45.0,
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid JSON response")
    except httpx.HTTPStatusError as error:
        record_provider("search", model, started, http_status=error.response.status_code, error="HTTP_ERROR")
        raise RuntimeError(f"OpenAI HTTP {error.response.status_code}") from None
    except (httpx.RequestError, ValueError):
        record_provider("search", model, started, error="REQUEST_OR_RESPONSE_ERROR")
        raise RuntimeError("No se recibió una respuesta válida de OpenAI") from None

    record_provider("search", model, started, data, http_status=200)
    calls = [item for item in data.get("output", [])
             if item.get("type") == "web_search_call"]
    pages = cited_pages(data) if any(call.get("status") == "completed" for call in calls) else []
    usage = data.get("usage") or {}
    web_usage = (data.get("tool_usage") or {}).get("web_search") or {}
    provider_status = data.get("status", "unknown")
    return {
        "amount": amount,
        "term_months": term_months,
        "model": data.get("model", model),
        "provider_status": provider_status,
        "status": (
            "PROVIDER_INCOMPLETE" if provider_status != "completed"
            else "NO_COMPLETED_SEARCH" if not any(call.get("status") == "completed" for call in calls)
            else "CANDIDATES_FOUND" if pages else "NO_CITATIONS"
        ),
        "api_requests": 1,
        "web_search_calls_observed": len(calls),
        "web_search_requests_reported": web_usage.get("num_requests"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "elapsed_ms": round((monotonic() - started) * 1000),
        "candidates": pages,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("amount", type=int, help="Monto en soles")
    parser.add_argument("term_months", type=int, help="Plazo en meses")
    args = parser.parse_args()
    if not os.environ.get("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = getpass.getpass("OpenAI API key: ").strip()
    try:
        print(json.dumps(search(args.amount, args.term_months), indent=2, ensure_ascii=False))
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()


