"""Run from root with python -m backend.tests.credit_metrics. Isolated PostgreSQL only."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
from unittest.mock import patch
from secrets import token_urlsafe

from agent_service.api.database import Database
from agent_service.api.test_credit import CreditApiTests, FOUND, PROFILE, OBJECTIVE


def exercise(db):
    case = CreditApiTests()
    try:
        client, _ = case.client(metrics=True, database=db)
        path = "/api/v1/credit/"
        with patch("agent_service.api.credit.search", return_value=FOUND):
            result = client.post(path+"search", json=OBJECTIVE).json()
        rating = {"research_id":result["research_id"], "helpful":False,
                  "reason":"incorrect", "comment":"fixture"}
        assert client.post(path+"feedback", json=rating, headers={"Origin":"https://wrong.invalid"}).status_code == 403
        with patch.dict(PROFILE, userId=8):
            assert client.post(path+"feedback", json=rating).status_code == 409
        assert client.post(path+"feedback", json=rating).status_code == 204
        assert client.post(path+"feedback", json=rating).status_code == 409
        for _ in range(2):
            assert client.post(path+"events", json={"event":"landing_view"}).status_code == 204
        other, _ = case.client(metrics=True, database=db)
        with patch("agent_service.api.credit.search", side_effect=RuntimeError):
            response = other.post(path+"search", json=OBJECTIVE)
            assert response.status_code == 502 and response.json()["research_id"]
        with patch.dict(PROFILE, role="ADMIN"):
            data = client.get(path+"metrics").json()
            assert data["summary"]["total"] == 2 and data["summary"]["failed"] == 1
            assert data["days"][0]["negative"] == 1 and data["reasons"][0]["reason"] == "incorrect"
            assert data["events"] == [{"event":"landing_view","hits":2}]
            assert "fixture" not in str(data)
        with db.tx() as conn:
            conn.execute("DELETE FROM app_users WHERE id=7")
            assert not conn.execute("SELECT id FROM credit_research").fetchone()
    finally:
        case.doCleanups()


def main():
    pg = Path(shutil.which("initdb") or "C:/Program Files/PostgreSQL/17/bin/initdb.exe").parent
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        cluster = home/"cluster"
        password = token_urlsafe(32)
        pw = home/"pw"
        pw.write_text(password, encoding="ascii")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.run([pg/"initdb","-D",cluster,"-U","tester","-A","scram-sha-256",
                        "--pwfile",pw,"-E","UTF8","--no-locale"], check=True, stdout=subprocess.DEVNULL)
        ctl = [pg/"pg_ctl","-D",cluster,"-w"]
        subprocess.run([*ctl,"-l",home/"log","-o",f"-h 127.0.0.1 -p {port}","start"], check=True)
        try:
            settings = type("Config", (), dict(db_user="tester", db_password=password,
                            db_url=f"postgresql://127.0.0.1:{port}/postgres"))
            db = Database(settings)
            db.open()
            try:
                with db.tx() as conn:
                    conn.execute("CREATE TABLE app_users(id bigint primary key); INSERT INTO app_users VALUES (7),(8)")
                with db.tx() as conn:
                    conn.execute(Path("backend/sql/V2_7__credit_research.sql").read_text())
                exercise(db)
                print("PASS: ownership, uniqueness, failures, metrics, counters, deletion cascade")
            finally:
                db.close()
        finally:
            subprocess.run([*ctl,"stop"], check=True)


if __name__ == "__main__":
    main()
