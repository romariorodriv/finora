import os
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch, Mock
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from .quotes import parse, compare, reached, eligible
from . import alerts
from ..api.money import router


def row(name, buy, sell):
    return {"company":name,"url":"https://example.org/","buy":Decimal(buy),"sell":Decimal(sell),
            "observed_at":datetime.now(timezone.utc).isoformat()}


class QuotesTest(unittest.TestCase):
    def test_public_adapters(self):
        self.assertEqual(parse("labels","<p>Compra 3.429 Dólares a soles Venta 3.455 Soles a dólares</p>","USD"),(Decimal("3.429"),Decimal("3.455")))
        self.assertEqual(parse("labels","<p>Compra S/ 3.4640 Venta S/ 3.4940</p>","USD"),(Decimal("3.4640"),Decimal("3.4940")))
        self.assertEqual(parse("anita","<p>1 EUR = 3.730 SOL</p><p>1 EUR = 3.850 SOL</p>","EUR"),(Decimal("3.730"),Decimal("3.850")))
        self.assertEqual(parse("seguro","<p>Compara el precio del dólar Compra Venta Cambio Seguro 3.4810 3.5050</p>","USD"),(Decimal("3.4810"),Decimal("3.5050")))
        self.assertEqual(parse("dxp","<p>T/C: Venta: $1.190 | S/4.141</p>","EUR","USD"),(None,Decimal("1.190")))
    def test_ambiguous_invalid_or_hidden_not_ranked(self):
        for html in ["<script>Compra 3.40 Venta 3.60</script>","Compra 3.60 Venta 3.40","Compra 3.40 Venta 3.60 Compra 3.10 Venta 3.20","Compra 0.00 Venta 3.40"]:
            self.assertIsNone(parse("labels",html,"USD"))
        self.assertIsNone(parse("labels","Compra 3.40 Venta 3.60","EUR"))
        self.assertFalse(eligible("JPY","PEN"))
    def test_correct_side_and_amount(self):
        data={"quotes":[row("A","3.45","3.49"),row("B","3.46","3.51")]}
        self.assertEqual(compare(data,"BUY",Decimal(100))[0]["company"],"A")
        self.assertEqual(compare(data,"BUY",Decimal(100))[0]["counter_amount"],Decimal("349.00"))
        self.assertEqual(compare(data,"SELL",Decimal(100))[0]["company"],"B")
        self.assertTrue(reached(Decimal("3.4"),Decimal("3.4"),"LTE"))
        self.assertFalse(reached(Decimal("3.39"),Decimal("3.4"),"GTE"))


class RouterTest(unittest.TestCase):
    def setUp(self):
        app=FastAPI()
        def owner(req: Request):
            if req.headers.get("x-session") != "yes":
                raise HTTPException(401)
            return {"userId":7}
        def origin(req: Request):
            if req.headers.get("origin") != "https://sarelaapp.com":
                raise HTTPException(403)
        app.include_router(router(None,owner,origin))
        self.client=TestClient(app)
        self.headers={"x-session":"yes","origin":"https://sarelaapp.com"}
    @patch.dict(os.environ,{"SARELA_MONEY_ENABLED":"1","SARELA_MONEY_ALERTS":"1"})
    def test_auth_origin_validation_and_quote(self):
        body={"currency":"USD","counter":"PEN","side":"BUY","amount":100}
        with patch("agent_service.api.money.quotes.snapshot",return_value={"quotes":[row("A","3.40","3.50")],"unavailable":[],"sources_checked":1}) as fetch:
            self.assertEqual(self.client.post("/api/v1/money/compare",json=body,headers={"origin":"https://sarelaapp.com"}).status_code,401)
            self.assertEqual(self.client.post("/api/v1/money/compare",json=body,headers={"x-session":"yes"}).status_code,403)
            self.assertEqual(self.client.post("/api/v1/money/compare",json={**body,"amount":0},headers=self.headers).status_code,422)
            r=self.client.post("/api/v1/money/compare",json=body,headers=self.headers)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["quotes"][0]["rate"],"3.50")
            fetch.assert_called_once_with("USD","PEN")
    @patch.dict(os.environ,{"SARELA_MONEY_ENABLED":"1","SARELA_MONEY_ALERTS":"1"})
    def test_alert_owner_and_unsupported(self):
        body={"currency":"USD","counter":"PEN","side":"BUY","condition":"LTE","target":3.4,"channel":"APP"}
        with patch("agent_service.api.money.alerts.create",return_value={"id":"example"}) as create:
            self.assertEqual(self.client.post("/api/v1/money/alerts",json=body,headers=self.headers).status_code,200)
            self.assertEqual(create.call_args.args[1],7)
            self.assertEqual(self.client.post("/api/v1/money/alerts",json={**body,"currency":"JPY"},headers=self.headers).status_code,422)
        with patch("agent_service.api.money.alerts.cancel",return_value=False) as cancel:
            alert_id=uuid4()
            self.assertEqual(self.client.delete(f"/api/v1/money/alerts/{alert_id}",headers=self.headers).status_code,404)
            cancel.assert_called_once_with(None,7,alert_id)
    @patch.dict(os.environ,{"SARELA_MONEY_ENABLED":"0"})
    def test_feature_flag(self):
        self.assertEqual(self.client.get("/api/v1/money/capabilities",headers=self.headers).json()["enabled"],False)
        self.assertEqual(self.client.post("/api/v1/money/compare",json={"currency":"USD","counter":"PEN","side":"BUY","amount":1},headers=self.headers).status_code,503)


