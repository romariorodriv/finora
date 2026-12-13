from .core.agent import Orchestrator
from .agents.credit.specialist import credit
from .agents.debt.specialist import debt

orchestrator=Orchestrator()
orchestrator.register(credit)
if __import__("os").getenv("SARELA_INTERNAL_DEBT") == "true":
    orchestrator.register(debt)
