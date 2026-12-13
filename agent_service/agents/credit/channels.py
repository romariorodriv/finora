"""Reviewed message previews for the existing connector contract. No network transport."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from .application_executor import Connector, Receipt


@dataclass(frozen=True)
class Preview:
    channel: Literal["EMAIL", "WHATSAPP", "API"]
    recipient: str
    product: str
    amount: Decimal
    term_months: int

    def content(self):
        if self.channel == "API":
            return {"product": self.product, "amount": str(self.amount), "term_months": self.term_months}
        return f"Solicito una evaluación para {self.product} de S/ {self.amount} a {self.term_months} meses."


def simulated_connector(provider, preview, authorize, transport):
    """Only an injected sandbox transport can receive these reserved destinations."""
    recipients = {"EMAIL": "demo@example.invalid", "WHATSAPP": "sandbox:demo", "API": "https://demo.invalid/apply"}
    if (preview.channel not in recipients or preview.recipient != recipients[preview.channel]
            or preview.product != "préstamo personal" or not 0 < preview.amount <= 1000000
            or not 1 <= preview.term_months <= 120):
        raise ValueError("Unsupported simulation")

    async def run(profile, objective, key):
        if (profile or Decimal(str(objective.get("amount"))) != preview.amount
                or objective.get("term_months") != preview.term_months):
            raise ValueError("Scope changed")
        if not await authorize(provider, preview, key):
            raise ValueError("Consent unavailable")
        confirmation = await transport(preview.recipient, preview.content(), key)
        if confirmation != "SIM-" + key:
            raise ValueError("Missing receipt")
        return Receipt("INCONCLUSIVE", confirmation)

    return Connector(provider, "APPLY", frozenset(), run)
