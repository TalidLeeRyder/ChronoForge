import json

from ..graph.feedback import feedback
from ..storage.db import one
from ..storage.tables import datasets, experiments, hypotheses, plans, uid
from ..timeseries.protocol import (
    digest,
    freeze,
    imported,
    parse,
    predict,
    profile,
    score,
)


def create_plan(c, p, dataset, spec, parent=None, round=1):
    from ..storage.db import rows

    cleaning = spec.get("method", "forecast") != "forecast"
    prior = rows(c, plans, project=p, dataset=dataset)
    same = [
        v
        for v in prior
        if v["status"] != "rejected"
        and v["protocol"].get("method", "forecast") == spec.get("method", "forecast")
        and v["protocol"].get("repair", "median") == spec.get("repair", "median")
        and all(
            v["protocol"][k] == spec[k]
            for k in ("horizon", "window", "season", "truth_hash")
        )
    ]
    if same and parent:
        return None
    spec = {
        **spec,
        "review": {
            "data": "按时间、等间隔、已排除缺失目标",
            "evaluation": "两个方法共享起点与验证真值，测试段封存",
            "similar_plans": [x["id"] for x in same][:10],
        },
    }
    pid = uid()
    c.execute(
        plans.insert().values(
            id=pid,
            project=p,
            dataset=dataset,
            protocol=spec,
            status="proposed",
            round=round,
            parent=parent,
        )
    )
    c.execute(
        hypotheses.insert().values(
            plan=pid,
            project=p,
            statement=f"{spec['method']} + {spec['repair']}（窗口参数 {spec['window']}）相对未修复值降低 MAE 超过 {spec['threshold']}"
            if cleaning
            else f"窗口 {spec['window']} 的移动平均较 Repeat 降低验证 MAE 超过 {spec['threshold']}",
            status="pending",
        )
    )
    return pid


def process(db, t):
    from ..api.projects import save_memory

    p = t["project"]
    payload = t["payload"]
    with db.tx() as c:
        ds = one(c, datasets, project=p, id=payload["dataset"])
    groups = parse(db.read(ds["digest"]))
    if t["kind"] == "diagnose":
        result = profile(groups)

        def done(c):
            c.execute(datasets.update().filter_by(id=ds["id"]).values(profile=result))
            return {"dataset": ds["id"]}

        return done
    if t["kind"] not in ("score", "import"):
        raise ValueError("未知任务")
    with db.tx() as c:
        plan = one(
            c, plans, id=payload["plan"], project=p, dataset=ds["id"], status="approved"
        )
    spec = plan["protocol"]
    truth, train, _ = freeze(groups, spec)
    truth_rows = [[*k, v] for k, v in truth.items()]
    if digest(truth_rows) != spec["truth_hash"] or ds["digest"] != spec["dataset_hash"]:
        raise ValueError("冻结协议不匹配")
    external = t["kind"] == "import"
    cleaning = spec.get("method", "forecast") != "forecast"
    if cleaning:
        if external:
            raise ValueError("清洗协议禁止外部预测")
        from ..timeseries.cleaning import benchmark

        forecasts, detection = benchmark(truth, train, spec)
    else:
        forecasts = (
            {"external": imported(db.read(payload["digest"]), truth)}
            if external
            else predict(groups, truth, spec["window"])
        )
    eid = uid()
    records = {}
    for name, preds in forecasts.items():
        metrics, residuals = score(preds, truth, train, spec["season"])
        artifact = db.put(json.dumps(residuals, allow_nan=False).encode())
        records[name] = dict(
            metric_id=uid(),
            exp_id=eid,
            method=name,
            scorer="cf-1",
            truth_hash=spec["truth_hash"],
            predictions_hash=digest([[*k, preds[k]] for k in truth]),
            artifact=artifact,
            metrics=metrics,
            preview=residuals[:120],
            worst=sorted(residuals, key=lambda r: -abs(r[-2]))[:5],
        )
    report = (
        {"status": "external", "interval": None}
        if external
        else feedback(
            forecasts["corrupted" if cleaning else "repeat"],
            forecasts["repaired" if cleaning else "moving_average"],
            truth,
            spec,
        )
    )
    if cleaning:
        report["detection"] = detection
        report["failure_mode"] = (
            "漏报为主"
            if detection["fn"] > detection["fp"]
            else "误报为主"
            if detection["fp"]
            else "检查修复误差"
        )
    report["diagnostics"] = {
        name: {
            "worst_step": max(
                (k for k in r["metrics"] if k.startswith("step:")),
                key=lambda k: r["metrics"][k]["mae"],
            ),
            "worst_key": r["worst"][0][:5],
            "peak_count": r["metrics"].get("peak", {}).get("n", 0),
            "metric_id": r["metric_id"],
        }
        for name, r in records.items()
    }
    report["references"] = [
        {"metric_id": r["metric_id"], "exp_id": eid, "mae": r["metrics"]["all"]["mae"]}
        for r in records.values()
    ]

    def done(c):
        if not external:
            next_id = None
            new_window = spec["window"] + 1
            if cleaning and detection["fp"] > detection["fn"] and spec["window"] > 2:
                new_window = spec["window"] - 1
            if (
                report["status"] != "supported"
                and plan["round"] < spec["budget"]
                and (
                    not cleaning
                    or spec["method"] == "hampel"
                    or spec["repair"] == "median"
                )
                and new_window <= 128
                and all(
                    sum(x is not None for x in seq) >= new_window
                    for seq in train.values()
                )
            ):
                next_id = create_plan(
                    c,
                    p,
                    ds["id"],
                    {**spec, "window": new_window, "reviewed": False},
                    eid,
                    plan["round"] + 1,
                )
            report["next_plan"] = next_id
            report["stop"] = (
                None
                if next_id
                else (
                    "已支持"
                    if report["status"] == "supported"
                    else "预算耗尽"
                    if plan["round"] >= spec["budget"]
                    else "没有新的可行窗口"
                )
            )
            reason = {
                "supported": "区间下界超过阈值",
                "refuted": "区间上界不大于零",
                "inconclusive": "配对块不足或区间不足以得出结论",
            }[report["status"]]
            report["reason"] = reason
            c.execute(
                hypotheses.update()
                .filter_by(plan=plan["id"])
                .values(status=report["status"], evidence=report)
            )
            save_memory(
                c,
                p,
                t["owner"],
                "conclusion",
                f"清洗实验 {eid} · {spec['method']} + {spec['repair']} · {reason}"
                if cleaning
                else f"实验 {eid} · 窗口 {spec['window']} 对比 Repeat · {reason}",
                {"experiment": eid, "plan": plan["id"]},
            )
        c.execute(
            experiments.insert().values(
                id=eid,
                project=p,
                plan=plan["id"],
                task=t["id"],
                records=records,
                report=report,
            )
        )
        return {"experiment": eid}

    return done
