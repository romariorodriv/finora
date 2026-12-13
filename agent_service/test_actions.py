import unittest
from unittest.mock import AsyncMock
from uuid import uuid4
from .core.actions import simulate, FORM


class FormTests(unittest.IsolatedAsyncioTestCase):
    async def test_submission_and_ambiguous_receipt(self):
        consent = str(uuid4())
        for confirm in (True, False):
            permit = AsyncMock(return_value=dict(consent=consent, mode="SIMULATION", amount="5000", term=12))
            result = await simulate(consent, permit, confirm=confirm)
            self.assertEqual(result["state"], "SUBMITTED" if confirm else "SUBMISSION_UNCONFIRMED")
            permit.assert_awaited_once()

    async def test_changed_conditions_block_before_intent(self):
        permit = AsyncMock()
        result = await simulate(str(uuid4()), permit, FORM + '<input name="otp" required>')
        self.assertEqual(result["state"], "WAITING_FOR_USER")
        permit.assert_not_called()
