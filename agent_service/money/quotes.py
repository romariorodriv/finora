"""Public, read-only reference quotes. Never infer prices or follow user URLs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo
import re

import httpx

# No private APIs, no login, no transactions. Each adapter recognizes an explicitly
# labelled public rate, not arbitrary numbers. New sources are reviewed and added here.
SOURCES = (
    ("Kambista", "https://kambista.com/", "labels", ("USD",)),
    ("Rextie", "https://www.rextie.com/", "labels", ("USD",)),
    ("Anita", "https://casadecambioanita.com/", "anita", ("USD", "EUR", "BRL", "GBP")),
    ("Cambio Seguro", "https://cambioseguro.com/dolar-ocona", "seguro", ("USD",)),
    ("DXP Euro", "https://www.dxpeuro.com/index.php", "dxp", ("EUR",)),
)
RATE = r"([0-9]{1,5}[.,][0-9]{2,6})(?![\d.,])"
_CACHE = {}
_LOCK = Lock()


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible_text(html):
    parser = VisibleText()
    parser.feed(html)
    return " ".join(" ".join(parser.parts).split())


def source_availability(adapter, html, now=None):
    """Only recognize an explicit, dated closure on the reviewed provider page.

    Missing evidence stays UNKNOWN. The read time never proves a provider is open.
    """
    if adapter != "seguro":
        return "UNKNOWN"
    today = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/Lima"))
    months = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
              "agosto", "septiembre", "octubre", "noviembre", "diciembre")
    match = re.search(r"\bhoy\s+(\d{1,2})\s+de\s+([a-z]+)[^.]{0,150}\bno habr[aá] atenci[oó]n",
                      visible_text(html), re.I)
    if match and int(match.group(1)) == today.day and match.group(2).lower() == months[today.month-1]:
        return "CLOSED"
    return "UNKNOWN"


def parse(name, html, currency, counter="PEN"):
    text = visible_text(html)
    pen = r"(?:S\s*/\s*\.?\s*|PEN\s*)?"
    if name == "labels" and currency == "USD" and counter == "PEN":
        pattern = r"\bCompra\s*:?\s*" + pen + RATE + r"\s*(?:Dólares a soles\s*)?\bVenta\s*:?\s*" + pen + RATE
    elif name == "anita" and counter == "PEN":
        code = re.escape(currency)
        pattern = r"\b1\s*" + code + r"\s*=\s*" + RATE + r"\s*(?:SOL|PEN)\s*1\s*" + code + r"\s*=\s*" + RATE + r"\s*(?:SOL|PEN)\b"
    elif name == "seguro" and currency == "USD" and counter == "PEN":
        pattern = r"Compara el precio del dólar\s+Compra\s+Venta\s+Cambio Seguro\s+" + RATE + r"\s+" + RATE
    elif name == "dxp" and currency == "EUR" and counter in ("PEN", "USD"):
        match = re.search(r"T/C\s*:\s*Venta\s*:\s*\$\s*" + RATE + r"\s*\|\s*S/\s*" + RATE, text, re.I)
        if not match:
            return None
        return None, decimal(match.group(1 if counter == "USD" else 2))
    else:
        return None
    matches = set(re.findall(pattern, text, re.I))
    if len(matches) != 1:
        return None
    buy, sell = (decimal(v) for v in matches.pop())
    return (buy, sell) if buy and sell and buy <= sell else None


def decimal(value):
    try:
        d = Decimal(value.replace(",", "."))
        return d if Decimal("0.000001") <= d <= Decimal("100000") else None
    except (InvalidOperation, ValueError):
        return None


def eligible(currency, counter):
    return [source for source in SOURCES if currency in source[3] and
            (counter == "PEN" or source[2] == "dxp" and counter == "USD")]


def fetch(source, currency, counter):
    name, url, adapter, _ = source
    try:
        # Fixed reviewed HTTPS destinations; do not trust redirects or system proxies.
        with httpx.Client(timeout=httpx.Timeout(6, connect=4), follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", url, headers={"User-Agent": "SarelaMoneyCambio/1.0 (public rate references)"}) as response:
                response.raise_for_status()
                if "html" not in response.headers.get("content-type", "").lower():
                    return None
                age = int(response.headers.get("age", "0"))
                if age > 300:
                    return None
                chunks = bytearray()
                started = monotonic()
                for chunk in response.iter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > 2_000_000 or monotonic()-started > 10:
                        return None
                html = chunks.decode(response.encoding or "utf-8", errors="replace")
                rates = parse(adapter, html, currency, counter)
        if not rates or not any(rates):
            return None
        return {"company": name, "url": url, "buy": rates[0], "sell": rates[1],
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "availability": source_availability(adapter, html)}
    except (httpx.HTTPError, ValueError, LookupError):
        return None


def snapshot(currency, counter):
    """One bounded read per supported source per minute, shared across users."""
    key = currency, counter
    with _LOCK:
        cached = _CACHE.get(key)
        if cached and monotonic() - cached[0] < 60:
            return cached[1]
        sources = eligible(*key)
        # Avoid unbounded cache keys for arbitrary non-covered pairs.
        if not sources:
            return {"quotes": [], "unavailable": [], "sources_checked": 0}
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda s: fetch(s, *key), sources))
        data = {"quotes": [v for v in results if v], "unavailable": [s[0] for s,v in zip(sources,results) if not v],
                "sources_checked": len(sources)}
        _CACHE[key] = (monotonic(), data)
        return data


def compare(data, side, amount):
    # Buy foreign currency: customer pays firm's sell rate (lowest wins).
    # Sell foreign currency: customer receives firm's buy rate (highest wins).
    field = "sell" if side == "BUY" else "buy"
    rows = []
    for quote in data["quotes"]:
        if quote[field] is None:
            continue
        rate = quote[field]
        rows.append({**quote, "rate": rate, "counter_amount": (rate * amount).quantize(Decimal("0.01"))})
    return sorted(rows, key=lambda x: x["rate"], reverse=side == "SELL")


def reached(rate, target, condition):
    return rate <= target if condition == "LTE" else rate >= target
