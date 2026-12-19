import asyncio
import json
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import select

from ..models import Q01
from ..runs import append
from ..storage.db import one, owned, rows
from ..storage.tables import (
    approvals,
    datasets,
    events,
    memories,
    messages,
    papers,
    projects,
    runs,
    sessions,
    uid,
)
from .auth import Form, User, digest, who

api = APIRouter()


class Ask(Form):
    question: str = Field(min_length=1, max_length=3000)
    paper_ids: list[str] = Field(default_factory=list, max_length=8)
    mode: Literal[
        "auto",
        "autonomous",
        "conversation",
        "single_paper_review",
        "cross_paper_synthesis",
        "experiment_design",
        "coding_handoff",
        "result_analysis",
    ] = "auto"
    remember: str = Field("", max_length=2000)
    allowed_papers: list[str] | None = Field(None, max_length=8)
    include_history: bool = False
    sample: bool = False
    sample_scope: list[Literal["D", "P"]] = Field(default_factory=lambda: ["D", "P"])
    live: bool = False
    dataset_id: str | None = None
    auto_memory: bool = False
    memory_ids: list[str] = Field(default_factory=list, max_length=4)


class Decision(Form):
    decision: Literal["approved", "rejected"]


def receipt(rid):
    return {"run_id": rid, "events_url": f"/api/v1/runs/{rid}/events"}


@api.post("/sessions/{s}/runs", status_code=202)
def submit(
    s: str,
    body: Ask,
    request: Request,
    user=User,
    idempotency_key: str = Header(min_length=1, max_length=120),
):
    db = request.app.state.db
    checksum = digest(body.model_dump_json())
    rid = uid()
    with db.tx() as c:
        c.execute(select(sessions.c.id).filter_by(id=s).with_for_update()).first()
        room = owned(c, sessions, s, user)
        p = room["project"]
        old = rows(c, runs, session=s, request_key=idempotency_key)
        if old:
            if old[0]["digest"] != checksum:
                raise HTTPException(409, "相同请求键对应不同内容")
            return receipt(old[0]["id"])
        if room["archived"]:
            raise HTTPException(409, "会话已归档")
        if body.live and not one(c, projects, id=p)["cloud"]:
            raise HTTPException(403, "该项目未授权云端模型")
        if body.sample and body.question != Q01:
            raise HTTPException(422, "样例仅支持固定问题")
        ids = list(dict.fromkeys(body.paper_ids))
        scope = (
            ids
            if body.allowed_papers is None
            else [k for k in ids if k in body.allowed_papers]
        )
        for k in ids:
            one(c, papers, id=k, project=p, status="published")
        if body.mode == "single_paper_review" and len(scope) > 1:
            raise HTTPException(422, "单篇研读只允许选择一篇")
        from .accounts import reserve

        if body.mode != "autonomous" and (
            body.memory_ids or body.dataset_id or body.auto_memory
        ):
            raise HTTPException(422, "请使用自主研究模式")
        if body.dataset_id:
            if not one(c, datasets, project=p, id=body.dataset_id)["profile"]:
                raise HTTPException(409, "请先完成数据诊断")
        if body.mode == "autonomous" and set(ids) != set(scope):
            raise HTTPException(403, "自主研究仅接受完整授权的选文范围")
        revisions = {
            k: one(c, memories, project=p, owner=user, id=k, state="confirmed")[
                "revision"
            ]
            for k in set(body.memory_ids)
        }
        recall_scope = {}
        if body.auto_memory:
            if revisions:
                raise HTTPException(422, "自动检索与手动选择请二选一")
            recall_scope = dict(
                c.execute(
                    select(memories.c.id, memories.c.revision)
                    .filter_by(project=p, owner=user, state="confirmed")
                    .order_by(memories.c.created.desc())
                    .limit(64)
                ).all()
            )
        reserve(
            c, user, (60000 if body.mode == "autonomous" else 18000) if body.live else 0
        )
        data = {
            **body.model_dump(),
            "memory_revisions": revisions,
            "recall_scope": recall_scope,
            "paper_ids": ids,
            "scope": scope,
        }
        c.execute(
            runs.insert().values(
                id=rid,
                project=p,
                session=s,
                owner=user,
                request_key=idempotency_key,
                digest=checksum,
                input=data,
                status="queued",
                active=True,
            )
        )
        c.execute(
            messages.insert().values(
                session=s, role="user", run=rid, content=body.question
            )
        )
        if not room["manual"] and room["title"] == "新会话":
            c.execute(
                sessions.update().filter_by(id=s).values(title=body.question[:28])
            )
        append(c, rid, "run.queued", {})
    request.app.state.dispatcher.submit(rid)
    return receipt(rid)


