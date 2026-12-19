"""Run with docker compose exec -T app python - < check_lab.py. Synthetic data only."""

import os
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
from fastapi.testclient import TestClient

from chronoforge.api.app import create_app
from chronoforge.experiments.durable import repair
from chronoforge.experiments.worker import deliver
from chronoforge.storage.db import Store
from chronoforge.storage.redis_streams import Stream
from chronoforge.storage.tables import metadata

url = os.environ["CF_DATABASE_URL"]
name = "cf_lab_" + uuid.uuid4().hex[:12]
stream = Stream(name=name)
os.environ["CF_RESEARCH_STREAM"] = name + "_research"


def test(db):
    stream.ensure()
    with TestClient(
        create_app(db), headers={"X-Forge": "1"}, base_url="https://testserver/api/v1/"
    ) as c:

        def post(path, data):
            r = c.post(path, json=data)
            r.raise_for_status()
            return r.json()

        def process():
            repair(db, stream)
            for _ in range(4):
                msg = stream.receive()
                assert msg
                deliver(db, stream, msg)
                deliver(db, stream, msg)
            assert stream.client.xpending(name, stream.group)["pending"] == 0

        cookies = []
        for _ in range(4):
            post(
                "auth/register",
                {
                    "name": uuid.uuid4().hex,
                    "password": uuid.uuid4().hex,
                    "invite": os.environ["CF_INVITE"],
                },
            )
            cookies.append(
                (c.cookies["forge"], post("projects", {"title": "sample"})["id"])
            )

        def upload(pair):
            cookie, p = pair
            data = "time,value\n" + "".join(f"{i},{i}\n" for i in range(200))
            headers = {"cookie": "forge=" + cookie}
            for _, project in cookies:
                assert c.get(
                    f"projects/{project}/tasks", headers=headers
                ).status_code == (200 if project == p else 404)
            r = c.post(
                f"projects/{p}/datasets",
                headers=headers,
                files={"file": ("x.csv", data)},
            )
            r.raise_for_status()
            return r.json()["id"]

        start = time.monotonic()
        with ThreadPoolExecutor(4) as pool:
            ids = list(pool.map(upload, cookies))
        process()

        def login(cookie):
            c.cookies.clear()
            c.cookies.set("forge", cookie)

        for did, (cookie, p) in zip(ids, cookies, strict=True):
            login(cookie)
            plan = post(f"datasets/{did}/plans", {})["id"]
            post(f"plans/{plan}/decision?decision=approve", {})
        process()
        for cookie, p in cookies:
            login(cookie)
            state = c.get(f"projects/{p}/lab").json()
            assert len(state["experiments"]) == 1
            e = state["experiments"][0]
            assert e["report"]["status"] == "refuted"
            assert e["records"]["repeat"]["metrics"]["all"]["mae"] == 1.5
            assert all(
                r["status"] == "succeeded" for r in c.get(f"projects/{p}/tasks").json()
            )
            for r in e["report"]["references"]:
                assert r["exp_id"] == e["id"]
                assert any(
                    r["metric_id"] == rec["metric_id"]
                    and r["mae"] == rec["metrics"]["all"]["mae"]
                    for rec in e["records"].values()
                )
        # Queue real research requests together, including duplicate submissions.
        jobs = []
        for did, (cookie, project) in zip(ids, cookies, strict=True):
            login(cookie)
            exp = c.get(f"projects/{project}/lab").json()["experiments"][0]["id"]
            memory = post(
                f"projects/{project}/memories",
                {"kind": "goal", "content": "清洗约束编号 " + project},
            )
            c.patch(
                "memories/" + memory["id"],
                json={"expected_revision": 1, "state": "confirmed"},
            ).raise_for_status()
            for _ in range(2):
                sid = post(f"projects/{project}/sessions", {"title": "test"})["id"]
                jobs.append((cookie, sid, did, project, exp))
        c.cookies.clear()

        def study(job):
            cookie, sid, did, project, exp = job
            headers = {"Cookie": "forge=" + cookie, "Idempotency-Key": uuid.uuid4().hex}
            body = dict(
                question="设计清洗计划，检查周期 7 的约束并核对已有结果",
                mode="autonomous",
                dataset_id=did,
                auto_memory=True,
            )

            def submit():
                response = c.post(f"sessions/{sid}/runs", headers=headers, json=body)
                response.raise_for_status()
                return response.json()["run_id"]

            rid = submit()
            assert rid == submit()
            until = time.monotonic() + 90
            while time.monotonic() < until:
                run = c.get(f"runs/{rid}", headers=headers).json()
                if run["status"] not in ("queued", "running"):
                    break
                time.sleep(0.25)
            assert (
                run["status"] == "succeeded"
                and run["details"]["answer_status"] == "complete"
            ), run.get("status")
            assert run["details"]["draft"]["method"] == "hampel"
            assert project in run["answer"] and exp in run["answer"]
            assert not any(
                other in run["answer"] for _, other in cookies if other != project
            )
            assert (
                sum(
                    x["type"] == "mcp.read"
                    and x["payload"]["tool"] == "get_experiment_results"
                    for x in run["events"]
                )
                == 1
            )
            assert sum(x["type"] == "run.succeeded" for x in run["events"]) == 1
            return rid

        with ThreadPoolExecutor(4) as pool:
            assert len(set(pool.map(study, jobs))) == len(jobs)
        print(
            "PASS 8 queued studies, 8 duplicate requests, scoped memory, MCP and metric references"
        )
        print(
            "PASS 4 accounts, 12 denials, 8 tasks, 8 duplicate deliveries, 4 experiments, 8 metric references",
            round(time.monotonic() - start, 2),
            "s",
        )


with psycopg.connect(url.replace("+psycopg", ""), autocommit=True) as conn:
    conn.execute("CREATE DATABASE " + name)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            db = Store(url.rsplit("/", 1)[0] + "/" + name, tmp)
            try:
                metadata.create_all(db.engine)
                test(db)
            finally:
                db.engine.dispose()
                stream.client.delete(name, name + "_research")
    finally:
        conn.execute("DROP DATABASE " + name)
