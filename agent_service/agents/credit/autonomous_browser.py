"""Credit-specific interpretation of public Browser Engine observations."""
import asyncio
import re

from .application import prepare, provider_name, host
from .sources import source_kind
from .classification import EVALUATION_FORMS, form_kind
from ...core.budget import integer_env
from ...core.guardrails import target


FIELDS = {
    "document_type": r"tipo de (?:documento|identificaci[oó]n)|tipo doc",
    "dni": r"\bdni\b|documento de identidad|n[uú]mero de documento|n[°º.]?\s*(?:de )?documento",
    "email": r"e-?mail|correo",
    "phone": r"celular|tel[eé]fono|m[oó]vil",
    "name": r"nombre|apellido",
    "income": r"ingreso|sueldo|salario",
    "amount": r"monto|importe|cantidad",
    "term": r"plazo|cuotas|meses",
    "employment": r"ocupaci[oó]n|situaci[oó]n laboral|tipo de trabajo",
    "tenure": r"antig[uü]edad",
}
BLOCKED=r"contrase[nñ]a|password|\bpin\b|\botp\b|c[oó]digo de verificaci[oó]n|n[úu]mero de tarjeta|cuenta bancaria|captcha|token"

def describe(forms, origin):
    candidates = []
    for form in forms:
        if "has_restricted_action" not in form and host(form.get("action", "")) != host(origin):
            continue
        observed, required = set(), set()
        intervention = form.get("requires_intervention", False)
        for field in form.get("fields", []):
            label, field_type = field.get("label", ""), field.get("type", "")
            if field_type in {"password", "file"} or re.search(BLOCKED, label, re.I):
                intervention = True
                continue
            matches = [name for name, pattern in FIELDS.items() if re.search(pattern, label, re.I)]
            if "document_type" in matches:
                matches = ["document_type"]
            if field_type in {"email", "tel"}:
                matches = ["email" if field_type == "email" else "phone"]
            if len(matches) == 1:
                observed.add(matches[0])
                if field.get("required"):
                    required.add(matches[0])
            elif field.get("required"):
                intervention = True
        kind = form_kind(form)
        if kind in {"LOGIN", "IDENTITY_VERIFICATION", "CONTRACT_RISK"}:
            intervention = True
        related = kind in EVALUATION_FORMS or kind == "CREDIT_SIMULATOR"
        restricted = form.get("has_restricted_action", False) and not form.get("action_attributed", False)
        verified_purpose = related and form.get("explicit") and bool(observed) and not intervention and not restricted
        candidates.append({
            "kind": kind, "source": form.get("source", origin), "fields": sorted(observed),
            "product_context": form.get("heading") or form.get("title") or "",
            "required_fields": sorted(required), "authorized_fields": [],
            "evidence": {"heading": form.get("heading", ""), "buttons": form.get("buttons", [])[:4],
                         "fields": [{"label": field["label"], "type": field["type"],
                                     "required": bool(field.get("required"))}
                                    for field in form.get("fields", [])[:12]]},
            "model_suggestion": form.get("model_suggestion"),
            "verification_status": ("PUBLIC_PURPOSE_VERIFIED" if verified_purpose else
                                    "POSSIBLY_CREDIT_RELATED" if related else "OBSERVED"),
            "execution_authorized": False,
            "possible_next_steps": ["REVIEW_PUBLIC_SOURCE"],
            "requires_intervention": intervention or restricted,
        })
    return candidates


def candidate_urls(job):
    result = job.get("result") or {}
    urls = {}
    for item in [*result.get("results", []), *result.get("market_leads", [])]:
        url = item.get("url", "")
        try:
            target(url)
        except ValueError:
            continue
        if (not provider_name(url) or source_kind(url, item.get("title", "")) in
                {"COMPARATOR", "EDITORIAL", "PUBLIC_INFORMATION"}):
            continue
        urls.setdefault(host(url), url)
    return urls


def requirements(provider, forms, objective, dates):
    for form in forms:
        source = form.get("source", "")
        domain = host(source)
        if (not provider_name(source) or provider_name(source).casefold() != provider.casefold()
                or form.get("kind") not in EVALUATION_FORMS):
            continue
        for field in dict.fromkeys(form.get("required_fields", [])):
            if field not in FIELDS:
                continue
            objective_key = "term_months" if field == "term" else field
            known = field in {"amount", "term"} and objective.get(objective_key) is not None
            yield dict(field=field, required=True, channel="WEB", source=source,
                       observed_at=dates.get(domain) or next((value for key, value in dates.items() if provider_name("https://" + key + "/") == provider), None), status="OBSERVED", available=known,
                       purpose="Evaluación de crédito", sensitive=field not in {"amount", "term"},
                       data_type="number" if field in {"income", "amount", "term", "tenure"} else "text",
                       intervention=not known or bool(form.get("requires_intervention")))


def _safe_source(url):
    try:
        target(url)
        return True
    except ValueError:
        return False


