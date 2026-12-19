"""可恢复的研究图。分支只保存候选 ID，原文按项目回读。"""

import asyncio
import json
import re
import time
from operator import add
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from sqlalchemy import select

from ..api.papers import corpus
from ..api.projects import private_search, recalled
from ..literature.evidence import validate
from ..literature.reading import read as read_paper
from ..literature.reading import strategy
from ..literature.retrieve import bm25
from ..models import Q01, replay_q01
from ..models_stream import (
    CHAT_OUTPUT_TOKENS,
    GENERATION_TIMEOUT_SECONDS,
    PAPER_OUTPUT_TOKENS,
    ModelAdapter,
)
from ..runtime import make_executor
from ..runtime.context import compact, online_turns, prompt_messages, skill
from ..storage.db import one, rows
from ..storage.tables import assets, chunks, messages, papers, projects, runs, uid
from ..tracing import execute_traced
from .router import MODES, SOCIAL, asks_paper, followup_query, instructions, route


class Work(TypedDict, total=False):
    mode: str
    question: str
    query: str
    ids: list[str]
    scope: list[str]
    round: int
    branches: Annotated[list[dict], add]
    sources: list[dict]
    facts: list[dict]
    gaps: list[str]
    answer: str
    accepted: bool
    status: str
    warnings: list[str]


def merge(branches):
    by_paper = {}
    for b in sorted(branches, key=lambda b: (b["round"], b["paper"])):
        by_paper.setdefault(b["paper"], {}).update(dict.fromkeys(b["ids"]))
    return {k: list(v) for k, v in sorted(by_paper.items())}


class Trace:
    def __init__(self, emit):
        self.emit_event = emit

    def emit(self, event):
        self.emit_event(
            "tool." + event.event,
            {"name": event.tool, "id": event.call_id, "error": event.error_type},
        )


async def generate(messages, emit, tools=(), *, max_tokens=CHAT_OUTPUT_TOKENS):
    adapter = ModelAdapter()
    parts = []
    calls = []
    started = time.monotonic()
    from ..runtime.gateway import capacity

    with capacity(adapter.config.model):
        async with asyncio.timeout(GENERATION_TIMEOUT_SECONDS):
            async for k, v in adapter.astream(messages, tools, max_tokens=max_tokens):
                if k == "text":
                    parts.append(v)
                    if not tools:
                        emit("model.delta", {"text": v})
                elif k == "call":
                    calls.append(v)
                else:
                    emit(
                        "model.usage",
                        {
                            k: v[k]
                            for k in (
                                "prompt_tokens",
                                "completion_tokens",
                                "total_tokens",
                            )
                            if k in v
                        },
                    )
    emit(
        "model.completed",
        {
            "duration_ms": round((time.monotonic() - started) * 1000),
            "model": adapter.config.model,
        },
    )
    return "".join(parts), calls


def sample(q, options, emit):
    """演示和真实模型共用已授权的工具执行器。"""
    executor = make_executor(set(options["sample_scope"]))
    request = [{"role": "user", "content": q}]
    if options["live"]:
        _, calls = asyncio.run(generate(request, emit, executor.schemas()))
        if len(calls) != 1:
            raise ValueError("需要一次检索")
        answer = {"role": "assistant", "content": None, "tool_calls": calls}
    else:
        answer = replay_q01(request, executor.schemas())
    tool = execute_traced(
        executor, answer["tool_calls"][0], run_id=options["run_id"], trace=Trace(emit)
    )
    history = request + [answer, tool]
    if options["live"]:
        text, _ = asyncio.run(generate(history, emit))
    else:
        text = replay_q01(history, [])["content"]
    return text


