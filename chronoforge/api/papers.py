import os
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import select

from ..literature.ingest import MAX_BYTES, parse
from ..literature.retrieve import index, retrieve, vector_key
from ..literature.sources import search_many
from ..storage.db import one, owned, rows
from ..storage.tables import assets, chunks, papers, projects, uid
from .auth import Form, User
from .projects import upload_bytes

api = APIRouter()


class External(Form):
    question: str = Field(min_length=1, max_length=512)
    sources: list[
        Literal["arxiv", "semantic", "crossref", "dblp", "openalex", "openreview"]
    ] = Field(default_factory=lambda: ["arxiv", "crossref"])


class Download(Form):
    arxiv_id: str = Field(pattern=r"^\d{4}\.\d{4,5}(v\d+)?$")


class Query(Form):
    question: str = Field(min_length=1, max_length=2048)
    paper_ids: list[str] = Field(min_length=1, max_length=12)
    strategy: Literal["balanced", "bm25", "rrf", "dense"] = "balanced"


@api.post("/projects/{p}/papers/search-external")
async def external(p: str, body: External, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
    return await search_many(body.question, body.sources)


def stage(db, p, title, data, source, family):
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "请选择 PDF 文件")
    checksum = db.put(data)
    with db.tx() as c:
        if family:
            family = one(c, papers, id=family, project=p)["family"]
        prior = rows(c, papers, project=p, digest=checksum)
        if prior:
            return {**prior[0], "duplicate": True}
        identity = uid()
        c.execute(
            papers.insert().values(
                id=identity,
                project=p,
                digest=checksum,
                title=title[:240],
                status="staged",
                source=source,
                family=family or identity,
            )
        )
        return one(c, papers, id=identity)


@api.post("/projects/{p}/papers/stage")
def upload(
    p: str,
    request: Request,
    file: UploadFile,
    family: str | None = None,
    user=User,
):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, projects, p, user)
        from .accounts import reserve

        reserve(c, user)
    return stage(
        db, p, file.filename or "paper.pdf", upload_bytes(file), "upload", family
    )


@api.post("/projects/{p}/papers/download")
def download(p: str, body: Download, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, projects, p, user)
        from .accounts import reserve

        reserve(c, user)
    url = "https://arxiv.org/pdf/" + body.arxiv_id
    data = bytearray()
    try:
        with httpx.stream("GET", url, timeout=30) as resp:
            resp.raise_for_status()
            for part in resp.iter_bytes(65536):
                data.extend(part)
                if len(data) > MAX_BYTES:
                    raise HTTPException(413, "文件超过 20 MiB")
    except httpx.HTTPError as e:
        raise HTTPException(502, "下载失败，请手动上传") from e
    return stage(db, p, body.arxiv_id + ".pdf", bytes(data), url, None)


