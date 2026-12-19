"""Scoped candidate retrieval. Only original blocks can become evidence."""

import re
from itertools import zip_longest

from .evidence import targets, validate
from .reading import outline, read
from .retrieve import bm25


def investigate(blocks, key, question, query="", page=0, section="", hypothesis=""):
    blocks = [
        b
        for b in blocks
        if b["kind"] in ("cell", "text") and b.get("paper_evidence", True)
    ]
    if page:
        blocks = [b for b in blocks if b["page"] == page]
    if section:
        blocks = [
            b
            for title, group in outline(blocks).items()
            if section.lower() in title.lower()
            for b in group
        ]
    if not blocks:
        return [], ["未找到指定原文"]
    q = query or question
    primary, warnings, _ = read(q, blocks, key, 0)
    variants = [primary]
    if q != question:
        variants.append(bm25(question, blocks)[:10])
    if hypothesis:
        variants.append(bm25(hypothesis, blocks)[:10])
    if page or section:
        variants.append(blocks[:8])
    ranked = {b["id"]: b for row in zip_longest(*variants) for b in row if b}
    if not ranked:
        retry, w, _ = read(q, blocks, key, 1)
        warnings += w
        ranked = {b["id"]: b for b in retry}
    if not targets(question):
        return list(ranked.values())[:8], warnings
    pid = blocks[0]["paper"]
    for attempt in range(3):
        hits, _, missing = validate(question, {pid: list(ranked.values())}, [pid])
        if hits and not missing:
            break
        if attempt < 2:
            more, w, _ = read(question, blocks, key, attempt + 1)
            warnings += w
            ranked.update({b["id"]: b for b in more})
    return hits[:8], warnings + missing


def audit(claims, sources, scope):
    errors = []
    covered = set()
    lines = []
    for claim in claims:
        n = claim.get("source")
        quote = claim.get("quote")
        text = claim.get("claim")
        if type(n) != int or not 1 <= n <= len(sources):
            errors.append("引用编号越界")
            continue
        block = sources[n - 1]
        if (
            block["paper"] not in scope
            or not isinstance(quote, str)
            or len(quote.strip()) < 6
            or quote not in block["text"]
            or not isinstance(text, str)
            or not text.strip()
            or re.search(r"\[\d+\]", text)
        ):
            errors.append(f"引用 {n} 需要逐字原文与独立陈述")
            continue
        covered.add(block["paper"])
        lines.append(f"- {text.strip()[:1000]} [{n}]\n\n  > {quote[:300]}")
    if set(scope) - covered:
        errors.append("部分论文缺少有效引用")
    return lines, list(dict.fromkeys(errors))
