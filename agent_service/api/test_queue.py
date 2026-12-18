"""Offline contract tests plus opt-in PostgreSQL integration.

Set SARELA_TEST_DSN to a dedicated disposable database named sarela_test*.
No production databases, no network submissions.
"""
import os
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from unittest import TestCase,skipUnless
from unittest.mock import Mock,patch
from uuid import uuid4

from fastapi.testclient import TestClient
from .main import create_app
from .test_api import settings,PROFILE,ORIGIN
from .queue import CreditQueue,check_state,check_activity,fingerprint
from .jobs import CreditJobs,Objective,JobError
from .public_knowledge import observations,publish


class QueueContractTests(TestCase):
    def test_internal_auth_and_contract(self):
        db,accounts,queue=Mock(),Mock(),Mock()
        queue.claim.return_value=None
        with patch.dict(os.environ,{"SARELA_TASK_WORKER_KEY":"local-test"}):
            with TestClient(create_app(settings(),db,accounts,queue=queue)) as client:
                worker=str(uuid4())
                key={"X-Sarela-Task-Key":"local-test"}
                base="/internal/v1/agent-tasks"
                body={"worker":worker,"agents":["credit"]}
                self.assertEqual(client.post(base+"/claim",json=body).status_code,401)
                queue.claim.assert_not_called()
                self.assertEqual(client.post(base+"/claim",json=body,headers=key).status_code,204)
                queue.claim.assert_called_once()
                route=base+"/"+str(uuid4())+"/runs/"+str(uuid4())
                self.assertEqual(client.post(route+"/heartbeat",json={"worker":worker},headers=key).status_code,204)
                self.assertEqual(client.post(route+"/intent",json={"worker":worker},headers=key).status_code,409)

    def test_validation_and_fencing(self):
        now=datetime.now(timezone.utc)
        task={"status":"RUNNING"}
        run={"status":"RUNNING","lease_until":now+timedelta(seconds=1)}
        CreditQueue.require(task,run,now)
        for old in (None,{"status":"RUNNING","lease_until":now},{"status":"COMPLETED","lease_until":now+timedelta(seconds=1)}):
            with self.assertRaises(JobError):
                CreditQueue.require(task,old,now)
        for value in ({"version":1,"budget":{}},{"version":2,"budget":{},"checkpoint":None}):
            with self.assertRaises(JobError):
                check_state(value)
        check_state({"version":1,"budget":{},"checkpoint":None})
        with self.assertRaises(JobError):
            check_activity({"x":True})
        self.assertEqual(fingerprint({"a":1,"b":2}),fingerprint({"b":2,"a":1}))

    def test_only_structured_public_facts_published(self):
        now=datetime.now(timezone.utc)
        url="https://www.viabcp.com/creditos/personal"
        item={"url":url,"observed_at":now.isoformat(),"status":"CHANNEL_REVIEW_REQUIRED",
              "navigation":{"page_urls":[url]},"public_evidence":[
                  {"source":url,"kind":"amount","text":"desde S/ 1,000 hasta S/ 20,000"},
                  {"source":url,"kind":"amount","text":"Mi DNI es 12345678"},
                  {"source":"https://example.com","kind":"term","text":"12 meses"}]}
        data=observations({"results":[item]},now)
        self.assertEqual(data[url][1],{"statements":{"amount":["desde S/ 1,000 hasta S/ 20,000"]}})
        self.assertFalse(observations({"results":[dict(item,cached=True)]},now))


    def test_new_provider_memory_preserves_only_observed_product_sources(self):
        from ..core.memory import credit_knowledge
        from ..agents.credit.discovery import related_public_sources
        now=datetime.now(timezone.utc)
        url="https://www.nueva-financiera.pe/creditos"
        product="https://productos.nueva-financiera.pe/prestamo-personal"
        foreign="https://otra-financiera.pe/prestamo-personal"
        result={"results":[{"url":url,"observed_at":now.isoformat(),
            "status":"CHANNEL_REVIEW_REQUIRED",
            "navigation":{"page_urls":[url,product,foreign]},
            "observed_products":[product,foreign],
            "public_evidence":[{"source":p,"kind":"term","text":"12 meses"}
                               for p in (url,product,foreign)]}]}
        facts=observations(result,now)
        self.assertNotIn(foreign,facts)
        self.assertNotIn("product_observed",facts[url][1])
        self.assertTrue(facts[product][1]["product_observed"])
        context={"publicKnowledge":[{"kind":"PRODUCT_TERMS","topic":"personal",
            "sourceUrl":p,"content":data[1],"verifiedAt":now.isoformat(),
            "expiresAt":(now+timedelta(hours=48)).isoformat(),"verification":"PUBLICLY_OBSERVED"}
            for p,data in facts.items()]}
        cached,_=credit_knowledge(context)
        self.assertEqual(cached[product]["observed_products"],[product])
        self.assertEqual(cached[url]["observed_products"],[])
        self.assertEqual(cached[product]["bank"],"nueva-financiera.pe")
        self.assertIn(("nueva-financiera.pe",product),related_public_sources(context,"personal",[]))
        self.assertEqual(related_public_sources(context,"business",[]),[])

    def test_unchanged_observation_binds_sql_null_for_previous_content(self):
        now=datetime.now(timezone.utc)
        url="https://example.com/prestamo-personal"
        conn=Mock()
        conn.execute.return_value.fetchone.return_value={
            "id":uuid4(),"verified_at":now-timedelta(minutes=1),
            "content":{"statements":{"term":["12 meses"]}},
            "previous_content":None,"previous_verified_at":None}
        result={"results":[{"url":url,"observed_at":now.isoformat(),
            "status":"CHANNEL_REVIEW_REQUIRED","navigation":{"page_urls":[url]},
            "public_evidence":[{"source":url,"kind":"term","text":"12 meses"}]}]}
        publish(conn,result,now)
        args=conn.execute.call_args.args[1]
        self.assertIsNone(args[1])
        self.assertIsNone(args[2])


