from pydantic import BaseModel, Field
from typing import Literal

class FinancialProfile(BaseModel):
    income: float = Field(gt=0, le=1000000, allow_inf_nan=False)
    expenses: float = Field(ge=0, le=1000000, allow_inf_nan=False)
    debts: float = Field(ge=0, le=1000000, allow_inf_nan=False)
    employment: Literal["DEPENDENT", "INDEPENDENT", "OTHER"]
    tenure_months: int | None = Field(default=None, ge=0, le=720)
    late_payments: Literal["YES", "NO", "UNKNOWN"] = "UNKNOWN"
