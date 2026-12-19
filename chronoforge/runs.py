"""单进程调度，事件和视图同事务更新。仅审批等待点允许无损恢复。"""

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from langgraph.types import Command
from sqlalchemy import select

from .api.projects import save_memory
from .graph.research import build_research
from .models_stream import ModelRequestError
from .storage.db import one
from .storage.tables import approvals, events, memories, messages, projects, runs


@contextmanager
def checkpoint(db):
    if db.url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver

        with SqliteSaver.from_conn_string(str(db.root / "checkpoint.sqlite")) as saver:
            saver.setup()
            yield saver
    else:
        from langgraph.checkpoint.postgres import PostgresSaver

        with PostgresSaver.from_conn_string(db.url.replace("+psycopg", "")) as saver:
            yield saver


def append(c, rid, kind, payload, **values):
    seq = c.execute(
        runs.update()
        .filter_by(id=rid)
        .values(seq=runs.c.seq + 1, **values)
        .returning(runs.c.seq)
    ).scalar_one()
    c.execute(events.insert().values(run=rid, kind=kind, payload=payload, seq=seq))


class Stopped(Exception):
    pass


class TaskDispatcher:
    def __init__(self, db):
        self.db = db
        stream = os.getenv("CF_RESEARCH_STREAM") if os.getenv("CF_REDIS_URL") else None
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="research")
        with checkpoint(db) as saver:
            saver.setup()
        with db.tx() as c:
            for rid in (
                c.execute(
                    select(runs.c.id).where(
                        (runs.c.status == "running")
                        | (
                            (runs.c.status == "queued")
                            & (
                                (runs.c.input["mode"].as_string() != "autonomous")
                                if stream
                                else True
                            )
                        )
                    )
                )
                .scalars()
                .all()
            ):
                append(
                    c, rid, "run.interrupted", {}, status="interrupted", active=False
                )

        from .runtime.queue import ResearchQueue

        self.queue = ResearchQueue(db, self.work, stream) if stream else None

    def close(self):
        if self.queue:
            self.queue.close()
        self.pool.shutdown()

    def submit(self, rid, resume=False):
        if self.queue:
            with self.db.tx() as c:
                mode = one(c, runs, id=rid)["input"]["mode"]
            if mode == "autonomous":
                return self.queue.submit(rid)
        self.pool.submit(self.work, rid, resume)

    def work(self, rid, resume):
        db = self.db

        def lock(c):
            row = (
                c.execute(select(runs).filter_by(id=rid).with_for_update())
                .mappings()
                .one()
            )
            if not row["active"] or row["status"] not in ("queued", "running"):
                raise Stopped()
            return dict(row)

        def emit(kind, payload):
            with db.tx() as c:
                row = lock(c)
                values = {}
                if kind == "model.delta":
                    payload["offset"] = len(row["answer"])
                    payload["message_id"] = rid
                    values["answer"] = row["answer"] + payload["text"]
                elif kind == "answer.final":
                    values = {
                        "answer": payload["text"],
                        "sources": payload["sources"],
                        "details": payload["details"],
                    }
                append(c, rid, kind, payload, **values)

        try:
            with db.tx() as c:
                run = lock(c)
                if run["status"] != "queued":
                    return
                append(c, rid, "run.running", {}, status="running")
            config = {
                "configurable": {"thread_id": rid},
                "max_concurrency": 2,
                "recursion_limit": 24,
            }
            with checkpoint(db) as saver:
                graph = build_research(db, run, saver, emit)
                start = {"question": run["input"]["question"]}
                if resume:
                    last = graph.get_state(config)
                    if (
                        not last.values
                        and not last.next
                        and not run["answer"]
                        and not run["decision"]
                    ):
                        # 服务在首次调度前退出，尚未写入任何图检查点。
                        output = graph.invoke(start, config)
                    elif not last.next:
                        if not last.values.get("answer"):
                            raise ValueError("检查点缺失")
                        output = last.values
                    elif last.interrupts:
                        if run["decision"]:
                            output = graph.invoke(
                                Command(resume=run["decision"]), config
                            )
                        else:
                            output = {"__interrupt__": last.interrupts}
                    else:
                        output = graph.invoke(None, config)
                else:
                    output = graph.invoke(start, config)
            with db.tx() as c:
                current = lock(c)
                if output.get("__interrupt__"):
                    proposal = output["__interrupt__"][0].value
                    c.execute(
                        approvals.insert().values(
                            id=rid,
                            project=run["project"],
                            run=rid,
                            state="pending",
                            proposal=proposal,
                        )
                    )
                    append(
                        c,
                        rid,
                        "approval.requested",
                        proposal,
                        status="waiting_approval",
                    )
                    return
                suggestion = output.get("suggestion")
                if (
                    suggestion
                    and run["input"].get("auto_memory")
                    and suggestion["quote"] in run["input"]["question"]
                ):
                    c.execute(
                        select(projects.c.id)
                        .filter_by(id=run["project"])
                        .with_for_update()
                    )
                    existing = c.execute(
                        select(memories.c.id).filter_by(
                            project=run["project"],
                            owner=run["owner"],
                            content=suggestion["quote"],
                        )
                    ).first()
                    if not existing:
                        mid = save_memory(
                            c,
                            run["project"],
                            run["owner"],
                            suggestion["kind"],
                            suggestion["quote"],
                            {"run": rid, "origin": "agent"},
                        )
                        append(c, rid, "memory.proposed", {"id": mid})
                if output.get("accepted"):
                    save_memory(
                        c,
                        run["project"],
                        run["owner"],
                        "decision",
                        run["input"]["remember"],
                        {"run": rid},
                        "confirmed",
                        identity=rid,
                    )
                c.execute(
                    messages.insert().values(
                        session=run["session"],
                        role="assistant",
                        run=rid,
                        content=current["answer"],
                        sources=current["sources"],
                    )
                )
                append(c, rid, "run.succeeded", {}, status="succeeded", active=False)
        except Stopped:
            return
        except Exception as e:  # noqa: BLE001 — 在线程池边界将异常转换为终态
            logging.getLogger(__name__).warning("run %s: %s", rid, type(e).__name__)
            error = {"error": type(e).__name__}
            if isinstance(e, ModelRequestError):
                error.update(status=e.status, hint=e.hint)
            with db.tx() as c:
                if one(c, runs, id=rid)["active"]:
                    append(
                        c,
                        rid,
                        "run.failed",
                        error,
                        status="failed",
                        active=False,
                    )
