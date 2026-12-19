import time

from fastapi import HTTPException
from sqlalchemy import or_, select

from ..storage.db import one, owned
from ..storage.tables import outbox, projects, task_events, tasks, uid

LEASE = 60
LIMIT = 3


def log(c, t, kind, **info):
    c.execute(
        task_events.insert().values(
            task=t["id"], kind=kind, attempt=t["attempt"], info=info
        )
    )


def enqueue(c, p, user, kind, business, payload):
    c.execute(
        select(projects.c.id).filter_by(id=p, owner=user).with_for_update()
    ).scalar_one()
    key = dict(project=p, kind=kind, business=business)
    old = c.execute(select(tasks).filter_by(**key)).mappings().first()
    if old and old["status"] not in ("failed", "cancelled"):
        return old["id"]
    if old:
        raise HTTPException(409, "请从后台任务恢复原任务")
    from ..api.accounts import reserve

    reserve(c, user)
    tid = uid()
    c.execute(
        tasks.insert().values(
            **key, id=tid, owner=user, payload=payload, status="queued"
        )
    )
    c.execute(outbox.insert().values(task=tid, due=0))
    log(c, one(c, tasks, id=tid), "queued")
    return tid


def repair(db, stream):
    now = time.time()
    with db.tx() as c:
        ids = (
            c.execute(
                select(outbox.c.task)
                .join(tasks, tasks.c.id == outbox.c.task)
                .where(
                    outbox.c.due <= now,
                    or_(
                        tasks.c.status == "queued",
                        (tasks.c.status == "running") & (tasks.c.expires <= now),
                    ),
                )
                .order_by(outbox.c.due)
                .limit(16)
            )
            .scalars()
            .all()
        )
    for tid in ids:
        stream.send(tid)
        with db.tx() as c:
            c.execute(
                outbox.update()
                .filter_by(task=tid)
                .where(outbox.c.due <= now)
                .values(sent=outbox.c.sent + 1, due=now + 30)
            )


def locked(c, tid):
    return (
        c.execute(select(tasks).filter_by(id=tid).with_for_update()).mappings().first()
    )


def claim(db, tid):
    with db.tx() as c:
        t = locked(c, tid)
        now = time.time()
        if not t or t["status"] not in ("queued", "running") or t["expires"] > now:
            return
        owned(c, projects, t["project"], t["owner"])
        if t["attempt"] >= LIMIT:
            c.execute(
                tasks.update()
                .filter_by(id=tid)
                .values(status="failed", error="超过执行次数", lease=None)
            )
            log(c, t, "failed")
            return
        c.execute(
            tasks.update()
            .filter_by(id=tid)
            .values(
                status="running",
                lease=uid(),
                attempt=t["attempt"] + 1,
                expires=now + LEASE,
            )
        )
        row = one(c, tasks, id=tid)
        log(c, row, "running")
        return row


def guard(c, t):
    row = locked(c, t["id"])
    if (
        row["lease"] != t["lease"]
        or row["status"] != "running"
        or row["expires"] <= time.time()
    ):
        raise LostLease()


class LostLease(Exception):
    pass


def heartbeat(db, t):
    with db.tx() as c:
        guard(c, t)
        c.execute(
            tasks.update().filter_by(id=t["id"]).values(expires=time.time() + LEASE)
        )


def finish(db, t, commit):
    with db.tx() as c:
        guard(c, t)
        result = commit(c)
        c.execute(
            tasks.update()
            .filter_by(id=t["id"])
            .values(status="succeeded", lease=None, result=result, error=None)
        )
        log(c, t, "succeeded", result=result)


def fail(db, t, exc):
    with db.tx() as c:
        guard(c, t)
        retry = t["attempt"] < LIMIT and not isinstance(
            exc, (ValueError, HTTPException)
        )
        state = "queued" if retry else "failed"
        reason = (
            str(exc.detail)
            if isinstance(exc, HTTPException)
            else str(exc)[:160]
            if isinstance(exc, ValueError)
            else type(exc).__name__
        )
        due = time.time() + 2 ** t["attempt"]
        c.execute(
            tasks.update()
            .filter_by(id=t["id"])
            .values(status=state, error=reason, expires=due, lease=None)
        )
        c.execute(outbox.update().filter_by(task=t["id"]).values(due=due))
        log(c, t, state, error=reason)


def transition(c, tid, user, action):
    t = locked(c, tid)
    if not t or t["owner"] != user:
        raise HTTPException(404)
    if action == "cancel" and t["status"] in ("queued", "running"):
        state = "cancelled"
    elif action == "recover" and t["status"] in ("failed", "cancelled"):
        from ..api.accounts import reserve

        reserve(c, user)
        state = "queued"
        c.execute(outbox.update().filter_by(task=tid).values(due=0))
    else:
        raise HTTPException(409, "任务状态已改变")
    c.execute(
        tasks.update()
        .filter_by(id=tid)
        .values(
            status=state,
            lease=None,
            expires=0,
            attempt=0 if state == "queued" else t["attempt"],
            error=None,
        )
    )
    log(c, t, state, manual=True)
    return {"status": state}
