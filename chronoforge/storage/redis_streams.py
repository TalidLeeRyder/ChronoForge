"""Redis 只携带任务编号，业务状态始终回查 PostgreSQL。"""

import os
from uuid import uuid4

import redis


class Stream:
    def __init__(self, url=None, name="cf:tasks", idle=30000):
        self.client = redis.Redis.from_url(
            url or os.environ["CF_REDIS_URL"],
            decode_responses=True,
            socket_timeout=4,
            socket_connect_timeout=2,
        )
        self.name = name
        self.group = "cf-workers"
        self.consumer = "worker-" + uuid4().hex[:10]
        self.cursor = "0-0"
        self.idle = idle

    def ensure(self):
        try:
            self.client.xgroup_create(self.name, self.group, id="0", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def send(self, task):
        return self.client.xadd(
            self.name, {"task_id": task}, maxlen=10000, approximate=True
        )

    def receive(self, block=1000):
        result = self.client.xautoclaim(
            self.name, self.group, self.consumer, self.idle, self.cursor, count=1
        )
        self.cursor = result[0]
        if result[1]:
            return result[1][0]
        batch = self.client.xreadgroup(
            self.group, self.consumer, {self.name: ">"}, count=1, block=block
        )
        return batch[0][1][0] if batch else None

    def ack(self, mid):
        return self.client.xack(self.name, self.group, mid)
