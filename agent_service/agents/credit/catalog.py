"""Local persistent public-evidence cache; never stores user objectives or identities."""
import os
import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime, timezone
import logging

logger=logging.getLogger(__name__)
TTL=86400
LIMIT=500

def connect(path=None):
    p=Path(path or os.getenv("SARELA_CREDIT_CATALOG_PATH","data/credit-catalog.sqlite3"))
    p.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(p,timeout=2)
    db.execute("CREATE TABLE IF NOT EXISTS evidence (url TEXT PRIMARY KEY, observed REAL NOT NULL, payload TEXT NOT NULL)")
    return db

def safe_source(url):
    try:
        p=urlsplit(url)
        return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password and p.port in (None,443) and not p.query and not p.fragment
    except (ValueError,TypeError): return False

def save(item, path=None, now=None):
    if item.get("status")=="ERROR" or not safe_source(item.get("url","")): return
    now=time.time() if now is None else now
    evidence=[]
    for e in item.get("public_evidence",[]):
        if e.get("kind") in ("amount","term","rate","fee","requirement") and safe_source(e.get("source","")) and urlsplit(e["source"]).hostname==urlsplit(item["url"]).hostname:
            evidence.append({k:str(e[k])[:300] if k=="text" else e[k] for k in ("kind","text","source")})
    if not evidence: return
    # Only public evidence, no objectives, form metadata, conversation or user ID.
    value={"bank":str(item["bank"])[:160],"url":item["url"],"status":"CHANNEL_REVIEW_REQUIRED","fields":[],"public_evidence":evidence[:12],"observed_at":datetime.fromtimestamp(now,timezone.utc).isoformat()}
    try:
        db=connect(path)
        try:
            with db:
                db.execute("DELETE FROM evidence WHERE observed < ?",(now-TTL,))
                db.execute("INSERT OR REPLACE INTO evidence VALUES (?,?,?)",(value["url"],now,json.dumps(value,ensure_ascii=False)))
                db.execute("DELETE FROM evidence WHERE url IN (SELECT url FROM evidence ORDER BY observed DESC LIMIT -1 OFFSET ?)",(LIMIT,))
        finally: db.close()
    except (OSError,sqlite3.Error): logger.warning("Credit catalog write unavailable")

def load(path=None,now=None):
    now=time.time() if now is None else now
    try:
        db=connect(path)
        try:
            rows=db.execute("SELECT payload FROM evidence WHERE observed BETWEEN ? AND ? ORDER BY observed DESC LIMIT ?",(now-TTL,now,LIMIT)).fetchall()
            return [{**json.loads(row[0]),"cached":True} for row in rows]
        finally: db.close()
    except (OSError,sqlite3.Error,ValueError): 
        logger.warning("Credit catalog read unavailable")
        return []
