"""Operational budgets, not limits on the number of lenders."""
import os

def integer_env(name, default, minimum, maximum):
    try: value=int(os.getenv(name,str(default)))
    except ValueError: value=default
    return max(minimum,min(maximum,value))

def investigation_seconds():
    return integer_env("SARELA_INVESTIGATION_SECONDS",300,90,1200)

def market_seconds():
    return min(investigation_seconds()-30,integer_env("SARELA_MARKET_SECONDS",180,20,1100))

def search_budget():
    return integer_env("SARELA_SEARCH_MAX_REQUESTS",12,1,60)
