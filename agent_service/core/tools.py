"""Explicit capability registry. No arbitrary Python or shell execution."""
from dataclasses import dataclass
from typing import Awaitable, Callable

@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    execute: Callable[..., Awaitable]
    validate: Callable[[dict], bool]

    def schema(self):
        return {"type":"function","function":{"name":self.name,"description":self.description,"parameters":self.parameters}}

class ToolRegistry:
    def __init__(self, tools=()):
        self._tools={}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError("Duplicate tool")
            self._tools[tool.name]=tool

    def schemas(self):
        return [tool.schema() for tool in self._tools.values()]

    async def execute(self,name,args):
        tool=self._tools.get(name)
        if tool is None or not isinstance(args,dict) or not tool.validate(args):
            raise ValueError("Tool or arguments not allowed")
        return await tool.execute(**args)
