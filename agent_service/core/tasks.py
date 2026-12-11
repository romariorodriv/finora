"""In-memory task store, single process only. Persistence is a later migration."""
import asyncio
import secrets
import time
import copy
import logging
import math
from .budget import investigation_seconds

class TaskManager:
    def __init__(self,orchestrator,ttl=900,max_jobs=32):
        self.orchestrator=orchestrator
        self.ttl=ttl
        self.max_jobs=max_jobs
        self.jobs={}
        self.running=set()
        self.slot=asyncio.Semaphore(1)
        self.max_pending=4

    def cleanup(self):
        now=time.monotonic()
        for key,job in list(self.jobs.items()):
            if now-job.get("finished",job["created"])>self.ttl and job["state"] not in ("INVESTIGATING","QUEUED"):
                del self.jobs[key]

    def view(self,job):
        return copy.deepcopy({k:v for k,v in job.items() if k not in ("owner","created","finished")})

    async def run(self,job,agent):
        try:
            def report(name,status):
                job["activity"][name]=status
            def publish(result):
                if job.get("objective",{}).get("research_only"):
                    job["result"]=copy.deepcopy(result)
            report.publish=publish
            async with self.slot:
                job["state"]="INVESTIGATING"
                investigation = (agent.investigate_objective(report, job["objective"]) if agent.investigate_objective and job.get("objective") else agent.investigate_with_progress(report) if agent.investigate_with_progress else agent.investigate())
                result=await asyncio.wait_for(investigation,timeout=investigation_seconds())
            job["result"]=result
            if job.get("objective",{}).get("research_only"):
                job["state"]="COMPLETED" if result.get("mode")=="discovery" else "FAILED"
            else:
                job["state"]="WAITING_DATA" if result.get("mode")=="discovery" else "FAILED"
        except asyncio.CancelledError:
            job["state"]="FAILED"
            raise
        except TimeoutError:
            job["state"] = "FAILED"
            if "result" in job:
                job["result"]["completion"] = "BUDGET_EXHAUSTED"
                job["result"].get("browser_metrics", {})["stop_reason"] = "TIME_LIMIT"
        except Exception:
            logging.getLogger(__name__).warning("Agent investigation failed: %s",agent.name)
            job["state"]="FAILED"
        finally:
            job["finished"]=time.monotonic()

    def start(self,owner,agent_name,objective=None):
        self.cleanup()
        active=[j for j in self.jobs.values() if j["state"] in ("QUEUED","INVESTIGATING")]
        if not owner or len(self.jobs)>=self.max_jobs or len(active)>=self.max_pending or any(j["owner"]==owner for j in active):
            raise ValueError("Invalid owner or agent busy")
        agent=self.orchestrator.get(agent_name)
        key=secrets.token_urlsafe(24)
        job={"id":key,"owner":owner,"agent":agent_name,"created":time.monotonic(),"state":"QUEUED","activity":{}}
        if objective is not None:
            job["objective"] = copy.deepcopy(objective)
        self.jobs[key]=job
        task=asyncio.create_task(self.run(job,agent))
        self.running.add(task)
        task.add_done_callback(self.running.discard)
        return self.view(job)

    def lookup(self,owner,key):
        self.cleanup()
        job=self.jobs.get(key)
        if not owner or not job or job["owner"]!=owner:
            raise KeyError(key)
        return job

    def finish(self,job,amount,consent,term_months=None):
        if job["state"]!="WAITING_DATA" or consent is not True or not math.isfinite(amount) or not 0.01<=amount<=1000000 or (term_months is not None and (type(term_months) is not int or not 1<=term_months<=120)):
            raise ValueError("Invalid state")
        objective = job.get("objective")
        if objective and (amount != objective.get("amount") or term_months != objective.get("term_months")):
            raise ValueError("Objective changed; start a new investigation")
        agent=self.orchestrator.get(job.get("agent","credit"))
        result=copy.deepcopy(job["result"])
        if term_months is not None:
            result["requested_term_months"]=term_months
        job["result"]=agent.finish(result,amount,consent)
        job["state"]="COMPLETED"
        return self.view(job)
