"""Run inside the worker container after restoring a backup to an empty Qdrant."""

from sqlalchemy import select

from chronoforge.api.papers import corpus
from chronoforge.literature.retrieve import index, vector_key
from chronoforge.storage.db import Store
from chronoforge.storage.tables import papers

db = Store()
key = vector_key(False)
if not key:
    raise SystemExit("local embedding required")
with db.tx() as c:
    docs = c.execute(
        select(papers.c.project, papers.c.id).filter_by(status="published")
    ).all()
for p, k in docs:
    blocks, _ = corpus(db, p, [k])
    index([b for b in blocks if b["kind"] != "bibliography"], key)
    with db.tx() as c:
        c.execute(
            papers.update()
            .filter_by(id=k, project=p, status="published")
            .values(index_key=key)
        )
print("Indexed", len(docs))
