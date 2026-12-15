"""Transport for documented partner evaluation APIs, never for discovered forms.

A reviewed integration supplies the exact endpoint, response decoder, request
encoder and credentials from the institution. No bank contract is assumed.
"""
from urllib.parse import urlsplit
import json
import httpx
from .application_executor import Connector, Receipt, ALLOWED_FIELDS, STATUSES
from .reviewed_flow import ReviewedChannel
from .application import host


def build_partner_channel(*, provider, product_source, privacy_url, revision,
                          action, fields, endpoint, api_token, encode, decode,
                          transport=None):
    parsed = urlsplit(endpoint)
    fields = frozenset(fields)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment or parsed.query
            or host(endpoint) != host(product_source)
            or not isinstance(api_token, str) or not api_token.strip()
            or action not in {"CONSULT", "APPLY"} or not fields <= ALLOWED_FIELDS):
        raise ValueError("Partner API contract unavailable")

    async def send(profile, objective, key):
        if set(profile) != fields:
            raise ValueError("Unapproved fields")
        payload = encode(profile, objective)
        # Destination and body mapping are reviewed code, not derived from HTML or a model.
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False,
                                     transport=transport) as client:
            async with client.stream("POST", endpoint, json=payload, headers={
                "Authorization": "Bearer " + api_token, "Idempotency-Key": key,
                "Accept": "application/json",
            }) as response:
                if not 200 <= response.status_code < 300 or "application/json" not in response.headers.get("content-type", "").lower():
                    raise ValueError("Submission not confirmed")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 65536:
                        raise ValueError("Response exceeds contract")
        receipt = decode(json.loads(data))
        if not isinstance(receipt, Receipt) or receipt.status not in STATUSES:
            raise ValueError("Unrecognized partner result")
        return receipt

    return ReviewedChannel(Connector(provider, action, fields, send), product_source, revision, privacy_url)
