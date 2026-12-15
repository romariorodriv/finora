from ...core.agent import Agent
from .discovery import discover
from .comparison import compare, range_evidence
from .eligibility import annotate

def finish(result,amount,consent):
    if not consent or not 0<amount<=1000000:
        raise ValueError("Invalid amount or consent")
    result["requested_amount"]=amount
    result["offers_verified"]=0
    for item in result["results"]:
        item["offer_status"]="NOT_EVALUATED"
        item["evaluation_reason"]="Canal de consulta personalizada no autorizado o no validado."
    compare(result, amount, result.get("requested_term_months"))
    for item in result["results"]:
        item["matched_range"] = range_evidence(item, amount)
    return annotate(result, amount, result.get("requested_term_months"))

credit = Agent("credit", "Investigar información pública de créditos sin solicitar ni contratar préstamos.",
               discover, finish, investigate_with_progress=discover, investigate_objective=discover,
               display_name="Sarela Credit", capabilities=("research", "continue", "change"),
               requirements=("amount",))
