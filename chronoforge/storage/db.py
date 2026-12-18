import os
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError

from .tables import projects, runs, sessions, uid

DEFAULT_URL = "postgresql+psycopg://forge:forge-local-dev@127.0.0.1:55432/forge"


def load_settings():
    from dotenv import dotenv_values

    from ..config import ENV_FILE

    for name, value in dotenv_values(ENV_FILE, encoding="utf-8-sig").items():
        if name.startswith("CF_") and value:
            os.environ.setdefault(name, value)


def url():
    return os.environ.get("CF_DATABASE_URL", DEFAULT_URL).replace(
        "postgresql://", "postgresql+psycopg://"
    )


def one(conn, table, **where):
    row = conn.execute(select(table).filter_by(**where)).mappings().first()
    if not row:
        raise HTTPException(404, "记录不存在")
    return dict(row)


def rows(conn, table, **where):
    return [
        dict(r)
        for r in conn.execute(
            select(table).filter_by(**where).order_by(table.c.created)
        ).mappings()
    ]


def owned(conn, table, identity, user):
    row = one(conn, table, id=identity)
    if table is projects:
        if row["owner"] != user:
            raise HTTPException(404, "项目不存在")
    else:
        one(conn, projects, id=row["project"], owner=user)
        if table is sessions and row["deleted"]:
            raise HTTPException(404, "会话已删除")
        if table is runs:
            one(conn, sessions, id=row["session"], deleted=False)
    return row


class Store:
    def __init__(self, db_url=None, root=None):
        self.url = db_url or url()
        self.engine = create_engine(self.url, pool_pre_ping=True)
        self.root = Path(root or os.getenv("CF_STORAGE", "artifacts/data"))
        self.root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def tx(self):
        try:
            with self.engine.begin() as conn:
                yield conn
        except IntegrityError as e:
            raise HTTPException(409, "重复记录或会话仍在执行") from e

    def put(self, data: bytes) -> str:
        digest = sha256(data).hexdigest()
        path = self.root / digest
        if not path.exists():
            temp = self.root / uid()
            temp.write_bytes(data)
            temp.replace(path)
        return digest

    def read(self, digest):
        path = self.root / digest
        if path.is_symlink() or path.resolve().parent != self.root.resolve():
            raise HTTPException(404)
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise HTTPException(409, "内容校验失败")
        return data
