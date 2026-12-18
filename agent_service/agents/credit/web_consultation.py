"""Generic native HTML consultation transport, not a bank-specific scraper.

An institution must approve the exact public form page, POST endpoint and
response contract. Discovery chooses the fields; this transport independently
re-reads the live HTML and refuses changed/ambiguous forms before disclosure.
No JS execution, hidden fields, cookies, redirects, retries or free-form model
output are used during transmission.
"""
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
import asyncio
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from .application_executor import Connector, Receipt
from .autonomous_browser import FIELDS, BLOCKED
from .classification import form_kind, normalize
from ...core.institution_domains import same_public_site
from ...core.guardrails import target, public_addresses, PinnedHTTPS, fetch_public

CONSULT_FIELDS = frozenset({"document_type", "dni", "email", "phone", "name", "income", "birth_date", "amount", "term"})
RESPONSE_STATES = frozenset({"WAITING_EMAIL", "NO_OFFER", "MORE_DATA", "USER_ACTION_REQUIRED", "PREQUALIFIED", "OFFER_AVAILABLE"})


class PreflightBlocked(ValueError):
    """No personal data was transmitted."""


def endpoint_url(value):
    # Exact reviewed HTTPS endpoint, not a public read-only navigation URL.
    if not isinstance(value, str) or len(value) > 1000 or re.search(r"[\\\x00-\x20\x7f%]", value):
        raise ValueError("Invalid endpoint")
    p = urlsplit(value)
    if (p.scheme != "https" or not p.hostname or p.username is not None or p.password is not None
            or p.port not in (None, 443) or p.query or p.fragment or not p.path.startswith("/")
            or any(part in {".", ".."} for part in p.path.split("/"))):
        raise ValueError("Invalid endpoint")
    return value


@dataclass(frozen=True)
class WebPolicy:
    provider: str
    product_source: str
    privacy_url: str
    page: str
    endpoint: str
    revision: str
    allowed_fields: frozenset
    responses: dict

    def __post_init__(self):
        # Exact configured destinations, never discovered/model-selected ones.
        target(self.product_source)
        product_host = urlsplit(self.product_source).hostname
        for url in (self.product_source, self.privacy_url, self.page, self.endpoint):
            if not same_public_site(urlsplit(endpoint_url(url)).hostname, product_host):
                raise ValueError("Outside reviewed public site")
        target(self.page)
        if (not self.allowed_fields or not self.allowed_fields <= CONSULT_FIELDS
                or not re.fullmatch(r"[a-zA-Z0-9._-]{1,40}", self.revision)
                or not self.responses or not set(self.responses) <= RESPONSE_STATES
                or any(not isinstance(v, str) or not 12 <= len(v) <= 200 for v in self.responses.values())
                or len({normalize(v) for v in self.responses.values()}) != len(self.responses)):
            raise ValueError("Invalid reviewed consultation contract")


def policies_from_env(raw):
    """Explicit operator configuration. Empty by default; invalid config fails closed."""
    if not raw:
        return ()
    entries = json.loads(raw)
    if not isinstance(entries, list) or len(entries) > 20:
        raise ValueError("Invalid web consultation registry")
    policies = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {
            "provider", "product_source", "privacy_url", "page", "endpoint", "revision", "allowed_fields", "responses"
        }:
            raise ValueError("Invalid web consultation policy")
        policies.append(WebPolicy(**{**entry, "allowed_fields": frozenset(entry["allowed_fields"])}))
    if len({p.provider for p in policies}) != len(policies):
        raise ValueError("Duplicate provider")
    return tuple(policies)


