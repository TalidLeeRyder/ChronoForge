"""Tools receive scoped resources, never project IDs, paths, URLs or credentials from the model."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..api.papers import corpus
from ..literature.investigate import investigate
from ..runtime.mcp import guide, read_snapshot
from ..storage.db import one
from ..storage.tables import datasets, experiments, memories, papers, plans, projects


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Recall(Empty):
    query: str = Field(min_length=1, max_length=300)


class Suggest(Empty):
    kind: Literal["goal", "preference", "decision", "procedure"]
    quote: str = Field(min_length=4, max_length=300)


class Read(Empty):
    paper: int = Field(ge=1, le=8)
    query: str = Field("", max_length=240)
    page: int = Field(0, ge=0, le=5000)
    section: str = Field("", max_length=80)
    hypothesis: str = Field(
        "", max_length=300, description="仅用于扩展检索的假设性英文摘要，不能引用"
    )


class Constraints(Empty):
    lower: float | None = Field(None, allow_inf_nan=False)
    upper: float | None = Field(None, allow_inf_nan=False)
    max_rate: float | None = Field(None, ge=0, allow_inf_nan=False)
    period: int = Field(0, ge=0, le=365)


class Method(Empty):
    method: Literal["hampel", "iqr", "mad"] = "hampel"


class Draft(Method):
    window: int = Field(3, ge=2, le=24)
    repair: Literal["median", "linear", "kalman"] = "median"


TOOLS = {
    "search_memory": (
        Recall,
        "记忆",
        "检索本轮已授权的项目记忆，仅一次，优先提取研究目标和限制",
    ),
    "suggest_memory": (
        Suggest,
        "记忆",
        "提议保存当前用户明确表达的长期目标、偏好或决定。quote 必须逐字摘自当前用户问题，仅待确认",
    ),
    "read_paper": (Read, "文献", "按选文序号检索或回读指定页、章节，可补充英文检索词"),
    "constraints": (
        Constraints,
        "数据",
        "检查单调性、值域、单位时间变化率、PACF 和周期强度。仅在用户给出时指定阈值。",
    ),
    "inspect_dataset": (Empty, "数据", "检查当前数据集质量和时序约束"),
    "read_results": (Empty, "实验", "查阅当前数据集已完成实验与指标"),
    "method_guide": (Method, "假设", "通过本地 MCP 查阅检测方法局限"),
    "draft_plan": (Draft, "实验", "提出清洗对照参数，只有用户能提交和批准"),
    "finish": (Empty, "主管", "已取得依据，提交撰写"),
}


def schema(name):
    cls, role, desc = TOOLS[name]
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": cls.model_json_schema(),
        },
    }


def resources(db, run):
    opts = run["input"]
    p = run["project"]
    with db.tx() as c:
        project = one(c, projects, id=p, owner=run["owner"])
        if opts["live"] and not project["cloud"]:
            raise PermissionError()
        titles = [
            one(c, papers, project=p, id=k, status="published")["title"]
            for k in opts["scope"]
        ]
        profile = []
        for key, revision in opts.get("memory_revisions", {}).items():
            row = one(
                c,
                memories,
                project=p,
                id=key,
                owner=run["owner"],
                state="confirmed",
                revision=revision,
            )
            profile.append({"kind": row["kind"], "content": row["content"][:500]})
    return titles, profile


def execute(db, run, name, args):
    opts = run["input"]
    p = run["project"]
    if opts.get("auto_memory"):
        if name == "search_memory":
            from ..runtime.profile import search

            return search(db, run, args.query), []
        if name == "suggest_memory" and args.quote in opts["question"]:
            return {"proposal": args.model_dump()}, []
    if name == "read_paper":
        if args.paper > len(opts["scope"]):
            raise ValueError("选文越界")
        pid = opts["scope"][args.paper - 1]
        blocks, key = corpus(db, p, [pid])
        hits, warnings = investigate(
            blocks, key, opts["question"], **args.model_dump(exclude={"paper"})
        )
        result = {"paper": args.paper, "hits": len(hits), "warnings": warnings[:3]}
        if hits:
            chosen = {h["id"] for h in hits}
            eligible = [
                b
                for b in blocks
                if b["paper"] == pid
                and b["id"] in chosen
                and b.get("paper_evidence", True)
            ]
            # Use a fresh authorized DB read to prevent citing stale retrieval content.
            from ..storage.tables import chunks

            with db.tx() as c:
                one(c, papers, id=pid, project=p, status="published")
                fresh = [
                    dict(row)
                    for row in c.execute(
                        select(chunks)
                        .filter_by(paper=pid, project=p)
                        .where(chunks.c.id.in_(chosen))
                    ).mappings()
                ]
            if {r["id"]: r for r in fresh} != {r["id"]: r for r in eligible}:
                raise ValueError("原文版本已更改")
            hits, result["mcp"] = read_snapshot(
                "get_paper_chunks", fresh, [b["id"] for b in hits]
            )
        return result, hits
    if name == "method_guide":
        return {"method": args.method, "limitations": guide(args.method)}, []
    did = opts.get("dataset_id")
    if not did:
        raise ValueError("未选数据")
    with db.tx() as c:
        ds = one(c, datasets, id=did, project=p)
        if name == "constraints":
            from ..timeseries.cleaning import constraint_report
            from ..timeseries.protocol import parse

            return {
                "constraints": constraint_report(
                    parse(db.read(ds["digest"])), **args.model_dump()
                )
            }, []
        if name == "inspect_dataset":
            from ..timeseries.cleaning import diagnose
            from ..timeseries.protocol import parse

            return diagnose(parse(db.read(ds["digest"]))), []
        if name == "read_results":
            query = (
                select(experiments)
                .join(plans, plans.c.id == experiments.c.plan)
                .where(
                    plans.c.dataset == did,
                    plans.c.project == p,
                    experiments.c.project == p,
                )
                .order_by(experiments.c.created.desc())
                .limit(3)
            )
            records = [
                dict(
                    experiment=e["id"],
                    status=e["report"]["status"],
                    detection=e["report"].get("detection"),
                    references=e["report"]["references"],
                    diagnostics={
                        k: {
                            "worst_step": v["worst_step"],
                            "peak_count": v["peak_count"],
                        }
                        for k, v in e["report"].get("diagnostics", {}).items()
                    },
                )
                for e in c.execute(query).mappings()
            ]
        elif name == "draft_plan":
            if any(x["unordered"] or x["gaps"] for x in ds["profile"]):
                raise ValueError("需先修复时间轴")
            return {"draft": args.model_dump(), "requires_approval": True}, []
    if name == "read_results":
        if not records:
            return {"results": []}, []
        rows, trace = read_snapshot(
            "get_experiment_results", records, [r["experiment"] for r in records]
        )
        return {"results": rows, "mcp": trace}, []
    raise ValueError("工具不可用")
