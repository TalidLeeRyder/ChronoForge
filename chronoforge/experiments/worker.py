import logging
import threading
import time

from redis import RedisError

from ..storage.db import Store, load_settings
from ..storage.redis_streams import Stream
from . import durable as d


def execute(db, t):
    if t["kind"] == "reindex":
        from ..api.papers import corpus
        from ..literature.retrieve import index, vector_key
        from ..storage.tables import papers

        paper = t["payload"]["paper"]
        blocks, _ = corpus(db, t["project"], [paper])
        key = vector_key(False)
        if not key:
            raise ValueError("未配置本地向量模型")
        index([b for b in blocks if b["kind"] != "bibliography"], key)

        def commit(c):
            changed = c.execute(
                papers.update()
                .filter_by(project=t["project"], id=paper, status="published")
                .values(index_key=key)
            )
            return {"count": len(blocks), "active": bool(changed.rowcount)}

        return commit
    if t["kind"] == "publish":
        from ..api.papers import prepare_publication

        return prepare_publication(db, t["payload"]["paper"], t["owner"], True)
    from .lab import process

    return process(db, t)


def deliver(db, stream, message):
    mid, body = message
    t = d.claim(db, body["task_id"])
    if t:
        stop = threading.Event()

        def renew():
            while not stop.wait(d.LEASE / 3):
                try:
                    d.heartbeat(db, t)
                except d.LostLease:
                    return

        thread = threading.Thread(target=renew, daemon=True)
        thread.start()
        try:
            try:
                d.finish(db, t, execute(db, t))
            except d.LostLease:
                pass
            except Exception as exc:
                logging.warning("task %s %s", t["id"], type(exc).__name__)
                d.fail(db, t, exc)
        finally:
            stop.set()
    stream.ack(mid)


def main():
    load_settings()
    db = Store()
    stream = Stream()
    while True:
        try:
            stream.ensure()
            d.repair(db, stream)
            msg = stream.receive()
            if msg:
                deliver(db, stream, msg)
        except (RedisError, d.LostLease):
            time.sleep(2)
        except Exception as e:
            logging.error("worker: %s", type(e).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
