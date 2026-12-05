import unittest
from .core.agent import Agent,Orchestrator
from .core.engine import run_loop
from .core.tools import Tool,ToolRegistry
from .core.tasks import TaskManager

class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_loop_observes_tool_result(self):
        async def tool(index): return {"index":index}
        registry=ToolRegistry([Tool("read","Read",{"type":"object"},tool,lambda a:a=={"index":0})])
        seen=[]
        async def ask(messages,**kw):
            seen.append(list(messages))
            return {"tool_calls":[{"id":"1","type":"function","function":{"name":"read","arguments":"{\"index\":0}"}}]} if len(seen)==1 else {"content":"done"}
        result=await run_loop("test",{},registry,ask=ask)
        self.assertEqual(result.status,"FINISHED")
        self.assertEqual(result.observations,[{"index":0}])
        self.assertEqual(seen[1][-1]["role"],"tool")
    async def test_unknown_tool_blocked(self):
        async def ask(messages,**kw):
            return {"tool_calls":[{"id":"1","function":{"name":"shell","arguments":"{}"}}]}
        result=await run_loop("test",{},ToolRegistry(),ask=ask)
        self.assertEqual(result.status,"INVALID_TOOL")
    async def test_owner_isolation_and_finish(self):
        async def investigate(): return {"mode":"discovery"}
        registry=Orchestrator()
        registry.register(Agent("demo","demo",investigate,lambda r,a,c:{**r,"amount":a}))
        store=TaskManager(registry)
        job=store.start("alice","demo")
        await __import__("asyncio").gather(*store.running)
        with self.assertRaises(KeyError): store.lookup("bob",job["id"])
        result=store.finish(store.lookup("alice",job["id"]),100,True)
        self.assertEqual(result["state"],"COMPLETED")
        self.assertNotIn("owner",result)

    async def test_progress_is_reported_and_term_saved(self):
        async def investigate(): return {"mode":"discovery"}
        async def with_progress(report):
            report("Example","INVESTIGATING")
            report("Example","REVIEWED")
            return {"mode":"discovery"}
        registry=Orchestrator()
        registry.register(Agent("demo","demo",investigate,lambda r,a,c:{**r,"amount":a},with_progress))
        store=TaskManager(registry)
        job=store.start("alice","demo")
        await __import__("asyncio").gather(*store.running)
        current=store.lookup("alice",job["id"])
        self.assertEqual(current["activity"],{"Example":"REVIEWED"})
        self.assertEqual(store.finish(current,100,True,12)["result"]["requested_term_months"],12)
