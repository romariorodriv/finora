from .core.agent import Orchestrator
from .core.tasks import TaskManager
from .agents.credit.specialist import credit

orchestrator=Orchestrator()
orchestrator.register(credit)
tasks=TaskManager(orchestrator)