@unittest.skipUnless(os.getenv("TEST_DSN"),"requires disposable PostgreSQL")
class PostgresAlertsTest(unittest.TestCase):
    def test_one_shot_owner_failure_expiry_and_cascade(self):
        import psycopg
        from psycopg.rows import dict_row
        from psycopg import sql
        conn=psycopg.connect(os.environ["TEST_DSN"],row_factory=dict_row)
        schema="money_test_"+uuid4().hex
        try:
            if conn.execute("SELECT current_database() AS n").fetchone()["n"]!="sarela_test_reset":
                self.skipTest("not disposable database")
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            conn.execute("CREATE TABLE app_users(id bigint PRIMARY KEY,email text)")
            conn.execute("INSERT INTO app_users VALUES(7,'one@example.invalid'),(8,'two@example.invalid')")
            conn.commit()
            migration=Path(__file__).resolve().parents[2]/"backend/sql/V2_8__money_alerts.sql"
            conn.execute(migration.read_text())
            conn.commit()
            class DB:
                @contextmanager
                def tx(self):
                    with conn.transaction(): yield conn
            db=DB()
            body=SimpleNamespace(currency="USD",counter="PEN",side="BUY",condition="LTE",target=Decimal("3.50"),channel="EMAIL")
            a=alerts.create(db,7,body)
            self.assertFalse(alerts.cancel(db,8,a["id"]))
            self.assertEqual(len(alerts.list_alerts(db,7)),1)
            self.assertEqual(len(alerts.list_alerts(db,8)),0)
            b=alerts.create(db,8,SimpleNamespace(**{**vars(body),"channel":"APP","target":Decimal("3.40")}))
            c=alerts.create(db,8,SimpleNamespace(**{**vars(body),"channel":"APP"}))
            with db.tx() as tx:
                tx.execute("UPDATE money_alerts SET expires_at=now()-interval '1 second' WHERE id=%s",(c["id"],))
            lookup=Mock(return_value={"quotes":[row("A","3.42","3.49")]})
            sender=Mock(side_effect=RuntimeError())
            self.assertEqual(alerts.run_once(db,lookup,sender),1)
            self.assertEqual(sender.call_count,1)
            self.assertEqual(lookup.call_count,1)
            self.assertEqual(alerts.list_alerts(db,7)[0]["delivery"],"FAILED")
            self.assertEqual(alerts.run_once(db,lookup,sender),0)
            self.assertEqual(sender.call_count,1)
            self.assertTrue(alerts.cancel(db,8,b["id"]))
            with db.tx() as tx:
                tx.execute("DELETE FROM app_users WHERE id=7")
            self.assertFalse(alerts.list_alerts(db,7))
        finally:
            conn.rollback()
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
            conn.commit()
            conn.close()
