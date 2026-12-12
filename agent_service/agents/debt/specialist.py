"""Debt specialist: deterministic budget analysis, no external disclosure."""
from decimal import Decimal
from ...core.agent import Agent

async def analyze(progress=None, objective=None):
    o=objective or {}
    debts=o.get("debts",[])
    total=sum((Decimal(str(d["balance"])) for d in debts),Decimal(0))
    known=bool(debts) and all(d.get("payment") is not None for d in debts)
    payments=sum((Decimal(str(d["payment"])) for d in debts if d.get("payment") is not None),Decimal(0))
    income=o.get("income")
    expenses=o.get("expenses")
    margin=Decimal(str(income))-Decimal(str(expenses))-payments if income is not None and expenses is not None and known else None
    missing=[]
    if income is None: missing.append("ingresos mensuales")
    if expenses is None: missing.append("gastos esenciales")
    if not known: missing.append("cuotas por confirmar")
    if progress: progress("Análisis del presupuesto","REVIEWED")
    if missing: reply="Para completar el diagnóstico necesito: "+", ".join(missing)+"."
    elif margin<0: reply="Tus cuotas superan tu presupuesto. Revisa alternativas de renegociación antes de asumir otra deuda."
    else: reply="Tienes un margen mensual de S/ "+str(margin)+". Conserva una reserva antes de realizar pagos adicionales."
    return {"mode":"discovery","total":float(total),"monthly_payments":float(payments) if known else None,"monthly_margin":float(margin) if margin is not None else None,"missing":missing,"reply":reply}

def finish(result,amount,consent):
    raise ValueError("Debt does not submit applications")

debt = Agent("debt", "Organizar deudas declaradas y analizar presupuesto.", analyze, finish,
             investigate_objective=analyze, display_name="Sarela Debt",
             capabilities=("analyze",), requirements=("debts",))