class Forms(HTMLParser):
    """Small fail-closed parser for native forms; richer widgets require intervention."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.current, self.labels, self.label = [], None, {}, None
        self.control = self.option = self.button = None
        self.text, self.headings = [], []
        self.skip = 0
        self.heading = False
        self.unsafe = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in {"script", "style", "template", "noscript"}:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in {"base", "iframe"} or "form" in a or "data-sitekey" in a:
            self.unsafe = True
        if tag in {"h1", "h2", "title"}:
            self.heading = True
        if tag == "form":
            if self.current is not None:
                self.unsafe = True
            self.current = {"attrs": a, "fields": [], "buttons": [], "text": [], "unsafe": False}
            self.forms.append(self.current)
        if tag == "label":
            self.label = {"for": a.get("for"), "text": [], "controls": []}
        if not self.current:
            return
        if tag in {"fieldset", "input", "select", "textarea", "button"} and (
                "disabled" in a or "hidden" in a or "style" in a or "readonly" in a):
            self.current["unsafe"] = True
        if "hidden" in a or a.get("aria-hidden") == "true":
            self.current["unsafe"] = True
        if any(k.startswith("on") for k in a) or any(k in a for k in ("formaction", "formmethod", "formenctype", "formtarget", "formnovalidate")):
            self.current["unsafe"] = True
        if tag in {"input", "select", "textarea"}:
            kind = a.get("type", "text").lower() if tag == "input" else tag
            if kind == "submit":
                self.current["buttons"].append(a.get("value", ""))
                if a.get("name"):
                    self.current["unsafe"] = True
                return
            field = {"attrs": a, "type": kind, "options": [], "label": ""}
            self.current["fields"].append(field)
            if self.label is not None:
                self.label["controls"].append(field)
            if tag == "select":
                self.control = field
            if kind not in {"text", "tel", "email", "number", "date", "select"} or "multiple" in a:
                self.current["unsafe"] = True
        if tag == "option" and self.control is not None:
            self.option = {"value": a.get("value"), "text": [], "disabled": "disabled" in a}
            self.control["options"].append(self.option)
        if tag == "button" and a.get("type", "submit").lower() == "submit":
            self.button = []
            if a.get("name"):
                self.current["unsafe"] = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template", "noscript"}:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in {"h1", "h2", "title"}:
            self.heading = False
        if tag == "label" and self.label is not None:
            label = " ".join(self.label["text"]).strip()
            if self.label["for"]:
                self.labels[self.label["for"]] = label
            for control in self.label["controls"]:
                control["label"] = label
            self.label = None
        if tag == "select":
            self.control = self.option = None
        if tag == "option":
            self.option = None
        if tag == "button" and self.button is not None and self.current:
            self.current["buttons"].append(" ".join(self.button))
            self.button = None
        if tag == "form":
            self.current = None

    def handle_data(self, data):
        if self.skip:
            return
        self.text.append(data)
        if self.heading:
            self.headings.append(data)
        if self.current:
            self.current["text"].append(data)
        for part in (self.label, self.option):
            if part is not None:
                part["text"].append(data)
        if self.button is not None:
            self.button.append(data)


def _semantic(label, kind):
    if re.search(BLOCKED, label, re.I):
        return None
    matches = [key for key, pattern in FIELDS.items() if re.search(pattern, label, re.I)]
    if kind == "email":
        return "email"
    if kind == "tel":
        return "phone"
    if "document_type" in matches and kind == "select":
        return "document_type"
    if len(matches) != 1:
        return None
    key = matches[0]
    # The objective is in PEN and months; never assume other labels/units.
    if key == "term" and not re.search(r"meses|cuotas mensuales", normalize(label)):
        return None
    if key == "amount" and re.search(r"d[oó]lar|usd|eur|euro", label, re.I):
        return None
    if key == "birth_date" and kind != "date":
        return None
    return key


def form_payload(html, policy, profile):
    dom = Forms()
    dom.feed(html)
    if dom.unsafe or re.search(BLOCKED, " ".join(dom.text), re.I):
        raise PreflightBlocked("Intervention required")
    candidates = []
    for form in dom.forms:
        attrs = form["attrs"]
        if urljoin(policy.page, attrs.get("action", "")) != policy.endpoint:
            continue
        if (form["unsafe"] or attrs.get("method", "get").lower() != "post"
                or attrs.get("enctype", "application/x-www-form-urlencoded").lower() != "application/x-www-form-urlencoded"
                or attrs.get("target", "_self") != "_self" or "novalidate" in attrs
                or len(form["buttons"]) != 1 or len(form["fields"]) > 12
                or re.search(r"contrat|desembols|firmar|aceptar oferta|solicitar|postular", normalize(" ".join(form["buttons"])))):
            raise PreflightBlocked("Unsupported form")
        fields = []
        for field in form["fields"]:
            a = field["attrs"]
            label = field["label"] or dom.labels.get(a.get("id"), "") or a.get("aria-label") or a.get("placeholder") or a.get("name", "")
            if not a.get("name") or not re.fullmatch(r"[A-Za-z0-9_.\[\]-]{1,80}", a["name"]):
                raise PreflightBlocked("Unknown field")
            fields.append({**field, "label": label, "semantic": _semantic(label, field["type"])})
        kind = form_kind({"fields": fields, "buttons": form["buttons"],
                          "context": " ".join(form["text"]), "heading": " ".join(dom.headings)})
        if kind not in {"CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION"}:
            raise PreflightBlocked("Not a consultation")
        # No unsolicited optional values, no hidden values, no duplicate mapping.
        keys = [f["semantic"] for f in fields]
        if (None in keys or len(set(keys)) != len(keys) or len({f["attrs"]["name"] for f in fields}) != len(fields)
                or not set(keys) <= policy.allowed_fields
                or not set(profile) <= set(keys)
                or any("required" in f["attrs"] and f["semantic"] not in profile for f in fields)):
            raise PreflightBlocked("Fields changed")
        payload = {}
        for f in fields:
            key, attrs = f["semantic"], f["attrs"]
            if key not in profile:
                if attrs.get("value") or f["type"] == "select":
                    raise PreflightBlocked("Unapproved default")
                continue
            value = profile[key]
            if f["type"] == "select":
                if key != "document_type":
                    raise PreflightBlocked("Unsupported choice")
                choices = [o for o in f["options"] if not o["disabled"] and
                           normalize(" ".join(o["text"]).strip()) == normalize(value)]
                if len(choices) != 1 or choices[0]["value"] is None or not choices[0]["value"]:
                    raise PreflightBlocked("Choice changed")
                value = choices[0]["value"]
            try:
                if f["type"] == "number" or key in {"amount", "term", "income"}:
                    numeric = Decimal(value)
                    if not numeric.is_finite() or any(
                            name in attrs and ((numeric < Decimal(attrs[name])) if name == "min" else
                                               (numeric > Decimal(attrs[name]))) for name in ("min", "max")):
                        raise PreflightBlocked("Numeric bound changed")
                    if attrs.get("step") not in (None, "any"):
                        step = Decimal(attrs["step"])
                        if step <= 0 or (numeric - Decimal(attrs.get("min", "0"))) % step:
                            raise PreflightBlocked("Numeric step changed")
                if (len(value) > int(attrs.get("maxlength", "254"))
                        or len(value) < int(attrs.get("minlength", "0"))
                        or ("pattern" in attrs and re.fullmatch(attrs["pattern"], value) is None)):
                    raise PreflightBlocked("Validation changed")
            except (ValueError, InvalidOperation, re.error):
                raise PreflightBlocked("Unsupported validation") from None
            payload[attrs["name"]] = value
        candidates.append(payload)
    if len(candidates) != 1:
        raise PreflightBlocked("Form missing or ambiguous")
    return candidates[0]


def _get(policy):
    host, _ = target(policy.page)
    status, headers, body = fetch_public(policy.page, policy.page, "GET", public_addresses(host)[0])
    if status != 200 or headers.get("content-type", "").split(";")[0].lower() != "text/html":
        raise PreflightBlocked("Form unavailable")
    return body.decode("utf-8", errors="strict")


def _post(policy, payload):
    parsed = urlsplit(policy.endpoint)
    conn = PinnedHTTPS(parsed.hostname, public_addresses(parsed.hostname)[0])
    try:
        conn.request("POST", parsed.path, body=urlencode(payload).encode(),
                     headers={"Content-Type": "application/x-www-form-urlencoded",
                              "Accept": "text/html", "Accept-Encoding": "identity",
                              "User-Agent": "Sarela authorized credit consultation", "Connection": "close"})
        response = conn.getresponse()
        if not 200 <= response.status < 300 or response.getheader("Content-Type", "").split(";")[0].lower() != "text/html":
            raise ValueError("Unknown response")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Response too large")
        return raw.decode("utf-8", errors="strict")
    finally:
        conn.close()


def reviewed_channel(policy, observed_fields, *, get=_get, post=_post):
    from .reviewed_flow import ReviewedChannel
    fields = frozenset(observed_fields)
    if not fields or not fields <= policy.allowed_fields:
        raise ValueError("Unapproved fields")
    fingerprint = hashlib.sha256(json.dumps({
        "page": policy.page, "endpoint": policy.endpoint, "fields": sorted(fields),
        "responses": policy.responses, "allowed_fields": sorted(policy.allowed_fields),
        "revision": policy.revision,
    }, sort_keys=True).encode()).hexdigest()[:32]

    async def execute(profile, objective, key):
        if set(profile) != fields:
            raise PreflightBlocked("Data changed")
        try:
            html = await asyncio.to_thread(get, policy)
            payload = form_payload(html, policy, profile)
        except Exception:
            raise PreflightBlocked("Live form unavailable or changed") from None
        # From here on an exception is ambiguous. Never repeat or follow a redirect.
        html = await asyncio.to_thread(post, policy, payload)
        dom = Forms()
        dom.feed(html)
        # Reviewers provide exact response messages, not regexes or fuzzy words.
        # Do not infer an offer from the presence of generic promotional copy.
        messages = {" ".join(normalize(t).split()) for t in dom.text if t.strip()}
        matches = [state for state, phrase in policy.responses.items()
                   if " ".join(normalize(phrase).split()) in messages]
        if len(matches) != 1:
            raise ValueError("Unknown consultation outcome")
        return Receipt(matches[0], key)

    return ReviewedChannel(Connector(policy.provider, "CONSULT", fields, execute),
                           policy.product_source, fingerprint, policy.privacy_url,
                           web_page=policy.page, web_endpoint=policy.endpoint)
