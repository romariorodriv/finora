from decimal import Decimal, ROUND_HALF_UP

def estimate(profile, amount, term, annual_rate=25):
    """Illustrative fixed-payment scenario; no lender decision or actual TCEA."""
    d=lambda v: Decimal(str(v))
    rate=(1+d(annual_rate)/100)**(Decimal(1)/12)-1
    principal=d(amount)
    payment=principal*rate/(1-(1+rate)**(-term)) if rate else principal/term
    available=d(profile.income)-d(profile.expenses)-d(profile.debts)
    def money(v): return float(v.quantize(Decimal("0.01"),rounding=ROUND_HALF_UP))
    return {"annual_rate":annual_rate,"monthly_payment":money(payment),
            "available_before":money(available),"available_after":money(available-payment),
            "total_payment":money(payment*term),
            "debt_ratio_percent":money((d(profile.debts)+payment)/d(profile.income)*100),
            "illustrative":True}
