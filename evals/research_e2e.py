"""Run with python -m evals.research_e2e. No cloud, real PDFs, fresh local database."""

import json
import os
import tempfile
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from chronoforge.api.app import create_app
from chronoforge.models import Q01
from chronoforge.storage.db import Store
from chronoforge.storage.tables import metadata


def main():
    os.environ.update(
        CF_REDIS_URL="",
        CF_EMBED_DIR="",
        CF_RERANK_DIR="/empty",
        CF_INVITE=uuid.uuid4().hex,
        CF_SECURE_COOKIE="0",
    )
    report = []
    with tempfile.TemporaryDirectory() as d:
        db = Store("sqlite:///" + d + "/test", d)
        metadata.create_all(db.engine)
        with TestClient(
            create_app(db),
            headers={"X-Forge": "1"},
            base_url="https://testserver/api/v1/",
        ) as c:

            def post(path, body=None, **kw):
                r = c.post(
                    path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex}, **kw
                )
                r.raise_for_status()
                return r.json()

            post(
                "auth/register",
                dict(
                    name="study",
                    password=uuid.uuid4().hex,
                    invite=os.environ["CF_INVITE"],
                ),
            )
            p = post("projects", {"title": "evaluation"})["id"]
            ids = []
            for label in ("D", "P"):
                path = Path("artifacts/lab") / (label + ".pdf")
                pid = post(
                    f"projects/{p}/papers/stage",
                    files={"file": (path.name, path.read_bytes())},
                )["id"]
                post(f"papers/{pid}/publish", {})
                ids.append(pid)

            def run(question, papers):
                s = post(f"projects/{p}/sessions", dict(title="eval"))["id"]
                rid = post(
                    f"sessions/{s}/runs",
                    dict(question=question, paper_ids=papers, mode="autonomous"),
                )["run_id"]
                start = time.monotonic()
                while time.monotonic() - start < 60:
                    result = c.get("runs/" + rid).json()
                    if result["status"] not in ("queued", "running"):
                        break
                    time.sleep(0.1)
                sources = result["sources"]
                trace = [
                    e["payload"] for e in result["events"] if e["type"] == "mcp.read"
                ]
                row = dict(
                    question=question,
                    pages=[(ids.index(b["paper"]), b["page"]) for b in sources],
                    status=result["status"],
                    coverage=result["details"].get("answer_status"),
                    mcp=len(trace),
                    seconds=round(time.monotonic() - start, 3),
                )
                report.append(row)
                return row, sources

            row, sources = run(Q01, ids[:1])
            row["pass"] = (
                row["status"] == "succeeded"
                and row["mcp"] == 1
                and any(b["page"] == 5 and "0.375" in b["text"] for b in sources)
            )
            row, sources = run(
                "分别报告 D 表 2 和 P 表 3 中 DLinear 在 ETTh1 多变量预测 96 步的 MSE，每篇各保留一条来源。",
                ids,
            )
            row["pass"] = (
                row["status"] == "succeeded"
                and row["coverage"] == "complete"
                and row["mcp"] == 2
                and all(
                    any(
                        b["paper"] == pid and b["page"] == page and "0.375" in b["text"]
                        for b in sources
                    )
                    for pid, page in zip(ids, [5, 7])
                )
            )
            row, sources = run(
                "仅依据 D 表 2，给出 DLinear 在 ETTh1 多变量预测 48 步的 MSE。", ids[:1]
            )
            row["pass"] = (
                row["status"] == "succeeded"
                and row["coverage"] == "partial"
                and not sources
            )
            row, sources = run("概述这两篇论文的研究目标和主要方法", ids)
            row["pass"] = (
                row["status"] == "succeeded"
                and row["mcp"] == 2
                and set(ids) == {b["paper"] for b in sources}
                and all(
                    any(b["paper"] == pid and b["page"] == 1 for b in sources)
                    for pid in ids
                )
            )
    path = Path("artifacts/checks/research-e2e.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(report)
    assert all(row["pass"] for row in report)


if __name__ == "__main__":
    main()
