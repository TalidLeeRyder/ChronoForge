import asyncio
import json
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..experiments.durable import transition
from ..storage.db import owned, rows
from ..storage.tables import projects, task_events, tasks
from .auth import User, who

api = APIRouter()


def public(t):
    return {
        k: t[k]
        for k in (
            "id",
            "kind",
            "created",
            "attempt",
            "status",
            "result",
            "error",
            "payload",
        )
    }


@api.get("/projects/{p}/tasks")
def index(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return [
            public(t)
            for t in c.execute(
                select(tasks)
                .filter_by(project=p, owner=user)
                .order_by(tasks.c.created.desc())
                .limit(100)
            ).mappings()
        ]


@api.get("/tasks/{tid}")
def detail(tid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        return {
            **public(owned(c, tasks, tid, user)),
            "events": rows(c, task_events, task=tid),
        }


@api.post("/tasks/{tid}/{action}")
def action(tid: str, action: Literal["cancel", "recover"], request: Request, user=User):
    with request.app.state.db.tx() as c:
        return transition(c, tid, user, action)


@api.get("/tasks/{tid}/events")
def events(tid: str, request: Request, user=User):
    detail(tid, request, user)

    async def consume():
        cursor = int(request.headers.get("last-event-id", "0"))
        while True:
            if await asyncio.to_thread(who, request) != user:
                return
            data = await asyncio.to_thread(detail, tid, request, user)
            for i, e in enumerate(data["events"], 1):
                if i > cursor:
                    yield f"id: {i}\ndata: {json.dumps(e)}\n\n"
                    cursor = i
            if data["status"] not in ("queued", "running"):
                return
            await asyncio.sleep(1)

    return StreamingResponse(
        consume(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )
