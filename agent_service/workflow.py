"""Temporary per-user workflow. No real personal data or credit submissions."""
import asyncio
import secrets
import time
from .credit import discover

jobs={}
TTL=900
MAX_JOBS=32

def cleanup():
    now=time.monotonic()
    for key,job in list(jobs.items()):
        if now-job["created"]>TTL and job["state"]!="INVESTIGATING":
            del jobs[key]

def view(job):
    return {k:v for k,v in job.items() if k not in ("owner","created")}

async def run(job):
    try:
        result=await asyncio.wait_for(discover(),timeout=150)
        job["result"]=result
        job["state"]="WAITING_DATA" if result["mode"]=="discovery" else "FAILED"
    except Exception:
        job["state"]="FAILED"

def start(owner):
    cleanup()
    if len(jobs)>=MAX_JOBS or any(j["state"]=="INVESTIGATING" for j in jobs.values()):
        raise ValueError("Investigación ocupada")
    key=secrets.token_urlsafe(24)
    job={"id":key,"owner":owner,"created":time.monotonic(),"state":"INVESTIGATING"}
    jobs[key]=job
    asyncio.create_task(run(job))
    return view(job)

def lookup(owner,key):
    cleanup()
    job=jobs.get(key)
    if not job or job["owner"]!=owner:
        raise KeyError(key)
    return job

def finish(job,amount,consent):
    if job["state"]!="WAITING_DATA" or not consent or not 0<amount<=1000000:
        raise ValueError("Estado o datos inválidos")
    job["state"]="COMPLETED"
    job["result"]["requested_amount"]=amount
    job["result"]["offers_verified"]=0
    for item in job["result"]["results"]:
        item["offer_status"]="NOT_EVALUATED"
        item["evaluation_reason"]="Canal de consulta personalizada no autorizado o no validado."
    return view(job)
