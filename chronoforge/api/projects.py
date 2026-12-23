import secrets
import time
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import Field
from sqlalchemy import and_, or_, select

from ..literature.ingest import MAX_BYTES, context_text
from ..literature.retrieve import bm25
from ..storage.db import one, owned, rows
from ..storage.tables import (
    documents,
    memories,
    messages,
    projects,
    runs,
    sessions,
    uid,
    versions,
)
from .auth import Form, User, digest

api = APIRouter()


class Title(Form):
    title: str = Field(min_length=1, max_length=120)


class Project(Title):
    cloud: bool = False


class Change(Form):
    title: str | None = Field(None, min_length=1, max_length=120)
    archived: bool | None = None


@api.get("/projects")
def list_projects(request: Request, user=User):
    with request.app.state.db.tx() as c:
        return rows(c, projects, owner=user)


@api.post("/projects")
def create(body: Project, request: Request, user=User):
    project = uid()
    with request.app.state.db.tx() as c:
        c.execute(projects.insert().values(id=project, owner=user, **body.model_dump()))
        return one(c, projects, id=project)


@api.get("/projects/{p}")
def project(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        return owned(c, projects, p, user)


@api.get("/projects/{p}/sessions")
def history(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return [
            {k: v for k, v in s.items() if k != "deletion"}
            for s in rows(c, sessions, project=p, deleted=False)
        ][::-1]


@api.post("/projects/{p}/sessions")
def start(p: str, body: Title, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        sid = uid()
        c.execute(sessions.insert().values(id=sid, project=p, title=body.title))
        return one(c, sessions, id=sid)


@api.get("/sessions/{s}")
def session(s: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        info = owned(c, sessions, s, user)
        info.pop("deletion")
        last = (
            c.execute(
                select(runs.c.id, runs.c.status)
                .filter_by(session=s)
                .order_by(runs.c.created.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        # Branch messages retain their original run. Return just the permitted
        # paper IDs for each question, never the rest of the run input.
        turns = c.execute(
            select(messages, runs.c.input["scope"].label("paper_ids"))
            .outerjoin(
                runs,
                and_(
                    messages.c.run == runs.c.id,
                    messages.c.role == "user",
                    runs.c.owner == user,
                    runs.c.project == info["project"],
                ),
            )
            .where(messages.c.session == s)
            .order_by(messages.c.created)
        ).mappings()
        return {
            **info,
            "messages": [dict(m) for m in turns],
            "last_run": dict(last) if last else None,
        }


@api.patch("/sessions/{s}")
def change(s: str, body: Change, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, sessions, s, user)
        values = body.model_dump(exclude_none=True)
        if body.title:
            values["manual"] = True
        if values:
            c.execute(sessions.update().filter_by(id=s).values(**values))
        return values


@api.post("/sessions/{s}/branch")
def branch(s: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        src = owned(c, sessions, s, user)
        if rows(c, runs, session=s, active=True):
            raise HTTPException(409, "运行中暂不可分支")
        sid = uid()
        c.execute(
            sessions.insert().values(
                id=sid,
                project=src["project"],
                title=src["title"][:110] + " · 分支",
                parent=s,
            )
        )
        for m in rows(c, messages, session=s):
            c.execute(messages.insert().values(**{**m, "id": uid(), "session": sid}))
        return {"id": sid}


@api.post("/sessions/{s}/suggest-title")
async def suggest(s: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        row = owned(c, sessions, s, user)
        if row["manual"]:
            return {"title": row["title"]}
        first = rows(c, messages, session=s, role="user")
        title = first[0]["content"][:36] if first else row["title"]
        originals = rows(c, runs, session=s)
        live = (
            originals
            and first
            and first[0]["run"] == originals[0]["id"]
            and originals[0]["input"]["live"]
            and one(c, projects, id=row["project"])["cloud"]
        )
        if live:
            from .accounts import reserve

            reserve(c, user, 1000)
    if live:
        from ..models_stream import ModelAdapter

        parts = [
            v
            async for k, v in ModelAdapter().astream(
                [
                    {"role": "system", "content": "只输出简短的会话标题"},
                    {"role": "user", "content": title},
                ],
                max_tokens=50,
                read_timeout=45,
            )
            if k == "text"
        ]
        title = "".join(parts).strip()[:60] or title
    with request.app.state.db.tx() as c:
        c.execute(sessions.update().filter_by(id=s, manual=False).values(title=title))
        return {"title": one(c, sessions, id=s)["title"]}


@api.post("/sessions/{s}/prepare-delete")
def prepare(s: str, request: Request, user=User):
    token = secrets.token_urlsafe()
    with request.app.state.db.tx() as c:
        owned(c, sessions, s, user)
        c.execute(
            sessions.update()
            .filter_by(id=s)
            .values(deletion=digest(token), expiry=time.time() + 120)
        )
    return {"confirmation_token": token}


class Removal(Form):
    confirmation_token: str


@api.delete("/sessions/{s}")
def delete(s: str, body: Removal, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, sessions, s, user)
        if rows(c, runs, session=s, active=True):
            raise HTTPException(409, "请先结束运行")
        changed = c.execute(
            sessions.update()
            .filter_by(id=s, deletion=digest(body.confirmation_token))
            .where(sessions.c.expiry > time.time())
            .values(deletion=None, deleted=True)
        )
        if not changed.rowcount:
            raise HTTPException(409, "确认已失效")
        c.execute(messages.delete().filter_by(session=s))
        return {"deleted": True}


Kind = Literal[
    "goal",
    "hypothesis",
    "conclusion",
    "decision",
    "feedback",
    "experiment",
    "open",
    "preference",
    "procedure",
    "episode",
]


class Proposal(Form):
    kind: Kind
    content: str = Field(min_length=1, max_length=4000)
    source_id: str | None = None


class Revision(Form):
    expected_revision: int
    state: Literal["confirmed", "revoked", "proposed"]
    content: str | None = Field(None, min_length=1, max_length=4000)


def save_memory(c, p, user, kind, content, source, state="proposed", identity=None):
    mid = identity or uid()
    old = c.execute(select(memories).filter_by(id=mid, project=p, owner=user)).first()
    if old:
        return mid
    c.execute(
        memories.insert().values(
            id=mid,
            project=p,
            owner=user,
            kind=kind,
            state=state,
            content=content,
            revision=1,
            source=source,
        )
    )
    snapshot = one(c, memories, id=mid)
    c.execute(versions.insert().values(memory=mid, revision=1, snapshot=snapshot))
    return mid


def recalled(c, p, user):
    return [
        dict(r)
        for r in c.execute(
            select(memories)
            .where(
                memories.c.owner == user,
                memories.c.state == "confirmed",
                or_(memories.c.project == p, memories.c.kind == "preference"),
            )
            .order_by(memories.c.created.desc())
        ).mappings()
    ]


@api.get("/projects/{p}/memories")
def memory_list(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return rows(c, memories, project=p)[::-1]


@api.post("/projects/{p}/memories")
def propose(p: str, body: Proposal, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        if body.source_id:
            one(c, runs, id=body.source_id, project=p)
        return {
            "id": save_memory(
                c, p, user, body.kind, body.content, {"run": body.source_id}
            )
        }


@api.patch("/memories/{m}")
def revise(m: str, body: Revision, request: Request, user=User):
    with request.app.state.db.tx() as c:
        prior = owned(c, memories, m, user)
        if prior["state"] == "revoked":
            raise HTTPException(409, "已撤销")
        rev = body.expected_revision + 1
        update = c.execute(
            memories.update()
            .filter_by(id=m, revision=body.expected_revision)
            .values(
                revision=rev, state=body.state, content=body.content or prior["content"]
            )
        )
        if not update.rowcount:
            raise HTTPException(409, "版本已更新，请刷新")
        current = one(c, memories, id=m)
        c.execute(versions.insert().values(memory=m, revision=rev, snapshot=current))
        return current


@api.get("/memories/{m}/versions")
def revisions(m: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, memories, m, user)
        history = rows(c, versions, memory=m)
        for item in history[:-1]:
            item["snapshot"]["state"] = "superseded"
        return history


def upload_bytes(file):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "最大 20 MiB")
    return data


@api.post("/projects/{p}/context-docs")
def upload(p: str, request: Request, file: UploadFile, user=User):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, projects, p, user)
        from .accounts import reserve

        reserve(c, user)
    data = upload_bytes(file)
    pieces = context_text(data, file.filename or "")
    checksum = sha256(data).hexdigest()
    with db.tx() as c:
        old = rows(c, documents, project=p, digest=checksum)
        if old:
            return {"id": old[0]["id"], "duplicate": True}
        doc = uid()
        c.execute(
            documents.insert().values(
                id=doc, project=p, digest=checksum, title=file.filename, pieces=pieces
            )
        )
        return {"id": doc, "count": len(pieces)}


def private_search(c, p, q):
    items = [
        {
            "id": d["id"],
            "title": d["title"],
            "ordinal": i,
            "text": t,
            "paper_evidence": False,
        }
        for d in rows(c, documents, project=p)
        for i, t in enumerate(d["pieces"])
    ]
    return bm25(q, items)[:5]


@api.get("/projects/{p}/context-docs")
def context_docs(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return [
            {"id": d["id"], "title": d["title"], "count": len(d["pieces"])}
            for d in rows(c, documents, project=p)
        ]


@api.get("/projects/{p}/context-docs/search")
def docs_search(p: str, q: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return private_search(c, p, q)
