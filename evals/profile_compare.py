"""Shared retrieval probe only. No model generation or upstream services."""

import json
import runpy
from pathlib import Path

from chronoforge.runtime.profile import rank

CASES = [
    ("异常检测用 Hampel，窗口 7。", "异常检测的窗口取多少"),
    ("验证集的污染率固定为 10%。", "验证阶段注入多少污染"),
    ("训练时只能使用 CPU，禁止依赖显卡。", "训练硬件有什么限制"),
    ("监测传感器漂移时应先排查温度变化。", "传感器漂移先查什么"),
    ("这次研究的目标是保证累计电表的单调性。", "累计电表要遵守哪个约束"),
    ("数据集 ETTh1 的采样间隔为一小时。", "ETTh1 的采样频率"),
    ("使用 Kalman 滤波器修复缺失点。", "如何修复缺失点"),
    ("星期周期为七天，先消除周末效应。", "周末效应对应多长周期"),
    ("滚动窗口不能查看未来的测试段。", "怎么防止时间泄漏"),
    ("修订报告必须附带每项指标对应的页码。", "报告怎么注明引用位置"),
    ("结果按 MAE 排序，另外保留误报数。", "比较实验结果的排序指标"),
    ("Reject interpolation across long gaps.", "How to handle long gaps?"),
    ("Keep the raw CSV immutable.", "Can I overwrite the original file?"),
    (
        "Use a block bootstrap for confidence intervals.",
        "Which uncertainty estimation method?",
    ),
    (
        "Prioritize precision when false alarms are expensive.",
        "Which score matters for false alarms?",
    ),
    ("Forecast horizon is ninety-six steps.", "How far ahead should we predict?"),
]


HOLDOUT = [
    ("这轮实验按设备编号分组再切训练集。", "不同传感器的数据如何划分训练样本？"),
    ("对照组使用上一时刻读数作为预测值。", "基线模型怎么预测？"),
    ("重采样到十五分钟粒度。", "重采样间隔是多长？"),
    ("论文图必须输出矢量 SVG。", "插图应该保存成什么格式？"),
    ("风速的上界取 60 米每秒。", "风速超过多少需要报警？"),
    ("先把时间戳统一转换成 UTC。", "数据清洗时如何处理时区？"),
    ("连续三个点偏离才判为漂移。", "漂移判定最少几个时间点？"),
    ("每次回测前先冻结标准化参数。", "回测怎样避免归一化参数变化？"),
    ("特征中不纳入节假日标签。", "哪些日历因素被排除了？"),
    ("低电量设备的观测应标记为不可靠。", "电池状态会怎样影响数据可信度？"),
    ("Adopt the median across five seeds.", "How are repeated runs aggregated?"),
    (
        "Ignore readings during scheduled maintenance.",
        "Are maintenance periods evaluated?",
    ),
    (
        "Impute missing temperatures using nearby stations.",
        "How do we reconstruct gaps in temperature?",
    ),
    (
        "The alert budget is two notifications per day.",
        "How many daily alerts are allowed?",
    ),
    ("Provide error bars for every ablation.", "What should accompany ablation plots?"),
    (
        "Remove exact duplicate timestamps before resampling.",
        "When should we deduplicate timestamps?",
    ),
    (
        "Store the validation split under a separate checksum.",
        "How is validation set integrity checked?",
    ),
    (
        "Use Spearman correlation for ranking stability.",
        "Which correlation measure is preferred?",
    ),
    (
        "Do not apply smoothing to reference labels.",
        "What is the policy on smoothing ground truth?",
    ),
    (
        "Record peak resident memory for each benchmark.",
        "Which RAM metric do we track?",
    ),
]


def compare(cases, split):
    reference = Path("../ResearchClaw/src/researchclaw/harness/history_retrieval.py")
    retrieve = runpy.run_path(str(reference))["retrieve_history"]
    rows = [
        dict(id=str(i), kind="decision", revision=1, role="user", content=v)
        for i, (v, _) in enumerate(cases)
    ]
    report = []
    for i, (_, query) in enumerate(cases):
        ours, mode = rank(query, rows)
        theirs = retrieve(rows, query, limit=4)

        def position(ids):
            return ids.index(str(i)) + 1 if str(i) in ids else None

        report.append(
            {
                "query": query,
                "mode": mode,
                "ChronoForge": position([r["id"] for r in ours]),
                "ResearchClaw": position([r["source_message"] for r in theirs]),
            }
        )
    out = Path(f"artifacts/checks/profile-{split}.json")
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    for name in ("ChronoForge", "ResearchClaw"):
        print(
            name,
            "top1",
            sum(r[name] == 1 for r in report),
            "top4",
            sum(bool(r[name]) for r in report),
            "total",
            len(report),
            report[0]["mode"],
        )


if __name__ == "__main__":
    compare(CASES, "comparison")
    compare(HOLDOUT, "holdout")
