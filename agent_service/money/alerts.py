"""One-shot alerts, shared public snapshots, optional SMTP. No AI in scheduler."""
from decimal import Decimal
from datetime import datetime, timezone
from email.message import EmailMessage
from os import getenv
from time import monotonic
from smtplib import SMTP_SSL
from ssl import create_default_context
from uuid import uuid4
import logging
from .quotes import snapshot, compare, reached

LOG = logging.getLogger(__name__)
FIELDS = """id,currency,counter,side,condition,target,channel,state,delivery,
 created_at,expires_at,last_checked_at,triggered_at,observed_rate,company,source_url,observed_at"""


def email_ready():
    return all(getenv(k) for k in ("SARELA_SMTP_HOST", "SARELA_SMTP_USER", "SARELA_SMTP_PASSWORD", "SARELA_SMTP_FROM"))


def list_alerts(db, owner):
    with db.tx() as conn:
        return conn.execute(f"SELECT {FIELDS} FROM money_alerts WHERE user_id=%s ORDER BY created_at DESC LIMIT 50",
                            (owner,)).fetchall()


def create(db, owner, body):
    with db.tx() as conn:
        # Serialize creation per owner, bound active alerts and avoid duplicate jobs.
        conn.execute("SELECT id FROM app_users WHERE id=%s FOR UPDATE", (owner,))
        count = conn.execute("SELECT count(*) AS n FROM money_alerts WHERE user_id=%s AND state='ACTIVE' AND expires_at>now()", (owner,)).fetchone()["n"]
        daily = conn.execute("SELECT count(*) AS n FROM money_alerts WHERE user_id=%s AND created_at>now()-interval '1 day'", (owner,)).fetchone()["n"]
        if count >= 10 or daily >= 20:
            return None
        return conn.execute(f"""INSERT INTO money_alerts(id,user_id,currency,counter,side,condition,target,channel)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
          (uuid4(), owner, body.currency, body.counter, body.side, body.condition, body.target, body.channel)).fetchone()


def cancel(db, owner, alert_id):
    with db.tx() as conn:
        return bool(conn.execute("""UPDATE money_alerts SET state='CANCELLED'
          WHERE id=%s AND user_id=%s AND state='ACTIVE' RETURNING id""", (alert_id, owner)).fetchone())


def alert_message(row):
    """Deterministic text for an observed-rate notification, not a quote or prediction."""
    side = "compra" if row["side"] == "BUY" else "venta"
    return (f"Tu alerta de {side} de {row['currency']} alcanzó el objetivo de {row['target']} {row['counter']}.\n"
            f"{row['company']}: {row['observed_rate']} {row['counter']} por {row['currency']}.\n"
            f"Fuente: {row['source_url']}\nConsulta: {row['observed_at']}\n"
            "Precio publicado referencial. Verifica disponibilidad, comisiones y vigencia antes de cambiar.\n"
            "Esta alerta se ejecuta una sola vez. Administra tus alertas en https://sarelaapp.com/.")


def pick_alert_quote(data, alert, now=None):
    """Rank only candidates that actually satisfy this alert and have a recent read."""
    now = now or datetime.now(timezone.utc)
    for quote in compare(data, alert["side"], Decimal(1)):
        if quote.get("availability") == "CLOSED":
            continue
        try:
            age = (now - datetime.fromisoformat(quote["observed_at"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= 120 and reached(quote["rate"], alert["target"], alert["condition"]):
            return quote
    return None


def send_email(to, row):
    if not email_ready():
        raise RuntimeError("SMTP_NOT_CONFIGURED")
    msg = EmailMessage()
    msg["Subject"] = "Sarela FX: se alcanzó tu alerta"
    msg["From"] = getenv("SARELA_SMTP_FROM")
    msg["To"] = to
    msg.set_content(alert_message(row))
    with SMTP_SSL(getenv("SARELA_SMTP_HOST"), int(getenv("SARELA_SMTP_PORT", "465")),
                  timeout=10, context=create_default_context()) as server:
        server.login(getenv("SARELA_SMTP_USER"), getenv("SARELA_SMTP_PASSWORD"))
        server.send_message(msg)


def run_once(db, lookup=snapshot, notify=send_email):
    with db.tx() as conn:
        conn.execute("UPDATE money_alerts SET state='EXPIRED' WHERE state='ACTIVE' AND expires_at<=now()")
        alerts = conn.execute("""SELECT a.*,u.email FROM money_alerts a JOIN app_users u ON u.id=a.user_id
          WHERE a.state='ACTIVE' AND a.expires_at>now() ORDER BY a.last_checked_at NULLS FIRST,a.created_at LIMIT 1000""").fetchall()
    # External I/O outside the database transaction; each claim below is atomic.
    data = {}
    count = 0
    for alert in alerts:
        pair = alert["currency"], alert["counter"]
        # Shared per-pair reads, never one request per user. Refresh a batch only
        # if processing took over two minutes; the shared quote cache still applies.
        if pair not in data or monotonic() - data[pair][0] > 120:
            data[pair] = (monotonic(), lookup(*pair))
        with db.tx() as conn:
            conn.execute("UPDATE money_alerts SET last_checked_at=now() WHERE id=%s AND state='ACTIVE'", (alert["id"],))
        quote = pick_alert_quote(data[pair][1], alert)
        if quote is None:
            continue
        with db.tx() as conn:
            row = conn.execute("""UPDATE money_alerts SET state='TRIGGERED',triggered_at=now(),observed_rate=%s,
               company=%s,source_url=%s,observed_at=%s,delivery=CASE WHEN channel='EMAIL' THEN 'PENDING' ELSE 'NONE' END
               WHERE id=%s AND state='ACTIVE' AND expires_at>now()
               RETURNING """ + FIELDS, (quote["rate"], quote["company"], quote["url"], quote["observed_at"], alert["id"])).fetchone()
        if not row:
            continue
        count += 1
        if row["channel"] == "EMAIL":
            # At-most-once attempt. No automatic resend after an ambiguous provider outcome.
            # Verify the account has not changed/deleted since the claim.
            with db.tx() as conn:
                recipient = conn.execute("""SELECT u.email FROM money_alerts a JOIN app_users u ON u.id=a.user_id
                   WHERE a.id=%s AND a.state='TRIGGERED' AND a.delivery='PENDING'""", (row["id"],)).fetchone()
            if recipient:
                result = "SENT"
                try:
                    notify(recipient["email"], row)
                except Exception:
                    result = "FAILED"
                    LOG.warning("MoneyCambio email delivery failed")
                with db.tx() as conn:
                    conn.execute("UPDATE money_alerts SET delivery=%s WHERE id=%s AND delivery='PENDING'", (result,row["id"]))
    return count
