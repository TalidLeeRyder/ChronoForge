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
                stream.client.delete(name)
    finally:
        conn.execute("DROP DATABASE " + name)