@api.get("/projects/{p}/papers")
def listing(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        return rows(c, papers, project=p)[::-1]


@api.post("/papers/{paper}/publish")
def publish(paper: str, request: Request, user=User):
    db = request.app.state.db
    if os.getenv("CF_REDIS_URL"):
        from ..experiments.durable import enqueue

        with db.tx() as c:
            row = owned(c, papers, paper, user)
            if row["status"] == "published" and row["index_key"] == vector_key(False):
                return {"id": paper, "status": "published"}
            kind = "reindex" if row["status"] == "published" else "publish"
            tid = enqueue(c, row["project"], user, kind, paper, {"paper": paper})
            return JSONResponse({"task_id": tid}, 202)
    commit = prepare_publication(db, paper, user)
    with db.tx() as c:
        return commit(c)


def prepare_publication(db, paper, user, background=False):
    with db.tx() as c:
        row = owned(c, papers, paper, user)
        p = row["project"]
        project = one(c, projects, id=p)
        existing = rows(c, chunks, paper=paper)
    if existing:
        pages, blocks = row["pages"], existing
    else:
        pages, blocks = parse(db.read(row["digest"]))
        for b in blocks:
            b.update(id=uid(), paper=paper, project=p)
    key = vector_key(project["cloud"] and not background)
    warning = None
    if key:
        try:
            index([b for b in blocks if b["kind"] != "bibliography"], key)
        except Exception:  # noqa: BLE001 — 向量索引失败时允许仅发布全文索引
            key = None
            warning = "向量索引暂不可用，已保留 BM25"

    def commit(c):
        c.execute(select(projects).filter_by(id=p).with_for_update()).first()
        if background and row["status"] == "published":
            if not key:
                raise RuntimeError("index unavailable")
            c.execute(
                papers.update()
                .filter_by(id=paper, status="published")
                .values(index_key=key)
            )
            return {"id": paper, "count": len(blocks)}
        if (
            not existing
            and not c.execute(select(chunks.c.id).filter_by(paper=paper)).first()
        ):
            c.execute(chunks.insert(), blocks)
        from ..storage.tables import tasks

        for prev in rows(
            c, papers, project=p, family=row["family"], status="published"
        ):
            if prev["id"] != paper:
                c.execute(
                    tasks.update()
                    .filter_by(business=prev["id"], kind="publish", status="succeeded")
                    .values(business=uid())
                )
        c.execute(
            papers.update()
            .filter_by(project=p, family=row["family"], status="published")
            .values(status="rolled_back")
        )
        c.execute(
            papers.update()
            .filter_by(id=paper)
            .values(status="published", pages=pages, index_key=key)
        )
        return {"id": paper, "count": len(blocks), "warning": warning}

    return commit


@api.post("/papers/{paper}/rollback")
def rollback(paper: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, papers, paper, user)
        from ..experiments.durable import locked
        from ..storage.tables import tasks

        for t in rows(c, tasks, kind="publish", business=paper):
            if locked(c, t["id"])["status"] in ("queued", "running"):
                raise HTTPException(409, "请先取消发布任务")
            c.execute(tasks.update().filter_by(id=t["id"]).values(business=t["id"]))
        c.execute(
            papers.update()
            .filter_by(id=paper, status="published")
            .values(status="rolled_back")
        )
        return {"ok": True}


@api.get("/papers/{paper}/versions")
def versions(paper: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        row = owned(c, papers, paper, user)
        return rows(c, papers, project=row["project"], family=row["family"])


@api.get("/papers/{paper}/references")
def references(paper: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, papers, paper, user)
        return [
            {
                "id": "bib_" + b["id"],
                "text": b["text"],
                "page": b["page"],
                "paper_evidence": False,
            }
            for b in rows(c, chunks, paper=paper, kind="bibliography")
        ]


@api.get("/papers/{paper}/file")
def file(paper: str, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        row = owned(c, papers, paper, user)
    return Response(
        db.read(row["digest"]),
        media_type="application/pdf",
        headers={"Cache-Control": "private, no-store"},
    )


@api.get("/chunks/{identity}")
def chunk(identity: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        return owned(c, chunks, identity, user)


@api.get("/artifacts/{identity}")
def asset(identity: str, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        row = owned(c, assets, identity, user)
        from ..storage.tables import runs

        owned(c, runs, row["run"], user)
    return Response(db.read(row["digest"]), media_type="application/json")


def corpus(db, p, ids):
    with db.tx() as c:
        project = one(c, projects, id=p)
        papers_in_scope = [
            one(c, papers, id=k, project=p, status="published") for k in ids
        ]
        blocks = [
            dict(b)
            for b in c.execute(
                select(chunks)
                .where(chunks.c.project == p, chunks.c.paper.in_(ids))
                .order_by(chunks.c.page, chunks.c.created)
            ).mappings()
        ]
    key = vector_key(project["cloud"])
    if any(x["index_key"] != key for x in papers_in_scope):
        key = None
    return blocks, key


@api.post("/projects/{p}/search")
def search(p: str, body: Query, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, projects, p, user)
    blocks, key = corpus(db, p, body.paper_ids)
    hits, warnings = retrieve(body.question, blocks, key, body.strategy)
    return {"items": hits, "warnings": warnings}


@api.get("/chunks/{identity}/preview")
def preview(identity: str, request: Request, user=User):
    import pymupdf

    from ..literature.ingest import PDF_LOCK

    db = request.app.state.db
    with db.tx() as c:
        b = owned(c, chunks, identity, user)
        paper = owned(c, papers, b["paper"], user)
    with PDF_LOCK, pymupdf.open(stream=db.read(paper["digest"]), filetype="pdf") as doc:
        page = doc[b["page"] - 1]
        rect = pymupdf.Rect(b["bbox"])
        page.draw_rect(
            rect + (-2, -2, 2, 2),
            color=(0.92, 0.4, 0.06),
            fill=(1, 0.8, 0.1),
            fill_opacity=0.3,
            width=1,
        )
        scale = 1100 / max(page.rect.width, page.rect.height, 1)
        data = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
    return Response(
        data, media_type="image/png", headers={"Cache-Control": "private, no-store"}
    )
