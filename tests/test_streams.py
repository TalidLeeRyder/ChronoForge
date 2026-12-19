import os
import time
from uuid import uuid4

import pytest

from chronoforge.experiments import durable as d
from chronoforge.storage.db import Store, one, rows
from chronoforge.storage.redis_streams import Stream
from chronoforge.storage.tables import metadata, projects, task_events, tasks, users


@pytest.fixture
def broker():
    url = os.getenv("CF_TEST_REDIS")
    if not url:
        pytest.skip("CF_TEST_REDIS 未设置")
    name = "test:" + uuid4().hex
    a, b = [Stream(url, name, 20) for _ in range(2)]
    a.ensure()
    b.ensure()
    yield a, b
    a.client.delete(name)


def test_streams(broker):
    a, b = broker

    def pending():
        return a.client.xpending(a.name, a.group)["pending"]

    assert pending() == 0
    mid = a.send("one")
    assert a.receive()[0] == mid and pending() == 1
    time.sleep(0.04)
    assert b.receive()[0] == mid
    assert b.ack(mid) == 1 and pending() == 0
    print("PEL 0->1->0", a.client.xinfo_groups(a.name))
    assert a.client.xlen(a.name) == 1


def test_durable_recovery(tmp_path, monkeypatch, broker):
    a, b = broker
    db = Store(os.getenv("CF_TEST_DB") or "sqlite:///" + str(tmp_path / "db"), tmp_path)
    metadata.create_all(db.engine)
    p = uuid4().hex
    with db.tx() as c:
        c.execute(users.insert().values(id=p, name=p, password="invalid"))
        c.execute(projects.insert().values(id=p, title="test", owner=p))
        tid = d.enqueue(c, p, p, "test", "only", {})
        assert tid == d.enqueue(c, p, p, "test", "only", {})
    with monkeypatch.context() as m:
        m.setattr(a, "send", lambda tid: (_ for _ in ()).throw(ConnectionError()))
        with pytest.raises(ConnectionError):
            d.repair(db, a)
    d.repair(db, a)
    msg = a.receive()
    time.sleep(0.04)
    assert b.receive() == msg
    first = d.claim(db, tid)
    d.heartbeat(db, first)
    assert d.claim(db, tid) is None
    with db.tx() as c:
        c.execute(tasks.update().filter_by(id=tid).values(expires=0))
    second = d.claim(db, tid)
    with pytest.raises(d.LostLease):
        d.finish(db, first, lambda c: {})
    d.finish(db, second, lambda c: {"ok": True})
    assert d.claim(db, tid) is None
    b.ack(msg[0])
    with db.tx() as c:
        assert len(rows(c, task_events, task=tid, kind="succeeded")) == 1
        print(tid, one(c, tasks, id=tid)["result"], second["attempt"])
        tid = d.enqueue(c, p, p, "test", "two", {})
    t = d.claim(db, tid)
    with db.tx() as c:
        d.transition(c, tid, p, "cancel")
    with pytest.raises(d.LostLease):
        d.finish(db, t, lambda c: {})


def test_crash_after_commit_before_ack(tmp_path, broker):
    """A disposable consumer exits without acknowledging the committed result."""
    import subprocess
    import sys

    a, b = broker
    db = Store("sqlite:///" + str(tmp_path / "db"), tmp_path)
    metadata.create_all(db.engine)
    p = uuid4().hex
    with db.tx() as c:
        c.execute(users.insert().values(id=p, name=p, password="invalid"))
        c.execute(projects.insert().values(id=p, title="test", owner=p))
        tid = d.enqueue(c, p, p, "test", "once", {})
    d.repair(db, a)
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os,sys
from chronoforge.storage.db import Store
from chronoforge.storage.redis_streams import Stream
from chronoforge.experiments import durable as d
db=Store(sys.argv[1],sys.argv[2])
s=Stream(os.environ["CF_TEST_REDIS"],sys.argv[3])
mid,body=s.receive()
t=d.claim(db,body["task_id"])
d.finish(db,t,lambda c:{"verified":True})
os._exit(37)
""",
            db.url,
            str(tmp_path),
            a.name,
        ],
        timeout=12,
    )
    assert proc.returncode == 37
    time.sleep(0.05)
    from chronoforge.experiments.worker import deliver

    deliver(db, b, b.receive())
    assert b.client.xpending(b.name, b.group)["pending"] == 0
    with db.tx() as c:
        assert one(c, tasks, id=tid)["result"] == {"verified": True}
        assert len(rows(c, task_events, task=tid, kind="succeeded")) == 1