def build_research(db, run, saver, emit):
    p, user, rid = run["project"], run["owner"], run["id"]
    options = run["input"]

    def node(name, fn):
        def wrapped(state):
            emit("node.started", {"name": name})
            try:
                out = fn(state)
            except Exception as exc:
                from langgraph.errors import GraphInterrupt

                if not isinstance(exc, GraphInterrupt):
                    emit("node.failed", {"name": name, "error": type(exc).__name__})
                raise
            emit("node.completed", {"name": name})
            return out

        return wrapped

    if options["mode"] == "autonomous":
        from .supervisor import build

        return build(db, run, saver, emit, node)

    def planner(state):
        ids = options["paper_ids"]
        scope = options["scope"]
        mode = route(options["question"], ids, options["mode"])
        if mode == "single_paper_review" and len(scope) > 1:
            raise ValueError("单篇研读只允许选择一篇")
        sample_requested = not ids and (
            options["sample"]
            or (options["question"] == Q01 and options["mode"] == "auto")
        )
        if mode == "conversation" or sample_requested:
            scope = []
        denied = (ids and not options["scope"]) or (
            sample_requested
            and (
                options.get("allowed_papers") is not None
                or "D" not in options["sample_scope"]
            )
        )
        needs_scope = (
            not ids
            and not sample_requested
            and (
                MODES[mode].requires_evidence
                or (mode != "conversation" and asks_paper(options["question"]))
            )
        )
        if denied:
            scope = []
        query = options["question"]
        if scope and options.get("include_history") and options["live"]:
            with db.tx() as c:
                last = (
                    c.execute(
                        select(runs.c.details, runs.c.input)
                        .filter_by(
                            session=run["session"],
                            project=p,
                            owner=user,
                            status="succeeded",
                        )
                        .where(runs.c.created < run["created"])
                        .order_by(runs.c.created.desc())
                        .limit(1)
                    )
                    .mappings()
                    .first()
                )
            if (
                last
                and last["input"]["live"]
                and last["details"].get("facts")
                and set(last["details"].get("evidence_scope", [])) == set(scope)
            ):
                query = followup_query(
                    query,
                    last["details"].get("metric_query") or last["input"]["question"],
                )
        return {
            "mode": mode,
            "ids": ids,
            "scope": scope,
            "question": options["question"],
            "query": query,
            "round": 0,
            "gaps": ["无可读论文"] if denied or needs_scope else [],
            "status": "blocked" if denied else "partial" if needs_scope else "complete",
        }

    def dispatch(state):
        if not state["scope"]:
            return "write"
        return [
            Send(
                "read",
                {
                    "question": state.get("query", state["question"]),
                    "paper": k,
                    "round": state["round"],
                },
            )
            for k in state["scope"]
        ]

    def read(state):
        paper = state["paper"]
        emit("tool.started", {"name": "search_papers", "paper": paper})
        try:
            blocks, key = corpus(db, p, [paper])
            i = state["round"]
            q = state["question"]
            hits, warnings, n = read_paper(q, blocks, key, i)
            emit(
                "paper.coverage",
                {
                    "strategy": strategy(q),
                    "sections": n,
                    "pages": len({b["page"] for b in blocks}),
                    "selected": len({b["page"] for b in hits}),
                    "attempt": i + 1,
                },
            )
            branch = {
                "paper": paper,
                "round": i,
                "ids": [c["id"] for c in hits],
                "warnings": warnings,
            }
            raw = json.dumps(hits, ensure_ascii=False).encode()
            if len(raw) > 5000:
                asset = uid()
                with db.tx() as c:
                    c.execute(
                        assets.insert().values(
                            id=asset,
                            run=rid,
                            project=p,
                            digest=db.put(raw),
                            size=len(raw),
                        )
                    )
                emit("artifact.created", {"artifact_id": asset})
            emit(
                "tool.succeeded",
                {"name": "search_papers", "paper": paper, "count": len(hits)},
            )
            return {"branches": [branch]}
        except Exception as e:
            emit("tool.failed", {"name": "search_papers", "error": type(e).__name__})
            raise

    def check(state):
        groups = merge(state["branches"])
        lookup = {}
        with db.tx() as c:
            for pid, ids in groups.items():
                record = one(c, papers, id=pid, project=p, status="published")
                data = {
                    r["id"]: dict(r)
                    for r in c.execute(
                        chunks.select().where(
                            chunks.c.project == p,
                            chunks.c.paper == pid,
                            chunks.c.id.in_(ids),
                        )
                    ).mappings()
                }
                lookup[pid] = [
                    {**data[k], "title": record["title"]} for k in ids if k in data
                ]
        sources, facts, gaps = validate(
            state.get("query", state["question"]), lookup, state["ids"]
        )
        warnings = sorted({w for b in state["branches"] for w in b["warnings"]})
        if (
            state["mode"] == "cross_paper_synthesis"
            and len(state["scope"]) < 2
            and not gaps
        ):
            gaps.append("跨篇对比至少需要两篇可读论文。")
        return {
            "sources": sources,
            "facts": facts,
            "gaps": gaps,
            "warnings": warnings,
            "status": "partial" if gaps else "complete",
            "round": state["round"] + 1,
        }

    def again(state):
        if state["gaps"] and state["round"] <= 2:
            missing = [
                k for k in state["scope"] if any(g.startswith(k) for g in state["gaps"])
            ]
            if missing:
                return [
                    Send(
                        "read",
                        {
                            "question": state["question"],
                            "paper": k,
                            "round": state["round"],
                        },
                    )
                    for k in missing
                ]
        return "write"

    def write(state):
        q, mode = state["question"], state["mode"]
        sources = state.get("sources", [])
        facts = state.get("facts", [])
        status = state.get("status", "complete")
        result = []
        with db.tx() as c:
            project = one(c, projects, id=p, owner=user)
            history = (
                rows(c, messages, session=run["session"])
                if re.search("回顾历史|历史对话|上次说", q)
                else []
            )
            memory = [] if SOCIAL.fullmatch(q) else recalled(c, p, user)
            private = [] if SOCIAL.fullmatch(q) else private_search(c, p, q)
        relevant = bm25(q, [{**m, "text": m["content"]} for m in memory])
        memory = list({m["id"]: m for m in relevant + memory}.values())
        if options["live"] and not project["cloud"]:
            raise PermissionError()
        policy = instructions(mode, bool(sources))
        if sources and strategy(q) in ("全文概述", "逐章精读"):
            policy += "先用一句话概括论文的研究问题和主要贡献，再结合各章原文解释动机、方法、实验结论与局限。优先使用标题和摘要，不从文件名猜测。区分抽取节选与全文，不夸大覆盖范围。"
            if strategy(q) == "逐章精读":
                policy += "按章节依次解释关键假设和推导，再综合总结。"
        reply_length = 0
        if mode == "cross_paper_synthesis":
            guide, digest = skill("literature-compare")
            emit("skill.loaded", {"name": "literature-compare", "sha256": digest})
            policy += guide
        if (
            not options["live"]
            and not state.get("gaps")
            and mode == "experiment_design"
        ):
            result.append(
                "### 实验草案（未执行）\n"
                + q
                + "\n\n固定数据版本、预测起点和评价掩码，按时间切分训练、验证、测试。对比 Repeat 和仅使用历史的移动平均，用验证集选窗口，在原尺度复算 MAE 与 RMSE。"
            )
        elif not options["live"] and not state.get("gaps") and mode == "coding_handoff":
            result.append(
                "### 研究方案交接（未执行）\n"
                + q
                + "\n\n- 输入：数据摘要、时间列、目标列、切分和预测步长\n- 输出：序列 ID、起点、目标时间、步长、预测值\n- 验收：检查未来信息、重复键和独立真值"
            )
        elif (
            not options["live"] and not state.get("gaps") and mode == "result_analysis"
        ):
            result.append(
                "### 结果分析\n当前仅能核对文献和已有说明，未执行本地实验。请分别核对数据版本、协议和独立评分依据。"
            )
        streamed = False
        if (
            status != "blocked"
            and not state["ids"]
            and options.get("allowed_papers") is None
            and (options["sample"] or (q == Q01 and options["mode"] == "auto"))
        ):
            result.append(
                "### DLinear 教学样例 · 手工核对数据\n"
                + sample(q, {**options, "run_id": rid}, emit)
            )
            streamed = options["live"]
        elif facts:
            result.append("### 已定位的论文事实")
            for f in facts:
                idx = next(
                    i for i, c in enumerate(sources, 1) if c["id"] == f["chunk_id"]
                )
                extra = f" · ETTh1 {f['horizon']} 步" if f["horizon"] else ""
                result.append(
                    f"- {sources[idx - 1]['title']} · {f['model']}{extra} · {f['field']} **{f['value']}** [{idx}]"
                )
        elif state.get("gaps") and not state["ids"] and status != "blocked":
            result.append(
                "本轮没有选择论文，未调用在线模型。请在「论文库」上传并确认发布 PDF，再勾选论文提问。"
            )
        elif state.get("gaps") and not sources:
            result.append(
                "当前范围内未找到可核验的证据。请先选择已发布且有权查阅的论文。"
            )
        elif options["live"]:
            prior = []
            if options.get("include_history") and not SOCIAL.fullmatch(q):
                with db.tx() as c:
                    previous = (
                        c.execute(
                            select(runs.c.input, runs.c.answer, runs.c.details)
                            .filter_by(
                                session=run["session"],
                                project=p,
                                owner=user,
                                status="succeeded",
                            )
                            .where(runs.c.created < run["created"])
                            .order_by(runs.c.created.desc())
                            .limit(40)
                        )
                        .mappings()
                        .all()
                    )
                prior = online_turns(reversed(previous), state["scope"])
            prompt = (
                prompt_messages(
                    policy,
                    q,
                    sources,
                    prior,
                    budget=16000
                    if sources and strategy(q) in ("全文概述", "逐章精读")
                    else 8192,
                )
                if sources
                else prompt_messages(policy, q, sources, prior)
            )
            limit = PAPER_OUTPUT_TOKENS if sources else CHAT_OUTPUT_TOKENS
            words, _ = asyncio.run(generate(prompt, emit, max_tokens=limit))
            if sources:
                refs = [int(n) for n in re.findall(r"\[(\d+)\]", words)]
                if not refs or any(n < 1 or n > len(sources) for n in refs):
                    words = "生成稿引用未通过核验，请查看原文片段。"
                    status = "partial"
            if not words.strip():
                raise ValueError("模型没有返回正文")
            if status == "complete":
                reply_length = len(words)
            result.append(words)
            streamed = True
        elif sources:
            result.append("### " + strategy(q) + " · 原文节选")
            result.extend(f"[{i}] {b['text'][:320]}" for i, b in enumerate(sources, 1))
        elif not result and SOCIAL.fullmatch(q):
            result.append(
                "我是 ChronoForge，时间序列科研助手。当前使用本地模式，可以帮你查论文、对比指标、定位原页和记录研究决定。试试「核对一项指标」，或在论文库发布 PDF 后选中提问。"
            )
        elif not result:
            result.append(
                "本地检索模式。选择已发布的论文后可定位原文，也可试用 DLinear 示例或输入实验设计问题。"
            )
        if state.get("gaps") and sources:
            labels = [
                x for x in state["gaps"] if x.startswith(("缺少论文", "跨篇对比"))
            ]
            result.append("证据不足，未覆盖部分不作推断。" + "、".join(labels))
        if (
            not streamed
            and mode == "cross_paper_synthesis"
            and len(sources) > 1
            and not facts
        ):
            result.append(
                "以上片段按论文分组。结论需先核对数据集、输入窗口和评测口径。"
            )
        if not re.search("记忆|决策|决定|研究目标|回顾|上次|偏好", q):
            memory = relevant
        if memory:
            result.append(
                "### 已确认记忆\n"
                + "\n".join("- " + m["content"][:320] for m in memory[:4])
            )
        if private:
            result.append(
                "### 私有背景 · 非论文证据\n"
                + "\n".join(b["title"] + " · " + b["text"][:300] for b in private[:2])
            )
        if not streamed and re.search("回顾历史|历史对话|上次说", q):
            prior = [{"role": m["role"], "content": m["content"]} for m in history[:-1]]
            selected = compact(prior, q, limit=1000, counter=lambda s: len(s.encode()))
            if selected:
                result.append(
                    "### 会话回顾\n" + "\n".join(m["content"][:240] for m in selected)
                )
        text = "\n\n".join(result)
        if not streamed:
            for i in range(0, len(text), 100):
                emit("model.delta", {"text": text[i : i + 100]})
        emit(
            "answer.final",
            {
                "text": text,
                "sources": sources,
                "details": {
                    "facts": facts,
                    "metric_query": state.get("query") if facts else None,
                    "reply_length": reply_length,
                    "evidence_scope": state["scope"],
                    "mode": mode,
                    "answer_status": status,
                    "warnings": state.get("warnings", []),
                    "rounds": state.get("round", 0),
                },
            },
        )
        return {"answer": text, "status": status}

    def approval(state):
        decision = interrupt({"kind": "decision", "content": options["remember"]})
        return {"accepted": decision == "approved"}

    graph = StateGraph(Work)
    for name, fn in [
        ("plan", planner),
        ("read", read),
        ("validate", check),
        ("write", write),
        ("approve", approval),
    ]:
        graph.add_node(name, node(name, fn))
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch)
    graph.add_edge("read", "validate")
    graph.add_conditional_edges("validate", again)
    graph.add_edge("write", "approve" if options["remember"] else END)
    graph.add_edge("approve", END)
    return graph.compile(checkpointer=saver)
