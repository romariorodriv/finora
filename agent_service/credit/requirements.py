"""Build a read-only checklist from the model's observed field classifications."""

# Shared vocabulary, not a directory of institutions or predefined bank forms.
LABELS = {
    "document_type": "Tipo de documento",
    "document_number": "Número de documento",
    "phone": "Celular o teléfono",
    "email": "Correo electrónico",
    "first_name": "Nombres",
    "last_name": "Apellidos",
    "full_name": "Nombre completo",
    "birth_date": "Fecha de nacimiento",
    "income": "Ingresos",
    "employment": "Situación laboral",
    "amount": "Monto",
    "term": "Plazo",
    "consent": "Consentimiento",
    "marketing": "Publicidad",
    "authentication": "Autenticación o dato secreto",
    "other": "Campo por identificar",
}
OBJECTIVE_KINDS = frozenset(("amount", "term"))
PROFILE_KINDS = frozenset(LABELS) - OBJECTIVE_KINDS - {
    "consent", "marketing", "authentication", "other",
}


def build_requirements(fields, classifications, action, available=()):
    """Classify availability, not values, necessity, permission or eligibility.

    The caller has already validated the model decision against the observation.
    Profile availability is simulated in the CLI, never transmitted to OpenAI.
    """
    known = set(available)
    if not known <= PROFILE_KINDS:
        raise ValueError("Tipo de dato disponible no reconocido")
    by_id = {item["id"]: item["kind"] for item in classifications}
    result = {
        "missing_data": [],
        "available_data": [],
        "consents_to_review": [],
        "manual_review": [],
        "ignored_marketing": [],
        "execution_enabled": False,
    }
    for field in fields:
        kind = by_id[field["id"]]
        item = {
            "field_id": field["id"],
            "kind": kind,
            "label": field["label"] or LABELS[kind],
            "requiredness": "HTML_REQUIRED" if field["html_required"] else "UNCONFIRMED",
            **({"options": field["options"]} if "options" in field else {}),
        }
        if field["disabled"] or field["type"] in ("password", "file") or kind in ("authentication", "other"):
            result["manual_review"].append(item)
        elif kind == "marketing":
            # Never treat marketing preferences as a detail to auto-fill.
            bucket = "manual_review" if field["html_required"] else "ignored_marketing"
            result[bucket].append(item)
        elif kind == "consent":
            result["consents_to_review"].append(item)
        elif kind in OBJECTIVE_KINDS:
            result["available_data"].append({**item, "source": "OBJECTIVE"})
        elif action == "SIMULATOR_FOUND":
            # A public calculator should not solicit profile data.
            result["manual_review"].append(item)
        elif kind in known:
            result["available_data"].append({**item, "source": "SIMULATED_PROFILE"})
        else:
            result["missing_data"].append(item)
    return result
