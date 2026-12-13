import unittest
from decimal import Decimal
from unittest.mock import AsyncMock
from .agents.credit.channels import Preview, simulated_connector


class SimulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_authorized_previews(self):
        for channel, recipient in (("EMAIL", "demo@example.invalid"), ("WHATSAPP", "sandbox:demo"),
                                   ("API", "https://demo.invalid/apply")):
            with self.subTest(channel=channel):
                review = Preview(channel, recipient, "préstamo personal", Decimal("5000"), 12)
                deliver = AsyncMock(return_value="SIM-case")
                consent = AsyncMock(return_value=True)
                adapter = simulated_connector("Demo", review, consent, deliver)
                goal = dict(amount=5000, term_months=12)
                receipt = await adapter.execute({}, goal, "case")
                self.assertEqual(receipt.reference, "SIM-case")
                deliver.assert_awaited_once_with(recipient, review.content(), "case")
                consent.return_value = False
                for profile, objective in (({}, goal), ({"dni": "synthetic"}, goal), ({}, dict(goal, amount=2))):
                    with self.assertRaises(ValueError):
                        await adapter.execute(profile, objective, "case")
                self.assertEqual(deliver.await_count, 1)

    async def test_unverified_recipient(self):
        with self.assertRaises(ValueError):
            simulated_connector("Demo", Preview("EMAIL", "other@example.invalid", "préstamo personal",
                                                Decimal("100"), 6), AsyncMock(), AsyncMock())
