"""Read-only answers from attributed observations. No model or network calls."""
import re
from decimal import Decimal
from urllib.parse import urlsplit

from .comparison import compare, REFERENCE, range_evidence, TERM

RATE = re.compile(r"\bTCEA\s*(?:de|:|=)?\s*(\d{1,3}(?:[.,]\d{1,4})?)\s*%", re.I)


def attributed(row, evidence):
    try:
        url = urlsplit(evidence["source"])
        origin = urlsplit(row["url"])
        return (url.scheme == origin.scheme == "https" and url.hostname and not url.username
                and not url.query and not url.fragment and url.hostname == origin.hostname
                and not re.search(r"@|\d{8,}|https?://", evidence["text"]))
    except (KeyError, ValueError, TypeError):
        return False


def insight(text, context):
    if not context or not context.status or re.search(r"^¿?(?:que es|define|explica que|diferencia entre)", text):
        return
    topics = {
        "missing": r"falt|pendiente.*(?:verific|confirm)|por (?:validar|verificar|confirmar)",
        "source": r"fuente|evidencia|de donde|origen|enlace|obtuviste",
        "requirements": r"independiente|requisito|documentacion|honorario",
        "total": r"pagaria|pagando|cuota|pagar en total|monto total|pago total",
        "rate": r"\btea\b|tcea|tasas?|costo|barat|economica|interes",
        "terms": r"condiciones|entidades|plazos?|bancos?",
        "overview": r"encontraste|hallaste|descubriste|resultados|averiguaste",
    }
    topic = next((key for key, pattern in topics.items() if re.search(pattern, text)), None)
    if topic == "overview" and re.search(r"ayer|anterior|ultima|recupera|\\d", text):
        return
    if not topic or not (re.search(r"[?¿]|\b(cual|que|quien|cuanto|donde|como|sus|esas|esos|tienen|muestra\w*|compara|dime)\b", text)
                         or len(text.split()) <= 2 and not re.search(r"\d", text)):
        return
    if context.currency not in (None, "PEN"):
        return "No puedo aplicar condiciones en soles a una investigación en otra moneda."
    if not context.results:
        return f"Investigación {context.status}. Todavía no hay evidencias públicas disponibles."
    rows = []
    costs = []
    for model in context.results:
        row = model.model_dump()
        evidence = row["public_evidence"] = [e for e in row["public_evidence"] if attributed(row, e)]
        compare({"results": [row]}, context.amount, context.term)
        bank = row["bank"]
        dims = row["public_comparison"]
        if topic == "overview":
            facts = [e for e in evidence if not REFERENCE.search(e["text"])]
            quote = next((e for e in facts if e["kind"] == "rate"), facts[0] if facts else None)
            if quote:
                note = " (fuera del rango solicitado)" if "OUTSIDE_TEXT_RANGE" in dims.values() else ""
                rows.append(f"{bank}{note} — {quote['text']} ({quote['source']})")
            else:
                rows.append(f"{bank} — condiciones pendientes de verificar.")
            continue
        if topic == "missing":
            missing = [label for k, label in [("amount", "monto"), ("term", "plazo")] if dims[k] == "UNKNOWN"]
            missing += [label for kind, label in [("fee", "cargos"), ("requirement", "requisitos")]
                        if not any(e["kind"] == kind for e in evidence)]
            if not any(RATE.search(e["text"]) and not REFERENCE.search(e["text"]) for e in evidence):
                missing.append("TCEA")
            rows.append(f"{bank} — " + ", ".join(missing + ["cotización personalizada"]))
            continue
        matched = range_evidence(row, context.amount)
        values = set()
        ambiguous = False
        for e in evidence:
            line, url = e["text"], e["source"]
            if topic == "requirements" and (e["kind"] != "requirement" or
                    "independiente" in text and not re.search("independiente|honorario", line, re.I)):
                continue
            if topic in ("rate", "total") and e["kind"] not in ("rate", "fee"):
                continue
            if topic == "terms" and e["kind"] not in ("amount", "term"):
                continue
            label = "Ejemplo referencial" if REFERENCE.search(line) else "Texto publicado"
            if "OUTSIDE_TEXT_RANGE" in dims.values():
                label += ", fuera del rango solicitado"
            quote = f"{bank} — {label}: {line} ({url})"
            if quote not in rows:
                rows.append(quote)
            rates = RATE.findall(line)
            if e["kind"] == "rate" and re.search(r"\bTCEA\b", line, re.I) and (
                    len(rates) != 1 or re.search(r"desde|hasta|mínim|máxim|entre|variable", line, re.I)):
                ambiguous = True
            if (e["kind"] == "rate" and matched and matched["source"] == url and len(rates) == 1
                    and line.count("%") == 1 and not REFERENCE.search(line)
                    and not re.search(r"desde|hasta|mínim|máxim|entre|variable", line, re.I)
                    and dims["term"] == "WITHIN_TEXT_RANGE"
                    and any(v["source"] == url and v["kind"] == "term" and TERM.search(v["text"])
                            and not REFERENCE.search(v["text"]) for v in evidence)):
                values.add((Decimal(rates[0].replace(",", ".")), url))
        if topic == "requirements" and not any(line.startswith(bank + " — ") for line in rows):
            rows.append(f"{bank} — sin requisitos confirmados para ese perfil.")
        if len(values) == 1 and not ambiguous:
            rate, source = values.pop()
            costs.append((rate, bank, source))
    title = {"overview": "Encontré estas referencias públicas. Ninguna constituye una oferta personalizada.",
             "source": "Fuentes y evidencias", "missing": "Falta confirmar",
             "terms": "Condiciones públicas", "requirements": "Requisitos documentados",
             "rate": "No hay dos TCEA comparables para el monto y plazo. La TEA por sí sola no indica el costo total.",
             "total": "Falta una TCEA aplicable al monto y plazo para estimar el total."}[topic]
    costs.sort()
    if topic == "rate" and len({bank for _, bank, _ in costs}) >= 2:
        title = "Menor TCEA publicada entre rangos coincidentes (sin oferta personalizada): " + ", ".join(
            f"{bank} {rate}% ({url})" for rate, bank, url in costs if rate == costs[0][0])
    if topic == "total" and costs:
        title = "Estimaciones en soles con cuotas mensuales iguales, sin cargos adicionales. No son cotizaciones."
        rows = []
        for rate, bank, source in costs:
            monthly = (1 + float(rate) / 100) ** (1 / 12) - 1
            factor = monthly / (1 - (1 + monthly) ** -context.term) if monthly else 1 / context.term
            total = context.amount * factor * context.term
            rows.append(f"{bank} — S/ {total:,.2f} en {context.term} meses, usando TCEA {rate}% ({source})")
    if not rows:
        rows.append("Sin evidencia atribuible para esa consulta en " + ", ".join(r.bank for r in context.results))
    answer = title[:950]
    for line in rows:
        if len(answer) + len(line) > 2220:
            answer += "\nHay más detalles en Credit."
            break
        answer += "\n" + line
    if context.references > len(context.results):
        answer += "\nCobertura parcial de las entidades guardadas."
    return answer