@skipUnless(os.getenv("SARELA_TEST_DSN"),"Requires a dedicated sarela_test PostgreSQL database")
class PostgresQueueTests(TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        from psycopg import sql
        self.dsn=os.environ["SARELA_TEST_DSN"]
        self.schema="queue_"+uuid4().hex
        # No application table is read or modified unless the DB name is an explicit test name.
        with psycopg.connect(self.dsn,row_factory=dict_row) as conn:
            self.assertTrue(conn.execute("SELECT current_database() AS db").fetchone()["db"].startswith("sarela_test"))
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.drop_schema)
        outer=self
        class DB:
            @contextmanager
            def tx(self):
                with psycopg.connect(outer.dsn,row_factory=dict_row) as conn:
                    conn.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(outer.schema)))
                    yield conn
        self.db=DB()
        with self.db.tx() as c:
            c.execute("""CREATE TABLE app_users(id bigint PRIMARY KEY);
              INSERT INTO app_users VALUES (1),(2);
              CREATE TABLE agent_tasks(
                id uuid PRIMARY KEY,user_id bigint REFERENCES app_users(id),agent_type varchar(40),objective jsonb,
                status varchar(20),priority smallint,progress smallint,created_at timestamptz,updated_at timestamptz,
                started_at timestamptz,completed_at timestamptz,parent_task_id uuid,version bigint,
                result jsonb,available_at timestamptz,idempotency_key varchar(128),activity jsonb,memory_excluded boolean);
              CREATE UNIQUE INDEX ON agent_tasks(user_id,agent_type,idempotency_key);
              CREATE TABLE agent_task_runs(id uuid PRIMARY KEY,task_id uuid REFERENCES agent_tasks(id),attempt int,status varchar(20),
                started_at timestamptz,finished_at timestamptz,worker_id uuid,lease_until timestamptz,heartbeat_at timestamptz,
                error_code varchar(40),completion_digest varchar(64),research_state jsonb,research_revision int,
                research_write_id uuid,UNIQUE(task_id,attempt));
              CREATE TABLE agent_task_events(id bigserial PRIMARY KEY,task_id uuid,run_id uuid,event_type varchar(20),
                status varchar(20),progress smallint,created_at timestamptz);
              CREATE TABLE agent_public_knowledge(id uuid PRIMARY KEY,
                source_url varchar(512) NOT NULL CHECK(source_url LIKE 'https://%'),
                kind varchar(24) NOT NULL CHECK(kind IN ('PRODUCT_TERMS','FORM','ROUTE')),
                topic varchar(16) NOT NULL CHECK(topic IN ('general','personal','vehicle','business','debt','housing','card')),
                content jsonb NOT NULL CHECK(jsonb_typeof(content)='object'),
                previous_content jsonb CHECK(previous_content IS NULL OR jsonb_typeof(previous_content)='object'),
                previous_verified_at timestamptz,verified_at timestamptz NOT NULL,
                expires_at timestamptz NOT NULL CHECK(expires_at>verified_at),
                needs_review boolean NOT NULL DEFAULT false,version bigint NOT NULL,UNIQUE(source_url,kind),
                CHECK((previous_content IS NULL)=(previous_verified_at IS NULL)));""")
        self.jobs=CreditJobs(self.db)
        self.queue=CreditQueue(self.db)
        self.queue.global_limit=1
        self.queue.owner_limit=1
        self.queue.retry_seconds=1

    def drop_schema(self):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def create(self):
        return self.jobs.enqueue(1,Objective(amount=1500,term_months=5,research_only=True),"test")

    def test_full_lease_checkpoint_recovery_and_completion(self):
        created=self.create()
        self.assertEqual(self.create()["id"],created["id"])
        worker=uuid4()
        self.assertIsNone(self.queue.claim(worker,["application"]))
        lease=self.queue.claim(worker,["credit"])
        self.assertEqual(lease["taskId"].hex,created["id"])
        self.assertEqual(self.queue.claim(worker,["credit"])["runId"],lease["runId"])
        self.assertIsNone(self.queue.claim(uuid4(),["credit"]))
        task,run=lease["taskId"],lease["runId"]
        self.queue.heartbeat(task,run,worker,{"progress":"working"})
        state={"version":1,"checkpoint":None,"budget":{}}
        write=uuid4()
        self.queue.research(task,run,worker,write,0,state)
        self.queue.research(task,run,worker,write,0,state)
        with self.assertRaises(JobError):
            self.queue.research(task,run,worker,uuid4(),0,state)
        self.assertEqual(self.queue.context(task,run,worker)["publicKnowledge"],[])
        with self.db.tx() as conn:
            conn.execute("UPDATE agent_task_runs SET lease_until=now()-interval '1 second' WHERE id=%s",(run,))
        self.assertIsNone(self.queue.claim(uuid4(),["credit"]))
        with self.assertRaises(JobError):
            self.queue.heartbeat(task,run,worker,None)
        with self.db.tx() as conn:
            conn.execute("UPDATE agent_tasks SET available_at=now()-interval '1 second' WHERE id=%s",(task,))
        second=uuid4()
        next_lease=self.queue.claim(second,["credit"])
        self.assertEqual(next_lease["attempt"],2)
        self.assertEqual(next_lease["researchState"],state)
        self.assertEqual(next_lease["researchRevision"],0)
        completion={"outcome":"SUCCEEDED","result":{"completion":"PARTIAL"},"activity":{}}
        self.queue.complete(task,next_lease["runId"],second,completion)
        self.queue.complete(task,next_lease["runId"],second,completion)
        self.assertEqual(self.jobs.get(1,created["id"])["state"],"COMPLETED")
        with self.assertRaises(JobError):
            self.jobs.get(2,created["id"])

    def test_expired_products_return_only_as_rediscovery_hints(self):
        now=datetime.now(timezone.utc)
        with self.db.tx() as conn:
            for age,domain in ((0,"fresh"),(3,"expired"),(35,"too-old")):
                at=now-timedelta(days=age)
                result=self.public_result(at)
                item=result["results"][0]
                url=f"https://{domain}.example.com/prestamo-personal"
                item.update(url=url,navigation={"page_urls":[url]},observed_products=[url])
                item["public_evidence"][0]["source"]=url
                publish(conn,result,at)
        worker=uuid4()
        self.jobs.enqueue(1,Objective(amount=1500,term_months=5,purpose="personal",research_only=True),"test")
        lease=self.queue.claim(worker,["credit"])
        context=self.queue.context(lease["taskId"],lease["runId"],worker)
        self.assertEqual([f["verification"] for f in context["publicKnowledge"]],
                         ["PUBLICLY_OBSERVED","EXPIRED"])
        from ..core.memory import credit_knowledge
        fresh,reverify=credit_knowledge(context)
        self.assertEqual(len(fresh),1)
        self.assertEqual(reverify,{"https://expired.example.com/prestamo-personal"})

    def test_concurrent_claim_assigns_one_worker(self):
        from concurrent.futures import ThreadPoolExecutor
        self.create()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda w:self.queue.claim(w,["credit"]),[uuid4(),uuid4()]))
        self.assertEqual(sum(r is not None for r in results),1)

    @staticmethod
    def public_result(at, term="De 3 a 60 meses"):
        url="https://example.com/prestamo-personal"
        return {"results":[{"url":url,"observed_at":at.isoformat(),"status":"CHANNEL_REVIEW_REQUIRED",
                            "navigation":{"page_urls":[url]},
                            "public_evidence":[{"source":url,"kind":"term","text":term}]}]}

    def test_public_knowledge_repeated_and_changed_under_production_checks(self):
        now=datetime.now(timezone.utc)
        with self.db.tx() as conn:
            first=now-timedelta(minutes=3)
            publish(conn,self.public_result(first),now)
            publish(conn,self.public_result(first+timedelta(minutes=1)),now)
            row=conn.execute("SELECT * FROM agent_public_knowledge").fetchone()
            self.assertIsNone(row["previous_content"])
            self.assertIsNone(row["previous_verified_at"])
            self.assertEqual(row["version"],1)
            publish(conn,self.public_result(first+timedelta(minutes=2),"De 6 a 48 meses"),now)
            row=conn.execute("SELECT * FROM agent_public_knowledge").fetchone()
            self.assertEqual(row["previous_content"],{"statements":{"term":["De 3 a 60 meses"]}})
            self.assertEqual(row["previous_verified_at"],first+timedelta(minutes=1))
            self.assertTrue(row["needs_review"])
            publish(conn,self.public_result(now,"De 6 a 48 meses"),now)
            row=conn.execute("SELECT * FROM agent_public_knowledge").fetchone()
            self.assertEqual(row["previous_content"],{"statements":{"term":["De 3 a 60 meses"]}})
            self.assertEqual(row["version"],3)

    def test_public_routes_and_forms_share_existing_table_and_expire(self):
        from ..core.memory import navigation_knowledge
        now=datetime.now(timezone.utc)
        url="https://public-provider.example/prestamo-personal"
        blocked=url+"/consulta"
        product={"url":url,"observed_at":(now-timedelta(minutes=2)).isoformat(),
            "status":"CHANNEL_REVIEW_REQUIRED","observed_products":[url],
            "navigation":{"page_urls":[url],"pages_inspected":1,"stop_reason":"FINISHED",
                          "route_outcomes":{blocked:"HTTP_FORBIDDEN"}},
            "public_evidence":[{"source":url,"kind":"term","text":"De 3 a 60 meses"}],
            "observed_forms":[{"source":url,"kind":"CREDIT_EVALUATION","fields":["dni"],"required_fields":["dni"],
                               "verification_status":"PUBLIC_PURPOSE_VERIFIED","requires_intervention":False}]}
        with self.db.tx() as conn:
            publish(conn,{"results":[product]},now)
            rows=conn.execute("SELECT kind,source_url,content,expires_at,verified_at FROM agent_public_knowledge").fetchall()
        self.assertEqual(len(rows),4)
        self.assertEqual({r["kind"] for r in rows},{"PRODUCT_TERMS","FORM","ROUTE"})
        failed=next(r for r in rows if r["source_url"]==blocked)
        self.assertEqual(failed["content"],{"stop_reason":"HTTP_FORBIDDEN","pages":[]})
        self.assertEqual(failed["expires_at"]-failed["verified_at"],timedelta(hours=2))
        worker=uuid4()
        self.jobs.enqueue(1,Objective(amount=1500,term_months=5,purpose="personal",research_only=True),"memory")
        lease=self.queue.claim(worker,["credit"])
        ctx=self.queue.context(lease["taskId"],lease["runId"],worker)
        forms,routes=navigation_knowledge(ctx,"personal")
        self.assertEqual(forms[url]["forms"][0]["required_fields"],["dni"])
        self.assertEqual(routes[blocked]["stop_reason"],"HTTP_FORBIDDEN")
        # A new successful observation without terms/form invalidates stale evidence.
        product.update(observed_at=(now-timedelta(minutes=1)).isoformat(),public_evidence=[],observed_forms=[])
        with self.db.tx() as conn:
            publish(conn,{"results":[product]},now)
            row=conn.execute("SELECT needs_review FROM agent_public_knowledge WHERE source_url=%s AND kind='PRODUCT_TERMS'",(url,)).fetchone()
            self.assertTrue(row["needs_review"])
            row=conn.execute("SELECT content FROM agent_public_knowledge WHERE source_url=%s AND kind='FORM'",(url,)).fetchone()
            self.assertEqual(row["content"],{"forms":[]})

    def test_cache_constraint_violation_does_not_rollback_completed_job(self):
        created=self.create()
        worker=uuid4()
        lease=self.queue.claim(worker,["credit"])
        task,run=lease["taskId"],lease["runId"]
        result=self.public_result(datetime.now(timezone.utc))
        state={"version":1,"checkpoint":{"result":result},"budget":{}}
        self.queue.research(task,run,worker,uuid4(),0,state)
        with self.db.tx() as conn:
            conn.execute("ALTER TABLE agent_public_knowledge ADD CHECK (false) NOT VALID")
        completion={"outcome":"SUCCEEDED","result":result,"activity":{}}
        with self.assertLogs("agent_service.api.queue",level="WARNING") as logs:
            self.queue.complete(task,run,worker,completion)
        self.assertIn("public_knowledge_write_skipped",logs.output[0])
        self.queue.complete(task,run,worker,completion)
        self.assertEqual(self.jobs.get(1,created["id"])["state"],"COMPLETED")
        with self.db.tx() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS total FROM agent_public_knowledge").fetchone()["total"],0)
