"""One API process owns the interactive stream. Queued runs are the durable outbox."""

import logging
import threading
import time

from sqlalchemy import select

from ..storage.redis_streams import Stream
from ..storage.tables import runs


class ResearchQueue:
    def __init__(self, db, work, name):
        self.db, self.work = db, work
        self.stream = Stream(name=name)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.consume, daemon=True)
        self.thread.start()

    def consume(self):
        repair = 0
        while not self.stop.is_set():
            try:
                if time.monotonic() >= repair:
                    self.stream.ensure()
                    with self.db.tx() as c:
                        ids = (
                            c.execute(
                                select(runs.c.id)
                                .filter_by(status="queued", active=True)
                                .where(runs.c.input["mode"].as_string() == "autonomous")
                                .order_by(runs.c.created)
                                .limit(32)
                            )
                            .scalars()
                            .all()
                        )
                    for rid in ids:
                        self.stream.send(rid)
                    repair = time.monotonic() + 10
                msg = self.stream.receive(500)
                if msg:
                    mid, body = msg
                    # Always consult the checkpoint. A duplicate cannot re-enter a running run.
                    rid = body.get("task_id")
                    if rid:
                        with self.db.tx() as c:
                            queued = c.execute(
                                select(runs.c.id)
                                .filter_by(id=rid, status="queued", active=True)
                                .where(runs.c.input["mode"].as_string() == "autonomous")
                            ).first()
                        if queued:
                            self.work(rid, True)
                    self.stream.ack(mid)
            except Exception as e:
                logging.warning("research stream %s", type(e).__name__)
                repair = 0
                self.stop.wait(2)

    def submit(self, rid):
        try:
            self.stream.send(rid)
        except Exception as e:
            logging.warning("queued for repair %s", type(e).__name__)

    def close(self):
        self.stop.set()
        self.thread.join()
