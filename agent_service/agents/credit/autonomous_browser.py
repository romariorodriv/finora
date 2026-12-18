"""Credit-specific interpretation of public Browser Engine observations."""
import json
import re

from .application import prepare, provider_name, host
from .classification import EVALUATION_FORMS, form_kind
from ...core.guardrails import target


FIELDS = {
    "document_type": r"tipo de (?:documento|identificaci[oó]n)|tipo doc",
    "dni": r"\bdni\b|documento de identidad|n[uú]mero de documento|n[°º.]?\s*(?:de )?documento",
    "email": r"e-?mail|correo",
    "phone": r"celular|tel[eé]fono|m[oó]vil",
    "name": r"nombre|apellido",
    "birth_date": r"fecha de nacimiento|fecha nacimiento|date of birth",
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
        candidate = {
            "kind": kind, "source": form.get("source", origin), "fields": sorted(observed),
            "product_context": form.get("heading") or form.get("title") or "",
            "required_fields": sorted(required), "authorized_fields": [],
            "evidence": {"heading": form.get("heading", ""), "buttons": form.get("buttons", [])[:4],
                         "fields": [{"label": field["label"], "type": field["type"],
                                     "required": bool(field.get("required"))}
                                    for field in form.get("fields", [])[:12]]},
            "verification_status": ("PUBLIC_PURPOSE_VERIFIED" if verified_purpose else
                                    "POSSIBLY_CREDIT_RELATED" if related else "OBSERVED"),
            "execution_authorized": False,
            "possible_next_steps": ["REVIEW_PUBLIC_SOURCE"],
            "requires_intervention": intervention or restricted,
        }
        if kind == "UNKNOWN" and form.get("model_suggestion"):
            candidate["model_suggestion"] = form["model_suggestion"]
        candidates.append(candidate)
    return candidates


def requirements(provider, forms, objective, dates):
    for form in forms:
        source = form.get("source", "")
        if (not provider_name(source) or provider_name(source).casefold() != provider.casefold()
                or form.get("kind") not in EVALUATION_FORMS):
            continue
        for field in dict.fromkeys(form.get("required_fields", [])):
            if field not in FIELDS:
                continue
            objective_key = "term_months" if field == "term" else field
            known = field in {"amount", "term"} and objective.get(objective_key) is not None
            yield dict(field=field, required=True, channel="WEB", source=source,
                       observed_at=dates.get(source), status="OBSERVED", available=known,
                       purpose="Evaluación de crédito", sensitive=field not in {"amount", "term"},
                       data_type="number" if field in {"income", "amount", "term", "tenure"} else "text",
                       intervention=not known or bool(form.get("requires_intervention")))


def _safe_source(url):
    try:
        target(url)
        return True
    except ValueError:
        return False


def build_application_plan(job, registry=None):
    """Project the durable research result; deliberately no browser, model or writes.

    Historical jobs are readable too. Missing observations are not a request to
    inspect again, and failed observations are not successful inspections.
    """
    plan = prepare(job)
    result = job.get("result") or {}
    by_provider = {}
    dates = {}
    for item in result.get("results", []):
        key = provider_name(item.get("url", ""))
        if not key or item.get("cached") or item.get("memory_reused"):
            continue
        navigation = item.get("navigation") or {}
        if not navigation:
            continue
        found = by_provider.setdefault(key, {"forms": {}, "ok": False, "reasons": []})
        ok = bool(navigation.get("pages_inspected")) and item.get("status") != "ERROR"
        found["ok"] |= ok
        if reason := navigation.get("stop_reason"):
            found["reasons"].append(reason)
        if not ok:
            continue
        for form in item.get("observed_forms", []):
            source = form.get("source", "")
            if not _safe_source(source) or provider_name(source) != key:
                continue
            # Preserve distinct forms and security flags; discard only the old,
            # non-authoritative model label when recognizing duplicate evidence.
            observed = {k: v for k, v in form.items() if k != "model_suggestion"}
            fingerprint = json.dumps(observed, sort_keys=True, ensure_ascii=False)
            found["forms"][fingerprint] = observed
            at = item.get("observed_at")
            if isinstance(at, str) and at > (dates.get(source) or ""):
                dates[source] = at

    for row in plan["entities"]:
        found = by_provider.get(row["provider"])
        if found is None:
            row["status"] = "CHANNEL_NOT_INSPECTED"
            continue
        forms = list(found["forms"].values())
        ok = found["ok"]
        reasons = found["reasons"]
        reason = "USER_ACTION_REQUIRED" if "USER_ACTION_REQUIRED" in reasons else (reasons[-1] if reasons else None)
        verified_sources = sorted({form["source"] for form in forms
            if form.get("kind") in EVALUATION_FORMS and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
            and not form.get("requires_intervention")})
        needs = {}
        for need in requirements(row["provider"], forms, job.get("objective") or {}, dates):
            key = (need["source"], need["field"])
            if key in needs:
                need["intervention"] |= needs[key]["intervention"]
            needs[key] = need
        row.update(
            consultation_sources=verified_sources,
            requirements=list(needs.values())[:40],
            forms=forms, candidate_fields=sorted({key for form in forms for key in form.get("fields", [])}),
            required_fields=sorted({key for form in forms for key in form.get("required_fields", [])}),
            stop_reason=reason,
            status="USER_ACTION_REQUIRED" if reason == "USER_ACTION_REQUIRED" else
                   "FORM_FOUND" if verified_sources else
                   "UNVERIFIED_FORMS" if forms else "FORM_NOT_FOUND" if ok else "CHANNEL_UNAVAILABLE",
        )
    forms_found = sum(len(item["forms"]) for item in by_provider.values())
    evaluation_forms = sum(form["kind"] in EVALUATION_FORMS for item in by_provider.values() for form in item["forms"].values())
    plan.update(
        stage="FORM_DISCOVERY_COMPLETE", forms_found=forms_found,
        inspected_count=sum(item["ok"] for item in by_provider.values()),
        attempted_count=len(by_provider), candidate_count=plan["entities_total"],
        stop_reason=(result.get("browser_metrics") or {}).get("stop_reason", "FINISHED"),
        evidence_source="STORED_RESEARCH",
        provider_calls=0,
        evaluation_forms=evaluation_forms,
        verified_evaluation_forms=sum(form["kind"] in EVALUATION_FORMS
            and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED" and not form.get("requires_intervention")
            for item in by_provider.values() for form in item["forms"].values()),
        candidate_fields=sorted({key for row in plan["entities"] for key in row.get("candidate_fields", [])}),
        required_fields=sorted({key for row in plan["entities"] for key in row["required_fields"]}),
        authorized_fields=[],
        message=f"Formularios públicos encontrados: {forms_found}. Ninguna entidad evaluó tu solicitud.",
    )
    from .reviewed_flow import enrich
    return enrich(job, plan, registry)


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
