"""数据库只保存随机会话票据的摘要，允许立即注销。"""

import hashlib
import os
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..storage.db import one
from ..storage.tables import accounts, tickets, uid, users

api = APIRouter(prefix="/auth")


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Form):
    name: str = Field(pattern=r"^[a-zA-Z0-9_\-\u4e00-\u9fff]{2,40}$")
    password: str = Field(min_length=8, max_length=128)
    invite: str = ""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()


def who(request: Request):
    with request.app.state.db.tx() as c:
        token = digest(request.cookies.get("forge", ""))
        user = c.execute(
            select(users.c.id)
            .join(tickets, users.c.id == tickets.c.owner)
            .where(tickets.c.id == token, tickets.c.expires > time.time())
        ).scalar()
        if (
            not user
            or c.execute(select(accounts.c.disabled).filter_by(owner=user)).scalar()
        ):
            raise HTTPException(401, "请先登录")
        return user


User = Depends(who)


def login_ticket(request, response, owner):
    token = secrets.token_urlsafe(32)
    with request.app.state.db.tx() as c:
        c.execute(select(users.c.id).filter_by(id=owner).with_for_update()).first()
        if c.execute(select(accounts.c.disabled).filter_by(owner=owner)).scalar():
            raise HTTPException(403, "账号已停用")
        c.execute(
            tickets.insert().values(
                id=digest(token), owner=owner, expires=time.time() + 86400
            )
        )
        name = one(c, users, id=owner)["name"]
    response.set_cookie(
        "forge",
        token,
        max_age=86400,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https" or os.getenv("CF_SECURE_COOKIE") == "1",
    )
    return {"id": owner, "name": name}


@api.post("/register")
def register(body: Credentials, request: Request, response: Response):
    invite = os.getenv("CF_INVITE", "")
    if not invite or not secrets.compare_digest(invite.encode(), body.invite.encode()):
        raise HTTPException(403, "请提供有效邀请码")
    salt = uid()
    password = salt + hash_password(body.password, salt)
    owner = uid()
    with request.app.state.db.tx() as c:
        c.execute(users.insert().values(id=owner, name=body.name, password=password))
    return login_ticket(request, response, owner)


@api.post("/login")
def login(body: Credentials, request: Request, response: Response):
    with request.app.state.db.tx() as c:
        entry = c.execute(select(users).filter_by(name=body.name)).mappings().first()
    stored = entry["password"] if entry else "0" * 96
    if (
        not secrets.compare_digest(
            hash_password(body.password, stored[:32]), stored[32:]
        )
        or not entry
    ):
        raise HTTPException(401, "账号或密码有误")
    return login_ticket(request, response, entry["id"])


@api.get("/me")
def me(request: Request, user=User):
    with request.app.state.db.tx() as c:
        return {"id": user, "name": one(c, users, id=user)["name"]}


@api.post("/logout")
def logout(request: Request, response: Response, user=User):
    with request.app.state.db.tx() as c:
        c.execute(tickets.delete().filter_by(id=digest(request.cookies["forge"])))
    response.delete_cookie("forge")
    return {"ok": True}
