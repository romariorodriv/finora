"""Debt specialist: deterministic, conservative analysis of user-confirmed data."""
from ...core.agent import Agent

async def investigate():
    return {"mode":"discovery","results":[],"message":"Registra tus deudas y tu presupuesto."}

def finish(result, amount, consent):
    if not consent:
        raise ValueError("Consent required")
    return result

def analyze(debts, income, expenses):
    total=sum(d["balance"] for d in debts)
    known=all(d.get("payment") is not None for d in debts)
    payments=sum(d.get("payment") or 0 for d in debts)
    available=round(income-expenses,2) if income is not None and expenses is not None else None
    missing=[]
    if not debts: missing.append("deudas")
    if available is None: missing.append("ingresos y gastos esenciales")
    if not known: missing.append("cuotas")
    if any(d.get("rate") is None for d in debts): missing.append("tasas de interés")
    if any(not d.get("due") for d in debts): missing.append("vencimientos")
    if not debts: reply="Cuéntame a quién debes y cuánto. Puedes incluir préstamos familiares."
    elif available is None: reply="Ya tenemos tus deudas. ¿Cuánto recibes al mes y cuánto necesitas para tus gastos esenciales?"
    elif not known: reply="Necesito conocer las cuotas pendientes para calcular tu capacidad de pago."
    elif available < payments: reply="Tus cuotas superan tu presupuesto disponible. Revisemos opciones de negociación antes de asumir más deuda."
    elif missing: reply="Tu presupuesto cubre las cuotas registradas. Completemos los datos faltantes antes de priorizar pagos."
    else: reply="Tu presupuesto cubre las cuotas registradas. Podemos comparar estrategias de pago sin comprometer gastos esenciales."
    return {"total":round(total,2),"payments":round(payments,2) if known else None,"available":available,"missing":missing,"reply":reply}

debt=Agent("debt","Organizar deudas y evaluar capacidad de pago sin contratar créditos.",investigate,finish)
