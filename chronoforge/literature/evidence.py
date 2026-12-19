"""研究练习的确定性事实校验。无法定位的通用主张保留原文供复核。"""

import re
from itertools import product


def targets(question):
    models = list(
        dict.fromkeys(
            re.findall(r"DLinear|PatchTST/(?:42|64)", question, re.IGNORECASE)
        )
    )
    models = [
        "DLinear" if m.lower() == "dlinear" else "PatchTST/" + m[-2:] for m in models
    ]
    h = re.search(r"(\d+)\s*(?:步|steps?)", question)
    fields = list(
        dict.fromkeys(re.findall(r"(?<![A-Z])(?:MSE|MAE)(?![A-Z])", question.upper()))
    )
    if not fields and re.search("平均核|核大小|kernel", question, re.IGNORECASE):
        fields = ["kernel_size"]
    elif not fields and re.search("窗口|look.?back", question, re.IGNORECASE):
        fields = ["lookback"]
    return list(
        product(
            models,
            [int(h[1]) if h and fields and fields[0] in ("MSE", "MAE") else None],
            fields,
        )
    )


def fact(c, model, horizon, field):
    if c["kind"] == "bibliography":
        return None
    m = c["meta"]
    text = c["text"]
    if field in {"MSE", "MAE"}:
        if c["kind"] != "cell" or (m["model"], m["horizon"], m["field"]) != (
            model,
            horizon,
            field,
        ):
            return None
        value = m["value"]
    else:
        if c["kind"] != "text" or model not in text:
            return None
        if field == "kernel_size":
            pattern = r"moving average kernel size for decomposition is (\d+)"
        elif model == "DLinear":
            pattern = r"L\s*=\s*(\d+) for (?:DLinear|LTSF-Linear)"
        else:
            pattern = re.escape(model) + r"[^/]{0,120}?window L\s*=\s*(\d+)"
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            return None
        value = int(match[1])
    return {
        "paper": m.get("alias", c["paper"]),
        "page": c["page"],
        "table": m.get("table"),
        "model": model,
        "horizon": horizon,
        "field": field,
        "value": value,
        "chunk_id": c["id"],
    }


def validate(question, groups, requested):
    wants = targets(question)
    aliases = requested_aliases(question)
    tables = {
        int(n) for n in re.findall(r"(?:表|Table)\s*(\d+)", question, re.IGNORECASE)
    }
    by_alias = {
        a: int(t)
        for a, t in re.findall(
            r"(?<![A-Za-z])([DP])\s*(?:论文)?\s*表\s*(\d+)", question
        )
    }
    datasets = set(
        re.findall(
            r"ETT[hm][12]|weather|electricity|traffic|exchange|ILI",
            question,
            re.IGNORECASE,
        )
    )
    hits = []
    missing = []
    facts = []
    for paper in requested:
        candidates = [
            c
            for c in groups.get(paper, [])
            if c.get("paper_evidence", True)
            and c.get("kind") in ("cell", "text")
            and c.get("paper") == paper
        ]
        if aliases:
            candidates = [c for c in candidates if c["meta"].get("alias") in aliases]
        if not wants:
            if candidates:
                from .reading import strategy

                kind = strategy(question)
                cap = {"全文概述": 18, "逐章精读": 32}.get(kind, 10)
                chosen = candidates[: max(3, cap // max(1, len(requested)))]
                hits.extend(chosen)
                if (
                    sum(len(c["text"]) for c in chosen) < 160
                    and all(len(c["text"]) < 80 for c in chosen)
                    and len(chosen) > 1
                ):
                    missing.append(paper + " 缺少正文")
            else:
                missing.append(paper)
            continue
        for model, horizon, field in wants:
            for c in candidates:
                if field in ("MSE", "MAE"):
                    expected = by_alias.get(c["meta"].get("alias"))
                    if expected is not None and c["meta"].get("table") != expected:
                        continue
                    if tables and c["meta"].get("table") not in tables:
                        continue
                    if datasets and {x.lower() for x in datasets} != {"etth1"}:
                        continue
                    if "单变量" in question:
                        continue
                f = fact(c, model, horizon, field)
                if f:
                    hits.append(c)
                    facts.append(f)
                    break
            else:
                missing.append(f"{paper} {model} {horizon or ''} {field}")
    found = {b["meta"].get("alias") for b in hits}
    missing.extend("缺少论文 " + alias for alias in sorted(aliases - found))
    return list({h["id"]: h for h in hits}.values()), facts, missing


def requested_aliases(question):
    """两篇练习论文的显式别名仅用于判断缺口，不能增加检索权限。"""
    return set(re.findall(r"(?<![A-Za-z])([DP])\s*(?=论文|表|附录|第)", question))
