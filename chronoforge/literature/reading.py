"""按版面顺序构建章节索引；只返回原始授权片段，预览坐标不变。"""

import re
from collections import defaultdict
from itertools import zip_longest

from .evidence import targets
from .retrieve import retrieve

OVERVIEW = re.compile(
    r"什么样的论文|什么样的文章|概述|概括|介绍.{0,8}(?:论文|文献|文章)|主要.{0,6}(?:做|讲|研究|内容)|讲了什么|总结|综述|贡献|创新|overview|summari[sz]e|what is .* about",
    re.I,
)
DEEP = re.compile(r"全文|逐章|精读|通读|逐节|deep read", re.I)
HEAD = re.compile(
    r"^(?:(\d+(?:\.\d+)*)(?:\.|\s)+(.{2,88})|((?:abstract|introduction|conclusions?|discussion|methods?|results?|experiments?|摘要|引言|结论|实验|方法))[:：]?)$",
    re.I,
)
SECTIONS = [
    ("结论", "conclusion|discussion|limitation|结论|局限"),
    ("引言", "introduction|background|引言|背景"),
    ("实验", "experiment|evaluation|result|performance|实验|评估"),
    ("摘要", "abstract|摘要"),
    ("相关工作", "related work|preliminar|相关工作"),
]
TERMS = {
    "贡献": "we propose contributions novel",
    "创新": "novel propose contributions",
    "数据集": "datasets benchmarks",
    "对比": "comparison baselines",
    "结论": "conclusion findings",
    "局限": "limitations future work",
    "消融": "ablation study",
    "算法": "algorithm",
    "约束": "constraints",
    "清洗": "cleaning",
    "实验": "experimental evaluation results",
    "复杂度": "complexity",
    "公式": "equation",
    "软约束": "soft constraints",
    "硬约束": "hard constraints",
    "误差": "error",
    "模型": "model",
    "损失": "loss function",
}


def strategy(q):
    if targets(q):
        return "指标核验"
    if DEEP.search(q):
        return "逐章精读"
    if OVERVIEW.search(q):
        return "全文概述"
    return "局部检索"


def outline(blocks):
    sections = defaultdict(list)
    current = "摘要"
    parent = ""
    for b in blocks:
        if b["kind"] != "text" or not b.get("paper_evidence", True):
            continue
        t = b["text"].strip()
        m = HEAD.fullmatch(t)
        if m and (
            not m[1]
            or (
                int(m[1].split(".")[0]) < 30
                and re.match(r"^[A-Z一-龥]", m[2])
                and not re.search(r"[=<>%∑]|\d{3,}", t)
                and not t.endswith((".", ",", "。"))
            )
        ):
            if not m[1] or "." not in m[1]:
                parent = t
            current = t if parent == t else parent + " / " + t
        sections[current].append(b)
    return sections


def summarize(blocks, limit):
    sections = outline(blocks)
    categories = defaultdict(list)
    first = True
    for heading, group in sections.items():
        label = next(
            (k for k, pat in SECTIONS if re.search(pat, heading, re.I)), "方法"
        )
        body = [
            b
            for b in group
            if len(b["text"]) >= 85
            and b["text"] != heading
            and not re.match(
                r"^(?:Proc\. ACM|Table |Fig\.|Figure |ACM Reference|Permission|CCS Concepts|Additional Key|https?://)",
                b["text"],
            )
        ]
        if label == "摘要":
            body = [
                b
                for b in body
                if not re.search(r"University|Institute of|@[a-z]", b["text"])
            ] or body
        if first:
            first = False
            categories["标题"].append([group[0]])
        if body:
            # 在每节内部选出首段、贡献/实测段与尾段，再跨节轮换。
            salient = sorted(
                body,
                key=lambda b: (
                    -len(
                        re.findall(
                            r"we (?:propose|present|show|introduce)|contribut|outperform|improv|limitation|\d+%|提出|提升",
                            b["text"],
                            re.I,
                        )
                    )
                ),
            )
            categories[label].append([body[0], *salient[:2], body[-1], *body[1:]])

    def weave(groups):
        return [b for row in zip_longest(*groups) for b in row if b]

    ordered = weave(
        [
            weave(categories[k])
            for k in ["标题", "摘要", "引言", "方法", "实验", "结论", "相关工作"]
        ]
    )
    return list({b["id"]: b for b in ordered + blocks if b["kind"] == "text"}.values())[
        :limit
    ], len(sections)


def read(q, blocks, key, attempt):
    mode = strategy(q)
    blocks = [
        b
        for b in blocks
        if b["kind"] != "bibliography" and b.get("paper_evidence", True)
    ]
    if mode in ("全文概述", "逐章精读"):
        hits, n = summarize(blocks, 24 if mode == "全文概述" else 48)
        return hits, [], n
    extra = " ".join(v for k, v in TERMS.items() if k in q)
    if mode == "指标核验":
        extra += [
            "",
            " table model metric implementation settings",
            " look-back window experimental baselines",
        ][attempt]
    elif attempt:
        extra += " " + (
            "introduction methodology approach"
            if attempt == 1
            else "evaluation discussion conclusion"
        )
    hits, warnings = retrieve(
        q + " " + extra,
        blocks,
        key,
        strategy="bm25"
        if attempt == 2 or (mode == "指标核验" and attempt == 0)
        else "balanced",
        limit=[8, 20, 40][attempt],
    )
    if mode == "指标核验":
        return hits, warnings, 0
    positions = {b["id"]: i for i, b in enumerate(blocks)}
    selected = {}
    for b in hits:
        i = positions[b["id"]]
        for k in (i, i + 1, i - 1):
            if 0 <= k < len(blocks) and abs(blocks[k]["page"] - b["page"]) <= 1:
                selected[blocks[k]["id"]] = blocks[k]
    return list(selected.values()), warnings, 0
