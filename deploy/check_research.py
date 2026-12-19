"""Explicit live test with one synthetic PDF and isolated temporary storage."""

import os
import tempfile
import time
import uuid

import pymupdf
from fastapi.testclient import TestClient

from chronoforge.api.app import create_app
from chronoforge.storage.db import Store
from chronoforge.storage.tables import metadata

os.environ["CF_REDIS_URL"] = ""
os.environ["CF_EMBED_DIR"] = ""
os.environ["CF_RERANK_DIR"] = "/empty"
os.environ["CF_INVITE"] = uuid.uuid4().hex
with tempfile.TemporaryDirectory() as d:
    db = Store("sqlite:///" + d + "/db", d)
    metadata.create_all(db.engine)
    with TestClient(
        create_app(db), headers={"X-Forge": "1"}, base_url="https://testserver/api/v1/"
    ) as c:

        def post(path, body):
            r = c.post(path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex})
            r.raise_for_status()
            return r.json()

        post(
            "auth/register",
            dict(
                name="demo", password=uuid.uuid4().hex, invite=os.environ["CF_INVITE"]
            ),
        )
        p = post("projects", dict(title="Synthetic research", cloud=True))["id"]
        s = post(f"projects/{p}/sessions", dict(title="test"))["id"]
        with pymupdf.open() as doc:
            doc.new_page().insert_text(
                (55, 80),
                "Our pilot study uses a Hampel filter to detect isolated spikes in sensor data.",
            )
            pid = c.post(
                f"projects/{p}/papers/stage",
                files={"file": ("sample.pdf", doc.tobytes())},
            ).json()["id"]
        post(f"papers/{pid}/publish", {})
        rid = post(
            f"sessions/{s}/runs",
            dict(
                question="概述这篇论文使用的检测方法。仅一条陈述和一句分析。",
                mode="autonomous",
                live=True,
                paper_ids=[pid],
            ),
        )["run_id"]
        cursor = 0
        for _ in range(330):
            run = c.get("runs/" + rid).json()
            for e in run["events"][cursor:]:
                if e["type"].startswith("agent.") or e["type"] == "run.failed":
                    print(e["type"], e["payload"], flush=True)
            cursor = len(run["events"])
            if run["status"] not in ("queued", "running"):
                break
            time.sleep(1)
        print(
            run["status"],
            run["details"].get("answer_status"),
            "verified",
            run["details"].get("verified"),
            "sources",
            len(run["sources"]),
        )
        assert (
            run["status"] == "succeeded"
            and run["details"]["verified"]
            and any(
                x["type"] == "mcp.read" and x["payload"]["tool"] == "get_paper_chunks"
                for x in run["events"]
            )
            and "hampel" in run["answer"].lower()
        )
