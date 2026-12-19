"""按 UTC 自然日计数，在线调用按固定预算预留，不代表账单。"""

import os
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from ..storage.db import one
from ..storage.tables import accounts, tickets, uid, usage, users
from .auth import Credentials, Form, User, hash_password

api = APIRouter()


def info(c, user):
    cfg = c.execute(select(accounts).filter_by(owner=user)).mappings().first()
    day = datetime.now(timezone.utc).date().isoformat()
    used = c.execute(select(usage).filter_by(owner=user, day=day)).mappings().first()
    return dict(
        day=day,
        admin=user == os.getenv("CF_ADMIN_ID"),
        disabled=bool(cfg and cfg["disabled"]),
        requests=cfg["requests"] if cfg else 100,
        tokens=cfg["tokens"] if cfg else 200000,
        used=used["requests"] if used else 0,
        reserved=used["tokens"] if used else 0,
    )


def reserve(c, user, tokens=0):
    c.execute(select(users.c.id).filter_by(id=user).with_for_update()).scalar_one()
    cfg = info(c, user)
    if cfg["disabled"]:
        raise HTTPException(403, "账号已停用")
    if cfg["used"] >= cfg["requests"] or cfg["reserved"] + tokens > cfg["tokens"]:
        raise HTTPException(429, "已达到今日配额，UTC 零点重置")
    key = dict(owner=user, day=cfg["day"])
    values = dict(requests=cfg["used"] + 1, tokens=cfg["reserved"] + tokens)
    c.execute(
        usage.update().filter_by(**key).values(**values)
        if cfg["used"]
        else usage.insert().values(**key, **values)
    )


def admin(user):
    if user != os.getenv("CF_ADMIN_ID"):
        raise HTTPException(403, "需要管理员权限")


@api.get("/account")
def account(request: Request, user=User):
    with request.app.state.db.tx() as c:
        return info(c, user)


@api.get("/admin/users")
def listing(request: Request, user=User):
    admin(user)
    with request.app.state.db.tx() as c:
        return [
            dict(id=i, name=n, **info(c, i))
            for i, n in c.execute(select(users.c.id, users.c.name))
        ]


@api.post("/admin/users")
def create(body: Credentials, request: Request, user=User):
    admin(user)
    salt = uid()
    identity = uid()
    with request.app.state.db.tx() as c:
        c.execute(
            users.insert().values(
                id=identity,
                name=body.name,
                password=salt + hash_password(body.password, salt),
            )
        )
    return {"id": identity}


class Limits(Form):
    requests: int = Field(ge=0, le=100000)
    tokens: int = Field(ge=0, le=1000000000)
    disabled: bool = False


@api.patch("/admin/users/{owner}")
def update(owner: str, body: Limits, request: Request, user=User):
    admin(user)
    if owner == user and body.disabled:
        raise HTTPException(409, "不能停用自己")
    with request.app.state.db.tx() as c:
        one(c, users, id=owner)
        c.execute(select(users.c.id).filter_by(id=owner).with_for_update()).first()
        if not c.execute(
            accounts.update().filter_by(owner=owner).values(**body.model_dump())
        ).rowcount:
            c.execute(accounts.insert().values(owner=owner, **body.model_dump()))
        if body.disabled:
            c.execute(tickets.delete().filter_by(owner=owner))
        return info(c, owner)
