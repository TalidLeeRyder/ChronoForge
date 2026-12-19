"""Project recall uses local embeddings only, even in cloud projects."""

import re

from sqlalchemy import select

from ..literature.retrieve import bm25, embed, vector_key
from ..storage.tables import memories


def lexical(text):
    # Keep adjacent Chinese words together instead of matching common single characters.
    terms = []
    for part in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold()):
        if part[0].isascii():
            if part not in {
                "the",
                "a",
                "is",
                "how",
                "i",
                "we",
                "should",
                "for",
                "which",
                "what",
                "to",
                "can",
                "do",
            }:
                terms.append(part)
        else:
            terms.extend(
                "zh" + part[i : i + 2].encode().hex() for i in range(len(part) - 1)
            )
    return " ".join(terms)


def rank(query, rows, limit=4):
    items = [
        dict(
            id=r["id"], text=r["content"][:500], kind=r["kind"], revision=r["revision"]
        )
        for r in rows
    ]
    lex = bm25(lexical(query), [dict(r, text=lexical(r["text"])) for r in items])
    scores = {r["id"]: 1 / (i + 1) for i, r in enumerate(lex)}

    def boost(r, value):
        scores[r["id"]] = scores.get(r["id"], 0) + value

    key = vector_key(False)
    mode = "bm25"
    if key and items:
        try:
            q, *vectors = embed([query[:500]] + [r["text"] for r in items], key)
            scored = sorted(
                ((sum(a * b for a, b in zip(q, v)), i) for i, v in enumerate(vectors)),
                reverse=True,
            )
            for rank, (score, i) in enumerate(scored[:8]):
                if score >= 0.55 or (
                    score >= 0.35
                    and len(scored) >= 8
                    and score - scored[len(scored) // 2][0] >= 0.12
                ):
                    boost(items[i], score / (rank + 1))
            mode = "hybrid"
        except Exception:
            mode = "bm25-fallback"
    if re.search("上次|回顾|偏好|下一步|下一阶段|研究目标|研究方向", query):
        for i, r in enumerate(
            [
                r
                for r in items
                if r["kind"]
                in ("goal", "preference", "decision", "experiment", "procedure")
            ][:4]
        ):
            boost(r, 0.4 / (i + 1))
    return sorted(
        [r for r in items if r["id"] in scores], key=lambda r: -scores[r["id"]]
    )[:limit], mode


def search(db, run, query):
    revisions = run["input"].get("recall_scope", {})
    with db.tx() as c:
        rows = (
            c.execute(
                select(memories)
                .filter_by(
                    project=run["project"], owner=run["owner"], state="confirmed"
                )
                .where(memories.c.id.in_(revisions))
                .order_by(memories.c.created.desc())
            )
            .mappings()
            .all()
        )
    hits, mode = rank(query, [r for r in rows if r["revision"] == revisions[r["id"]]])
    return {"matches": hits, "strategy": mode}


def proposal(text):
    match = re.search(
        r"(?:^|[。！？\n])\s*(?:请记住[：:，, ]*|我的研究方向是|我的研究目标是|我偏好|今后请|以后请)([^。！？\n]{3,240})(?:[。\n]|$)",
        text,
    )
    if match:
        quote = match.group(0).strip("。！？\n ")
        return {"quote": quote, "kind": "goal" if "研究" in quote else "preference"}