@api.get("/runs/{rid}")
def snapshot(rid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        r = owned(c, runs, rid, user)
        return {
            "run_id": rid,
            "last_seq": r["seq"],
            **{
                k: r[k]
                for k in (
                    "status",
                    "session",
                    "answer",
                    "sources",
                    "details",
                    "decision",
                )
            },
            "approval": r["input"]["remember"]
            if r["status"] == "waiting_approval"
            else None,
            "events": [
                {"type": x["kind"], "payload": x["payload"], "seq": x["seq"]}
                for x in rows(c, events, run=rid)
                if x["seq"] <= r["seq"]
                and x["kind"] not in ("model.delta", "answer.final")
            ],
        }


@api.get("/runs/{rid}/sources")
def sources(rid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        return owned(c, runs, rid, user)["sources"]


@api.post("/runs/{rid}/cancel")
def cancel(rid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        c.execute(select(runs.c.id).filter_by(id=rid).with_for_update()).first()
        r = owned(c, runs, rid, user)
        if r["active"]:
            c.execute(
                approvals.update()
                .filter_by(run=rid, state="pending")
                .values(state="cancelled")
            )
            append(c, rid, "run.cancelled", {}, status="cancelled", active=False)
        return receipt(rid)


@api.post("/approvals/{rid}/decision", status_code=202)
def decide(rid: str, body: Decision, request: Request, user=User):
    with request.app.state.db.tx() as c:
        c.execute(select(runs.c.id).filter_by(id=rid).with_for_update()).first()
        r = owned(c, runs, rid, user)
        if r["decision"] == body.decision:
            return receipt(rid)
        if (
            r["status"] != "waiting_approval"
            or not c.execute(
                approvals.update()
                .filter_by(run=rid, state="pending")
                .values(state=body.decision)
            ).rowcount
        ):
            raise HTTPException(409, "审批已结束")
        append(
            c,
            rid,
            "approval.resolved",
            {"decision": body.decision},
            decision=body.decision,
            status="queued",
        )
    request.app.state.dispatcher.submit(rid, True)
    return receipt(rid)


@api.post("/runs/{rid}/recover", status_code=202)
def recover(rid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, runs, rid, user)
        if not c.execute(
            runs.update()
            .filter_by(id=rid, status="interrupted")
            .values(status="queued", active=True)
        ).rowcount:
            raise HTTPException(409, "当前运行不可恢复")
        append(c, rid, "run.queued", {})
    request.app.state.dispatcher.submit(rid, True)
    return receipt(rid)


@api.get("/runs/{rid}/events")
def stream(
    rid: str,
    request: Request,
    after: int = 0,
    last_event_id: int | None = Header(None),
    user=User,
):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, runs, rid, user)

    def batch(cursor):
        who(request)
        with db.tx() as c:
            row = owned(c, runs, rid, user)
            items = (
                c.execute(
                    select(events)
                    .filter_by(run=rid)
                    .where(events.c.seq > cursor)
                    .order_by(events.c.seq)
                    .limit(100)
                )
                .mappings()
                .all()
            )
            return row, items

    async def consume():
        cursor = last_event_id if last_event_id is not None else after
        ticks = 0
        while True:
            try:
                row, items = await asyncio.to_thread(batch, cursor)
            except HTTPException:
                return
            if cursor < 0 or cursor > row["seq"]:
                yield "event: stream.reset\ndata: {}\n\n"
                return
            for e in items:
                cursor = e["seq"]
                payload = {
                    "v": 1,
                    "stream_id": "run:" + rid,
                    "run_id": rid,
                    "seq": cursor,
                    "ts": e["created"],
                    "type": e["kind"],
                    "payload": e["payload"],
                }
                yield f"id: {cursor}\nevent: {e['kind']}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
            if cursor >= row["seq"] and row["status"] not in ("running", "queued"):
                return
            if not items:
                ticks += 1
                if ticks % 40 == 0:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(0.25)

    return StreamingResponse(
        consume(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
