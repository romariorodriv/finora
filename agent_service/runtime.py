from .core.agent import Orchestrator
from .core.tasks import TaskManager
from .agents.credit.specialist import credit

from .agents.debt.specialist import debt

orchestrator=Orchestrator()
orchestrator.register(credit)
orchestrator.register(debt)
tasks=TaskManager(orchestrator)
