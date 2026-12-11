from .core.agent import Orchestrator
from .agents.credit.specialist import credit
from .agents.debt.specialist import debt

orchestrator=Orchestrator()
orchestrator.register(credit)
orchestrator.register(debt)
