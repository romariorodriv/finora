"""Run with a systemd timer. No polling within the FastAPI process."""
from os import getenv
from ..api.config import Settings
from ..api.database import Database
from .alerts import run_once

def main():
    if getenv("SARELA_MONEY_ENABLED") != "1" or getenv("SARELA_MONEY_ALERTS") != "1":
        raise SystemExit("MoneyCambio alerts disabled")
    db = Database(Settings.from_env())
    db.open()
    try:
        print(f"MoneyCambio triggered={run_once(db)}")
    finally:
        db.close()

if __name__ == "__main__":
    main()
