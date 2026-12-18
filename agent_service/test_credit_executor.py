import unittest
from .agents.credit.application_executor import Connector, Receipt, execute
class ExecutorTests(unittest.IsolatedAsyncioTestCase):
    def job(self):
        return {"id":"test","objective":{"amount":1000},"result":{"results":[{"url":"https://www.example.com/creditos"}]}}
    async def test_no_live_connector(self):
        with self.assertRaises(ValueError):
            await execute(self.job(),[{"provider":"example.com","action":"CONSULT","consent":True}],{})
    async def test_injected_connector_and_no_duplicate(self):
        calls=[]
        async def fake(profile,objective,key):
            calls.append((profile,objective,key))
            return Receipt("WAITING_EMAIL","synthetic")
        registry={"example.com":Connector("example.com","CONSULT",frozenset({"email"}),fake)}
        job=self.job()
        auth=[{"provider":"example.com","action":"CONSULT","consent":True}]
        rows=await execute(job,auth,{"email":"test@example.invalid"},registry=registry)
        self.assertEqual(rows[0]["status"],"WAITING_EMAIL")
        self.assertNotIn("email",str(rows))
        with self.assertRaises(ValueError):
            await execute(job,auth,{"email":"test@example.invalid"},registry=registry)
        self.assertEqual(len(calls),1)
    async def test_wrong_action_or_extra_data_blocked(self):
        async def fake(*args):
            self.fail("Must not call connector")
        registry={"example.com":Connector("example.com","CONSULT",frozenset({"email"}),fake)}
        for action,profile in [("APPLY",{"email":"test@example.invalid"}),("CONSULT",{"email":"test@example.invalid","dni":"12345678"})]:
            with self.assertRaises(ValueError):
                await execute(self.job(),[{"provider":"example.com","action":action,"consent":True}],profile,registry=registry)
