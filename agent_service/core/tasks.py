"""In-memory task store, single process only. Persistence is a later migration."""
import asyncio
import secrets
import time
import copy
import logging

class TaskManager:
    def __init__(self,orchestrator,ttl=900,max_jobs=32):
        self.orchestrator=orchestrator
        self.ttl=ttl
        self.max_jobs=max_jobs
        self.jobs={}
        self.running=set()

    def cleanup(self):
        now=time.monotonic()
        for key,job in list(self.jobs.items()):
            if now-job["created"]>self.ttl and job["state"]!="INVESTIGATING":
                del self.jobs[key]

    def view(self,job):
        return copy.deepcopy({k:v for k,v in job.items() if k not in ("owner","created")})

    async def run(self,job,agent):
        try:
            def report(name,status):
                job["activity"][name]=status
            investigation=agent.investigate_with_progress(report) if agent.investigate_with_progress else agent.investigate()
            result=await asyncio.wait_for(investigation,timeout=150)
            job["result"]=result
            job["state"]="WAITING_DATA" if result.get("mode")=="discovery" else "FAILED"
        except asyncio.CancelledError:
            job["state"]="FAILED"
            raise
        except Exception:
            logging.getLogger(__name__).warning("Agent investigation failed: %s",agent.name)
            job["state"]="FAILED"

    def start(self,owner,agent_name):
        self.cleanup()
        if not owner or len(self.jobs)>=self.max_jobs or any(j["state"]=="INVESTIGATING" for j in self.jobs.values()):
            raise ValueError("Invalid owner or agent busy")
        agent=self.orchestrator.get(agent_name)
        key=secrets.token_urlsafe(24)
        job={"id":key,"owner":owner,"agent":agent_name,"created":time.monotonic(),"state":"INVESTIGATING","activity":{}}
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
        if job["state"]!="WAITING_DATA" or not consent:
            raise ValueError("Invalid state")
        agent=self.orchestrator.get(job.get("agent","credit"))
        job["result"]=agent.finish(copy.deepcopy(job["result"]),amount,consent)
        if term_months is not None:
            job["result"]["requested_term_months"]=term_months
        job["state"]="COMPLETED"
        return self.view(job)
