"""Specialists are registered explicitly, never instantiated from model text."""
from dataclasses import dataclass
from typing import Callable, Awaitable

@dataclass(frozen=True)
class Agent:
    name: str
    instructions: str
    investigate: Callable[[], Awaitable]
    finish: Callable[[dict,float,bool],dict]
    investigate_with_progress: Callable | None = None
    investigate_objective: Callable | None = None
    display_name: str = ""
    capabilities: tuple[str, ...] = ()
    requirements: tuple[str, ...] = ()
    available: bool = True

class Orchestrator:
    def __init__(self):
        self._agents={}
    def register(self,agent):
        if agent.name in self._agents:
            raise ValueError("Duplicate agent")
        self._agents[agent.name]=agent
    def get(self,name):
        if name not in self._agents:
            raise KeyError(name)
        return self._agents[name]
    def names(self):
        return sorted(self._agents)
