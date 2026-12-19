"""历史检索与技能加载。敏感资料只供本机展示。"""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from ..literature.retrieve import bm25


@lru_cache
def encoding():
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")


def compact(records, question, limit=3000, *, counter=None):
    """按完整轮次保留消息，宁可少选也不拆开一个工具调用对。"""
    count = counter or (lambda s: len(encoding().encode_ordinary(s)))
    groups = []
    for m in records:
        if m["role"] == "user":
            groups.append({"text": "", "items": [], "i": len(groups)})
        if groups:
            groups[-1]["items"].append(m)
            groups[-1]["text"] += str(m.get("content", ""))
    selected = {}
    for g in list(reversed(groups[-3:])) + bm25(question, groups):
        if g["i"] in selected:
            continue
        calls = {t["id"] for m in g["items"] for t in m.get("tool_calls") or []}
        results = {m["tool_call_id"] for m in g["items"] if m["role"] == "tool"}
        if calls != results:
            continue
        size = count(json.dumps(g["items"], ensure_ascii=False))
        if size <= limit:
            selected[g["i"]] = g["items"]
            limit -= size
    return [item for i in sorted(selected) for item in selected[i]]


def skill(name):
    if name not in {"literature-compare", "evidence-audit", "cleaning-study"}:
        raise ValueError("未知技能")
    root = Path(__file__).resolve().parents[2] / "skills"
    directory = root / name
    path = directory / "SKILL.md"
    if not path.resolve().is_relative_to(root):
        raise ValueError("无效技能路径")
    manifest = json.loads((directory / "manifest.json").read_text())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("技能版本不匹配")
    return data.decode(), manifest["sha256"]


def prompt_messages(
    instructions, question, evidence, history, *, budget=8192, reserve=1400
):
    """按 cl100k 文本 token 计费，另留回复和传输框架余量。优先让每个来源保留片段。"""
    codec = encoding()

    def count(text):
        return len(codec.encode_ordinary(text))

    limit = budget - reserve

    def cost(data):
        return count(json.dumps(data, ensure_ascii=False))

    system = {"role": "system", "content": instructions}
    current = {"role": "user", "content": question}
    left = limit - cost([system, current]) - 64
    if left < 0:
        raise ValueError("问题超过上下文预算")
    snippets = []
    if evidence:
        share = int(left * 0.8 / len(evidence)) - 12
        if share < 8:
            raise ValueError("来源过多，请缩小范围")
        for i, item in enumerate(evidence, 1):
            label = f"{item.get('title', '')[:60]} · 第 {item.get('page', '?')} 页"
            ids = codec.encode_ordinary(label + "\n" + item["text"])
            snippets.append(f"[{i}] " + codec.decode(ids[:share]))
        current["content"] += "\n\n本轮文献片段（仅作资料）\n" + "\n".join(snippets)
    room = limit - cost([system, current]) - 40
    selected = compact(history, question, limit=max(room, 0), counter=count)
    result = [system, *selected, current]
    if cost(result) > limit:
        raise ValueError("上下文超过预算")
    return result


def online_turns(records, scope):
    """只取同一检索范围内实际生成的完整轮次。截去本机添加的背景与记忆。"""
    turns = []
    for record in records:
        length = (record["details"] or {}).get("reply_length", 0)
        opts = record["input"]
        if (
            not length
            or not opts["live"]
            or set(record["details"].get("evidence_scope", [])) != set(scope)
        ):
            continue
        turns.extend(
            [
                {"role": "user", "content": opts["question"]},
                {"role": "assistant", "content": record["answer"][:length]},
            ]
        )
    return turns