async def discover_forms(job, inspector):
    plan = prepare(job)
    result = job.get("result") or {}
    urls = candidate_urls(job)
    observations = {}
    for item in result.get("results", []):
        navigation = item.get("navigation", {})
        if not navigation.get("pages_inspected") or (not item.get("observed_forms") and navigation.get("stop_reason") in {"STEP_LIMIT", "NO_PROGRESS"}):
            continue
        domain = host(item["url"])
        forms, _, reason = observations.get(domain, ([], True, None))
        reason = "USER_ACTION_REQUIRED" if "USER_ACTION_REQUIRED" in (reason, navigation.get("stop_reason")) else navigation.get("stop_reason")
        observations[domain] = (forms + item.get("observed_forms", []), True, reason)

    async def one(domain, url):
        try:
            inspection = await inspector(url, job.get("objective", {}))
            return domain, (inspection.get("observed_forms", []), inspection["status"] != "ERROR",
                            inspection.get("navigation", {}).get("stop_reason"))
        except (TimeoutError, ValueError, OSError):
            return domain, ([], False, "UNAVAILABLE")

    tasks = [asyncio.create_task(one(domain, url)) for domain, url in urls.items() if domain not in observations]
    stop = "FINISHED"
    try:
        for future in asyncio.as_completed(tasks, timeout=integer_env("SARELA_FORM_SCAN_SECONDS", 55, 10, 120)):
            domain, observation = await future
            observations[domain] = observation
    except TimeoutError:
        stop = "TIME_LIMIT"
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    dates = {host(item.get("url", "")): item.get("observed_at") for item in result.get("results", [])}
    by_provider = {}
    for domain, (forms, ok, reason) in observations.items():
        key = provider_name("https://" + domain + "/").casefold()
        if not key:
            continue
        prior, prior_ok, prior_reason = by_provider.get(key, ([], False, None))
        by_provider[key] = (prior + forms, prior_ok or ok,
                            "USER_ACTION_REQUIRED" if "USER_ACTION_REQUIRED" in (reason, prior_reason) else reason)
    for row in plan["entities"]:
        found = by_provider.get(row["provider"].casefold())
        if found is None:
            row["status"] = "CHANNEL_NOT_INSPECTED"
            continue
        forms, ok, reason = found
        verified_sources = sorted({form["source"] for form in forms
            if form.get("kind") in EVALUATION_FORMS and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
            and not form.get("requires_intervention")
            and provider_name(form.get("source", "")) == row["provider"] and _safe_source(form["source"])})
        row.update(
            consultation_sources=verified_sources,
            requirements=list(requirements(row["provider"], forms, job.get("objective") or {}, dates))[:40],
            forms=forms, candidate_fields=sorted({key for form in forms for key in form["fields"]}),
            required_fields=sorted({key for form in forms for key in form.get("required_fields", [])}),
            stop_reason=reason,
            status="USER_ACTION_REQUIRED" if reason == "USER_ACTION_REQUIRED" else
                   "FORM_FOUND" if any(form["kind"] in EVALUATION_FORMS for form in forms) else
                   "UNVERIFIED_FORMS" if forms else "FORM_NOT_FOUND" if ok else "CHANNEL_UNAVAILABLE",
        )
    forms_found = sum(len(item[0]) for item in observations.values())
    evaluation_forms = sum(form["kind"] in EVALUATION_FORMS for item in observations.values() for form in item[0])
    plan.update(
        stage="FORM_DISCOVERY_COMPLETE", forms_found=forms_found, inspected_count=sum(item[1] for item in observations.values()),
        candidate_count=len(urls), stop_reason=stop, evaluation_forms=evaluation_forms,
        candidate_fields=sorted({key for row in plan["entities"] for key in row.get("candidate_fields", [])}),
        required_fields=sorted({key for row in plan["entities"] for key in row["required_fields"]}),
        authorized_fields=[],
        message=f"Formularios públicos encontrados: {forms_found}. Ninguna entidad evaluó tu solicitud.",
    )
    from .reviewed_flow import enrich
    return enrich(job, plan)


async def exercise_fixture(page, profile):
    """Synthetic-only end-to-end exercise. Never navigates to a live destination."""
    if page.url!="about:blank": raise ValueError("Fixture only")
    await page.route("**/*",lambda route:route.abort())
    await page.set_content("""<form id="evaluation"><label>Correo<input type="email" required></label>
      <label>Monto<input type="number" required></label><button>Consultar</button></form>
      <output id="result"></output><script>
      document.querySelector('form').onsubmit=e=>{e.preventDefault();document.querySelector('output').textContent='Resultado de prueba: responderemos por correo';};
      </script>""")
    await page.get_by_label("Correo").fill(profile["email"])
    await page.get_by_label("Monto").fill(str(profile["amount"]))
    await page.get_by_role("button",name="Consultar").click()
    return await page.locator("#result").inner_text()
