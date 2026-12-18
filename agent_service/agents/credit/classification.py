"""Conservative requirement discovery; never infer eligibility from page access."""
import re
import unicodedata

FIELDS = {
    "document_type": r"tipo de (?:documento|identificacion)|tipo doc",
    "dni": r"\bdni\b|documento de identidad|numero de documento",
    "name": r"\bnombres?\b|apellidos?|nombre completo",
    "email": r"correo|e-mail|email",
    "phone": r"celular|telefono|\bmobile\b",
    "birth_date": r"fecha de nacimiento",
    "income": r"ingresos|sueldo|salario",
    "amount": r"monto del prestamo|importe del prestamo",
    "employment": r"ocupacion|situacion laboral|empleador",
}
EXCLUDE = r"cookie|marketing|estadistica|preferencias|newsletter|suscri|search|buscar"

CONSULTATION_FORMS = {"CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION"}
EVALUATION_FORMS = CONSULTATION_FORMS | {"CREDIT_APPLICATION"}


def form_kind(form):
    fields = form.get("fields", [])
    types = {field.get("type") for field in fields}
    labels = normalize(" ".join(field.get("label", "") for field in fields))
    buttons = normalize(" ".join(form.get("buttons", [])))
    local = normalize(form.get("context", "")) + " " + labels + " " + buttons
    context = local + " " + normalize(form.get("title", "") + " " + form.get("heading", ""))
    credit = re.search(r"credit|prestam|financiam|refinanci|hipotec", context)
    if (fields and types == {"search"}) or re.search(r"\bbuscar\b|\bsearch\b", buttons):
        return "SEARCH"
    if re.search(r"newsletter|suscri[bpc]|boletin", local):
        return "NEWSLETTER"
    if re.search(r"cookie|preferencias de privacidad", local):
        return "COOKIE_PREFERENCES"
    if re.search(r"otp|one-time-code|codigo (?:de )?verific|captcha", local):
        return "IDENTITY_VERIFICATION"
    if "password" in types or re.search(r"iniciar sesion|ingresar a (?:tu )?cuenta", local):
        return "LOGIN"
    if re.search(r"contratar|desembols|aceptar oferta|firmar", buttons):
        return "CONTRACT_RISK"
    if re.search(r"contact|escribenos|enviar mensaje|te llamamos", local):
        return "CONTACT"
    # Credit-related headings alone do not make a selector an application.
    meaningful = any(field.get("type") in {"email", "tel"} or
                     (field.get("type") not in {"search", "checkbox", "hidden", "radio"}
                      and normalize(str(field.get("label", ""))).strip()) for field in fields)
    if credit and re.search(r"\bcompar(?:a|ar|acion|e)\b", buttons) and meaningful:
        return "COMPARISON"
    if ("range" in types and types <= {"range", "checkbox", "hidden"}) or (credit and fields and buttons.strip() and re.search(r"simul|calcul", local)):
        return "CREDIT_SIMULATOR" if credit else "UNKNOWN"
    if not meaningful or not buttons.strip():
        return "UNKNOWN"
    if credit and (re.search(r"precalific|preaprob", local) or (re.search(r"precalific|preaprob", context) and re.search(r"consult|precalific|verificar|evaluar|continuar", buttons))):
        return "CREDIT_PREQUALIFICATION"
    if credit and (re.search(r"evaluacion crediticia|evaluar (?:mi |el )?credit|consulta(?:r)? (?:mi |el )?credit|(?:saber|ver|consulta(?:r)?) si (?:calific|aplic)|consulta(?:r)? (?:mi |el )?prestam", local)
                   or (re.search(r"evaluacion crediticia|consulta de (?:credit|prestam)|(?:saber|ver|consulta(?:r)?) si (?:calific|aplic)", context)
                       and re.search(r"consult|evaluar|verificar|continuar", buttons))):
        return "CREDIT_EVALUATION"
    if credit and re.search(r"solicitar|postular|solicitud de (?:prestam|credit)", local):
        return "CREDIT_APPLICATION"
    return "UNKNOWN"

def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.lower())
                   if not unicodedata.combining(c))

def candidates(item):
    if "observed_forms" in item:
        return sorted({key for form in item["observed_forms"] if form["kind"] in EVALUATION_FORMS
                       for key in form["fields"]})
    found = set()
    for field in item.get("fields", []):
        text = normalize(field.get("label", "") + " " + field.get("name", ""))
        if field.get("type") in ("search", "range", "checkbox") or re.search(EXCLUDE, text):
            continue
        for key, pattern in FIELDS.items():
            if re.search(pattern, text):
                found.add(key)
    return sorted(found)

async def summarize(results):
    for item in results:
        item["candidate_fields"] = candidates(item)
        item["ai_confirmed_fields"] = []
        item["offer_status"] = "NOT_EVALUATED"
    return sorted({f for item in results for f in item["candidate_fields"]})


ADVISORY_KINDS = EVALUATION_FORMS | {"CREDIT_SIMULATOR", "COMPARISON", "CONTACT"}


def apply_model_form_advice(content, forms):
    """Accept only indexed evidence on the current rendered form. Never elevate
    uncertain classifications or accept model-created fields/URLs/consent."""
    import json
    if not isinstance(content, str) or len(content) > 1800:
        return 0
    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        return 0
    if not isinstance(data, dict) or set(data) != {"forms"} or not isinstance(data["forms"], list):
        return 0
    accepted = 0
    for suggestion in data["forms"][:3]:
        if not isinstance(suggestion, dict) or set(suggestion) != {"index", "kind", "field_index", "button_index"}:
            continue
        index, kind = suggestion["index"], suggestion["kind"]
        field, button = suggestion["field_index"], suggestion["button_index"]
        if (not isinstance(kind, str) or kind not in ADVISORY_KINDS or
                any(type(i) is not int or i < 0 for i in (index, field, button)) or index >= min(6, len(forms))):
            continue
        form = forms[index]
        if (form_kind(form) != "UNKNOWN" or field >= min(12, len(form.get("fields", [])))
                or button >= min(8, len(form.get("buttons", [])))):
            continue
        observed = form["fields"][field]
        if not normalize(str(observed.get("label", ""))).strip() or not form["buttons"][button].strip():
            continue
        form["model_suggestion"] = {"kind": kind, "field_index": field, "button_index": button}
        accepted += 1
    return accepted
