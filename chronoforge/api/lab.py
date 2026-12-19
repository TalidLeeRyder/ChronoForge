import csv
import io
import json
import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile
from pydantic import Field
from sqlalchemy import select

from ..experiments.durable import enqueue
from ..experiments.lab import create_plan
from ..storage.db import one, owned, rows
from ..storage.tables import datasets, experiments, hypotheses, plans, projects, uid
from ..timeseries.protocol import KEY, digest, freeze, parse
from .auth import Form, User

api = APIRouter()


def get_file(file):
    data = file.file.read(5 * 1024**2 + 1)
    if len(data) > 5 * 1024**2:
        raise HTTPException(413, "CSV 上限 5 MiB")
    if not data:
        raise HTTPException(422, "文件为空")
    return data


@api.post("/projects/{p}/datasets", status_code=202)
def upload(p: str, file: UploadFile, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        owned(c, projects, p, user)
        data = get_file(file)
        checksum = db.put(data)
        old = rows(c, datasets, project=p, digest=checksum)
        did = old[0]["id"] if old else uid()
        if not old:
            c.execute(
                datasets.insert().values(
                    project=p,
                    name=(file.filename or "data.csv")[:128],
                    digest=checksum,
                    id=did,
                )
            )
        return {
            "id": did,
            "task_id": enqueue(c, p, user, "diagnose", did, {"dataset": did}),
        }


@api.get("/projects/{p}/lab")
def listing(p: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        result = {}
        for table in (datasets, plans, hypotheses, experiments):
            result[table.name] = [
                dict(r)
                for r in c.execute(
                    select(table)
                    .filter_by(project=p)
                    .order_by(table.c.created.desc())
                    .limit(30)
                ).mappings()
            ]
        return {**result, "worker": bool(os.getenv("CF_REDIS_URL"))}


class Proposal(Form):
    method: Literal["forecast", "hampel", "mad", "iqr"] = "forecast"
    repair: Literal["linear", "median", "kalman"] = "median"
    horizon: int = Field(2, ge=1, le=96)
    window: int = Field(3, ge=2, le=128)
    season: int = Field(1, ge=1, le=365)
    threshold: float = Field(0, ge=0, le=1e12)
    min_blocks: int = Field(5, ge=3, le=500)
    budget: int = Field(2, ge=1, le=5)


@api.post("/datasets/{did}/plans")
def propose(did: str, body: Proposal, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        ds = owned(c, datasets, did, user)
        c.execute(select(datasets.c.id).filter_by(id=did).with_for_update()).first()
        if not ds["profile"]:
            raise HTTPException(409, "请先完成诊断")
        spec = body.model_dump()
        if spec["method"] != "forecast":
            spec["horizon"] = 1
        try:
            truth, _, cut = freeze(parse(db.read(ds["digest"])), spec)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        spec.update(
            dataset_hash=ds["digest"],
            truth_hash=digest([[*k, v] for k, v in truth.items()]),
            cut=cut,
            split="train 60% / validation 20% / sealed 20%",
            primary="paired MAE reduction",
            n=len(truth),
            protocol="v1 · UTC / integer · disjoint origins · observed targets · trailing observed mean · 500 block bootstrap 95% seed 42 · upper <= 0 refutes",
            reviewed=False,
        )
        if spec["method"] != "forecast":
            spec.update(
                protocol="clean-v1 · 每序列验证段有效观测随机注入 floor(10%)，至少一点，seed 42，幅度 ±8×max(训练标准差,训练中位数绝对值×1%,1e-6)。离线清洗允许使用验证段邻点，封存段不参与。连续有效观测按行排列。",
                primary="corrupted MAE minus repaired MAE",
            )
        prior = rows(c, plans, project=ds["project"], dataset=did)
        duplicate = next(
            (
                v
                for v in prior
                if all(
                    v["protocol"].get(
                        k, {"method": "forecast", "repair": "median"}.get(k)
                    )
                    == spec[k]
                    for k in body.model_dump()
                )
                and v["status"] != "rejected"
            ),
            None,
        )
        if duplicate:
            return {"id": duplicate["id"], "duplicate": True}
        return {"id": create_plan(c, ds["project"], did, spec)}


@api.post("/plans/{pid}/decision")
def decide(
    pid: str, decision: Literal["approve", "reject"], request: Request, user=User
):
    with request.app.state.db.tx() as c:
        c.execute(select(plans.c.id).filter_by(id=pid).with_for_update()).first()
        plan = owned(c, plans, pid, user)
        if plan["status"] != "proposed":
            raise HTTPException(409, "已处理")
        approved = decision == "approve"
        spec = plan["protocol"]
        ds = one(c, datasets, id=plan["dataset"], project=plan["project"])
        if (
            ds["digest"] != spec["dataset_hash"]
            or not spec["n"]
            or plan["round"] > spec["budget"]
        ):
            raise HTTPException(409, "协议审查未通过")
        if approved:
            truth, _, cut = freeze(parse(request.app.state.db.read(ds["digest"])), spec)
            if (
                cut != spec["cut"]
                or digest([[*k, v] for k, v in truth.items()]) != spec["truth_hash"]
            ):
                raise HTTPException(409, "数据或验证起点已改变")
        if approved and plan["parent"]:
            parent = one(c, experiments, id=plan["parent"], project=plan["project"])
            prev = one(c, plans, id=parent["plan"], project=plan["project"])["protocol"]
            if {k for k in prev if k != "review" and prev[k] != spec[k]} != {
                "window",
                "reviewed",
            }:
                raise HTTPException(409, "仅允许改变窗口")
        c.execute(
            plans.update()
            .filter_by(id=pid)
            .values(
                status="approved" if approved else "rejected",
                protocol={**spec, "reviewed": approved},
            )
        )
        if not approved:
            c.execute(hypotheses.update().filter_by(plan=pid).values(status="stopped"))
            return {"status": "rejected"}
        return {
            "task_id": enqueue(
                c,
                plan["project"],
                user,
                "score",
                pid,
                {"dataset": plan["dataset"], "plan": pid},
            )
        }


@api.get("/plans/{pid}/handoff")
def handoff(
    pid: str, request: Request, user=User, format: Literal["json", "csv", "md"] = "json"
):
    db = request.app.state.db
    with db.tx() as c:
        plan = owned(c, plans, pid, user)
        ds = one(c, datasets, id=plan["dataset"], project=plan["project"])
    cleaning = plan["protocol"].get("method", "forecast") != "forecast"
    if cleaning and format == "csv":
        raise HTTPException(409, "清洗实验不导入预测")
    if format == "csv":
        truth, _, _ = freeze(parse(db.read(ds["digest"])), plan["protocol"])
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow((*KEY, "y_pred"))
        for k in truth:
            w.writerow((*k, ""))
        return Response(out.getvalue(), media_type="text/csv")
    data = dict(
        plan=plan,
        columns=[*KEY, "y_pred"],
        instructions="使用冻结污染规则做离线修复，独立评分后核对误报和漏报。"
        if cleaning
        else "每个起点只能使用当时可见历史，输出原尺度预测；服务器独立核验真值。",
    )
    if format == "md":
        return Response(
            "# 预测交接协议\n\n"
            + data["instructions"]
            + "\n\n"
            + json.dumps(data, ensure_ascii=False, indent=2),
            media_type="text/markdown",
        )
    return data


@api.post("/plans/{pid}/upload-predictions", status_code=202)
def predictions(pid: str, file: UploadFile, request: Request, user=User):
    db = request.app.state.db
    with db.tx() as c:
        plan = owned(c, plans, pid, user)
        if plan["protocol"].get("method", "forecast") != "forecast":
            raise HTTPException(409, "清洗实验不导入预测")
        if plan["status"] != "approved":
            raise HTTPException(409, "需要审批")
        checksum = db.put(get_file(file))
        return {
            "task_id": enqueue(
                c,
                plan["project"],
                user,
                "import",
                pid + checksum,
                {"plan": pid, "dataset": plan["dataset"], "digest": checksum},
            )
        }


@api.get("/experiments/{eid}/results")
def result(eid: str, request: Request, user=User):
    with request.app.state.db.tx() as c:
        return owned(c, experiments, eid, user)


@api.get("/experiments/{eid}/residuals/{method}")
def residuals(eid: str, method: str, request: Request, user=User):
    r = result(eid, request, user)
    if method not in r["records"]:
        raise HTTPException(404)
    return Response(
        request.app.state.db.read(r["records"][method]["artifact"]),
        media_type="application/json",
    )


class Pair(Form):
    left: str
    right: str


@api.post("/projects/{p}/comparisons")
def compare(p: str, body: Pair, request: Request, user=User):
    with request.app.state.db.tx() as c:
        owned(c, projects, p, user)
        pair = [one(c, experiments, id=k, project=p) for k in (body.left, body.right)]
        if pair[0]["plan"] != pair[1]["plan"]:
            raise HTTPException(409, "incomparable_protocol")
        return [r["report"]["references"] for r in pair]
