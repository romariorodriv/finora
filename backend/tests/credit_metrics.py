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


def exercise_pilot(db):
    from fastapi.testclient import TestClient
    from unittest.mock import Mock
    from uuid import uuid4
    from agent_service.api.test_api import settings, ORIGIN
    from agent_service.api.main import create_app
    from agent_service.api.accounts import AccountSession

    accounts = Mock()
    accounts.profile.return_value = {"role": "USER"}
    tags = dict(utm_source="instagram", utm_medium="paid_social",
                utm_campaign="fx_piloto_01", utm_content="video_01")
    ctx = dict(product="fx", tags=tags)
    flags = dict(SARELA_PUBLIC_FX="1", SARELA_MONEY_ENABLED="1", SARELA_CREDIT_METRICS="1")
    with patch.dict(os.environ, flags):
        # Database lifetime belongs to main, not the app lifespan.
        client = TestClient(create_app(settings(), db, accounts, privacy=Mock()),
                            base_url="https://api.sarelaapp.com/api/v1/", headers={"Origin": ORIGIN})
        event = dict(**ctx, visit=str(uuid4()), event="preview_started")
        for _ in range(2):
            event["attempt"] = str(uuid4())
            for _ in range(2):
                assert client.post("public/events", json=event).status_code == 204
        for forged in ("signup_completed", "login_completed", "feedback_yes"):
            assert client.post("public/events", json=dict(event,event=forged)).status_code == 422
        assert client.post("public/events", json=dict(event,tags={"utm_source":"a@b.com"})).status_code == 422
        from decimal import Decimal
        snapshot = {"quotes": [{"company":"Test", "buy":Decimal("3.40"), "sell":Decimal("3.45")}],
                    "sources_checked":1, "unavailable":[]}
        with patch("agent_service.api.public.quotes.snapshot", return_value=snapshot):
            r = client.post("public/fx/compare", json=dict(currency="USD",counter="PEN",side="BUY",amount=100))
        vote = dict(**ctx, receipt=r.json()["receipt"], helpful=False, reason="coverage", comment="fixture")
        assert client.post("public/feedback", json=dict(vote,product="credit")).status_code == 422
        assert client.post("public/feedback", json=vote).status_code == 201
        assert client.post("public/feedback", json=vote).status_code == 409
        for created in (True, False):
            accounts.start.return_value = ("https://example.invalid",str(uuid4()))
            accounts.callback.return_value = AccountSession("opaque", created)
            assert client.post("auth/google/start",json={"attribution":ctx,"receipt":vote["receipt"]}).status_code == 200
            assert client.get("auth/google/callback?state=test",follow_redirects=False).status_code == 303
        report = "credit/metrics/pilot?product=fx&campaign="
        assert client.get(report+"fx_piloto_01").status_code == 403
        accounts.profile.return_value = {"role":"ADMIN"}
        assert client.get(report+"other").json() == {"events":[],"feedback":[]}
        data = client.get(report+"fx_piloto_01").json()
        assert {e["event"]:e["hits"] for e in data["events"]} == {
            "preview_started":2, "feedback_no":1, "signup_completed":1, "signup_after_result":1, "login_completed":1}, data
        assert all(all(e[k] == v for k,v in tags.items()) for e in data["events"])
        assert len(data["feedback"]) == 1 and data["feedback"][0]["comment"] == "fixture"
        qa_tags = dict(tags, utm_campaign="qa_pre_pauta_fx")
        assert client.post("public/events", json=dict(event,visit=str(uuid4()),attempt=str(uuid4()),tags=qa_tags)).status_code == 204
        report = "/api/v1/admin/pilot?product=fx"
        data = client.get(report).json()
        assert all(row["utm_campaign"] == "fx_piloto_01" for row in data["events"]), data
        assert data["feedback"][0]["comment"] == "fixture"
        qa = client.get(report+"&traffic=qa").json()
        assert qa["events"][0]["utm_campaign"] == "qa_pre_pauta_fx"
        assert not qa["feedback"]
        assert not client.get(report+"&campaign=unknown").json()["events"]
        assert len(client.get(report+"&traffic=all").json()["options"]) == 2
        users = client.get("/api/v1/admin/users").json()
        assert users["total"] == 2 and set(users["users"][0]) == {"email","role","created_at"}
        assert client.get("/api/v1/admin/credit-feedback").json()["feedback"] == []
        with patch.dict(os.environ, SARELA_CREDIT_METRICS="0"):
            assert client.post("public/feedback", json=vote).status_code == 503
        client.close()
        print("PASS: pilot UTM, attempts, verified ratings, OAuth conversions and ADMIN filters")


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
                    conn.execute("""CREATE TABLE app_users(id bigint primary key,
                        email text NOT NULL, role text NOT NULL DEFAULT 'USER', created_at timestamptz DEFAULT now());
                        INSERT INTO app_users(id,email) VALUES (7,'one@example.test'),(8,'two@example.test')""")
                with db.tx() as conn:
                    conn.execute(Path("backend/sql/V2_7__credit_research.sql").read_text())
                with db.tx() as conn:
                    conn.execute(Path("backend/sql/V2_9__pilot_metrics.sql").read_text())
                exercise_pilot(db)
                with db.tx() as conn:
                    conn.execute("DELETE FROM product_event_counts WHERE event LIKE 'fx:%'")
                exercise(db)
                print("PASS: ownership, uniqueness, failures, metrics, counters, deletion cascade")
            finally:
                db.close()
        finally:
            subprocess.run([*ctl,"stop"], check=True)


if __name__ == "__main__":
    main()

