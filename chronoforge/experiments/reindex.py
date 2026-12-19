"""仅为当前已发布且没有对应本地向量索引的版本补建索引。"""

from sqlalchemy import select

from ..literature.retrieve import vector_key
from ..storage.db import Store, load_settings
from ..storage.tables import papers, projects
from .durable import enqueue


def main():
    load_settings()
    db = Store()
    key = vector_key(False)
    if not key:
        raise SystemExit("CF_EMBED_DIR required")
    with db.tx() as c:
        docs = c.execute(
            select(papers.c.id, papers.c.project, projects.c.owner, papers.c.index_key)
            .join(projects, projects.c.id == papers.c.project)
            .where(papers.c.status == "published")
        ).all()
        for k, p, u, old in docs:
            if key != old:
                print(enqueue(c, p, u, "reindex", k, {"paper": k}))


if __name__ == "__main__":
    main()
