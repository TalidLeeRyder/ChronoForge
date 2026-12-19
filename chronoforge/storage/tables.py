"""不可变 ID 贯穿业务表、检查点与前端事件。"""

import time
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Column as C

metadata = MetaData()


def uid():
    return uuid4().hex


def table(name, *cols):
    return Table(
        name,
        metadata,
        C("id", String(64), primary_key=True, default=uid),
        C("created", Float, nullable=False, default=time.time),
        *cols,
    )


def key(name):
    return C(name, String(128), nullable=False)


def project_table(name, *cols):
    return table(name, key("project"), *cols)


users = table(
    "users",
    key("name"),
    key("password"),
    C("admin", Boolean, default=False),
    UniqueConstraint("name"),
)
tickets = table("tickets", key("owner"), C("expires", Float, nullable=False))
projects = table(
    "projects", key("owner"), key("title"), C("cloud", Boolean, default=False)
)
sessions = project_table(
    "sessions",
    key("title"),
    C("parent", String),
    C("archived", Boolean, default=False),
    C("manual", Boolean, default=False),
    C("deletion", String),
    C("expiry", Float),
    C("deleted", Boolean, default=False),
)
messages = table(
    "messages",
    key("session"),
    key("role"),
    C("content", Text),
    C("sources", JSON),
    C("run", String),
)
runs = project_table(
    "runs",
    key("session"),
    key("owner"),
    key("request_key"),
    key("digest"),
    key("status"),
    C("active", Boolean, nullable=False),
    C("input", JSON),
    C("answer", Text, default=""),
    C("sources", JSON, default=list),
    C("seq", Integer, default=0),
    C("decision", JSON),
    C("details", JSON, default=dict),
    UniqueConstraint("session", "request_key"),
)
Index(
    "one_active_run_per_session",
    runs.c.session,
    unique=True,
    postgresql_where=runs.c.active,
    sqlite_where=runs.c.active,
)
events = table(
    "run_events",
    key("run"),
    C("seq", Integer),
    key("kind"),
    C("payload", JSON),
    UniqueConstraint("run", "seq"),
)
approvals = project_table(
    "approvals", key("run"), C("proposal", JSON), key("state"), UniqueConstraint("run")
)
papers = project_table(
    "papers",
    key("digest"),
    key("family"),
    C("title", Text),
    key("status"),
    C("source", Text),
    C("pages", Integer),
    C("index_key", String),
    UniqueConstraint("project", "digest"),
)
chunks = project_table(
    "chunks",
    key("paper"),
    C("page", Integer),
    C("bbox", JSON),
    C("text", Text),
    key("kind"),
    C("meta", JSON),
)
Index("by_paper", chunks.c.project, chunks.c.paper)
documents = project_table(
    "context_documents",
    key("digest"),
    C("title", Text),
    C("pieces", JSON),
    UniqueConstraint("project", "digest"),
)
memories = project_table(
    "memories",
    key("owner"),
    key("kind"),
    key("state"),
    C("content", Text),
    C("revision", Integer),
    C("source", JSON),
)
versions = table(
    "memory_versions",
    key("memory"),
    C("revision", Integer),
    C("snapshot", JSON),
    UniqueConstraint("memory", "revision"),
)
assets = project_table("artifacts", key("digest"), key("run"), C("size", Integer))

tasks = project_table(
    "tasks",
    key("owner"),
    key("kind"),
    key("business"),
    C("payload", JSON),
    C("status", String, index=True),
    C("attempt", Integer, default=0),
    C("lease", String),
    C("expires", Float, default=0),
    C("result", JSON),
    C("error", Text),
    UniqueConstraint("project", "kind", "business"),
)
task_events = table(
    "task_events", key("task"), key("kind"), C("attempt", Integer), C("info", JSON)
)
outbox = table(
    "outbox",
    C("task", String, unique=True),
    C("due", Float, index=True),
    C("sent", Integer, default=0),
)
datasets = project_table(
    "datasets",
    key("digest"),
    C("name", Text),
    C("profile", JSON),
    UniqueConstraint("project", "digest"),
)
plans = project_table(
    "plans",
    key("dataset"),
    C("protocol", JSON),
    key("status"),
    C("parent", String, unique=True),
    C("round", Integer),
)
experiments = project_table(
    "experiments",
    key("plan"),
    C("task", String, unique=True),
    C("records", JSON),
    C("report", JSON),
)
hypotheses = project_table(
    "hypotheses",
    C("plan", String, unique=True),
    C("statement", Text),
    key("status"),
    C("evidence", JSON),
)
accounts = table(
    "account_limits",
    C("owner", String, unique=True),
    C("disabled", Boolean, default=False),
    C("requests", Integer),
    C("tokens", Integer),
)
usage = table(
    "daily_usage",
    key("owner"),
    key("day"),
    C("requests", Integer, default=0),
    C("tokens", Integer, default=0),
    UniqueConstraint("owner", "day"),
)
