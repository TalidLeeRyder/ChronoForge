"""Run offline checks from repository root. Set CF_TEST_REDIS for real recovery tests."""

import hashlib
import json
import math
import platform
import re
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

out = Path("artifacts/checks")
out.mkdir(exist_ok=True, parents=True)
cases = out / "tests.xml"


def digest(files):
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(str(f).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


patterns = {
    "检索": "investigate|overview|qdrant|uploaded_papers",
    "引用": "audit|supervisor|metric|private|grounding|papers_and_context",
    "工具与权限": "gateway|mcp|runtime|scope",
    "Agent": "supervisor|autonomous|graph|intent|followup|grounding",
    "记忆与上下文": "memory|recall_proposal|history|restart_approval|papers_and_context|lab_feedback",
    "独立评分": "cleaning|ts_protocol|lab_feedback",
    "报告与反馈": "autonomous|feedback",
    "隔离与恢复": "cancel_live|streams|restart|interrupted|isolation|account_limits|sse|outbox",
    "追踪与预算": "gateway|tracing|token|stream_limit|account_limits",
}


def main():
    if "--rag" in sys.argv:
        subprocess.run(
            [sys.executable, "-m", "evals.retrieval_eval", "--reindex"], check=True
        )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--junitxml", str(cases)]
    )
    if run.returncode not in (0, 1):
        return run.returncode
    tests = []
    for x in ET.parse(cases).iter("testcase"):
        tests.append(
            dict(
                name=x.get("classname") + "." + x.get("name"),
                ms=float(x.get("time")) * 1000,
                status=next(
                    (
                        v
                        for v in ["failure", "error", "skipped"]
                        if x.find(v) is not None
                    ),
                    "pass",
                ),
            )
        )
    times = sorted(t["ms"] for t in tests if t["status"] != "skipped")
    groups = {}
    for name, pattern in patterns.items():
        group = [t for t in tests if re.search(pattern, t["name"])]
        groups[name] = dict(
            passed=sum(t["status"] == "pass" for t in group),
            cases=len(group),
            skipped=sum(t["status"] == "skipped" for t in group),
        )
    files = [Path("evals/cases.jsonl"), *Path("tests").rglob("test*.py")]
    if "--rag" in sys.argv:
        files.extend(Path("artifacts/lab") / f"{alias}.pdf" for alias in "DP")
    report = dict(
        version=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        source_hash=digest(Path("chronoforge").rglob("*.py")),
        corpus_hash=digest(files),
        python=platform.python_version(),
        command=sys.argv,
        model="offline fixtures",
        seed=42,
        paid_tokens=0,
        cost_usd=0,
        pytest_ms=dict(
            p50=statistics.median(times), p95=times[math.ceil(0.95 * len(times)) - 1]
        ),
        dimensions=groups,
        tests=tests,
    )
    if "--rag" in sys.argv:
        report["retrieval"] = json.loads(Path("artifacts/lab/report.json").read_text())
        report["weights_hash"] = digest(
            [
                f
                for d in ("embedder", "reranker")
                for f in Path("artifacts", d).rglob("*")
                if f.is_file()
            ]
        )
    if "--research" in sys.argv:
        subprocess.run([sys.executable, "-m", "evals.research_e2e"], check=True)
        report["research"] = json.loads((out / "research-e2e.json").read_text())
    if "--compare-profile" in sys.argv:
        subprocess.run([sys.executable, "-m", "evals.profile_compare"], check=True)
        report["profile"] = {
            split: json.loads((out / f"profile-{split}.json").read_text())
            for split in ("comparison", "holdout")
        }
    path = out / "scorecard.json"
    prior = json.loads(path.read_text())["dimensions"] if path.exists() else {}
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    lines = [
        "# 离线回归",
        "各维度允许重复覆盖同一个测试。延迟为单例测试耗时。未调用付费模型。",
        "",
        "|维度|通过/用例|跳过|上次通过|",
        "|---|---|---|---|",
    ]
    for k, v in groups.items():
        lines.append(
            f"|{k}|{v['passed']}/{v['cases']}|{v['skipped']}|{prior.get(k, {}).get('passed', '—')}|"
        )
    if "research" in report:
        lines.extend(["", "## 真实 PDF 取证（本地模式）", ""])
        for row in report["research"]:
            lines.append(f"- {row['question']}  {row['coverage']}，{row['seconds']} 秒")
    if "profile" in report:
        lines.extend(
            [
                "",
                "## 项目记忆与历史检索小样本对照",
                "",
                "仅比较文本召回，未评估完整 Agent。",
                "",
            ]
        )
        for split, rows in report["profile"].items():
            label = "新增题" if split == "holdout" else "调优题"
            for name in ("ChronoForge", "ResearchClaw"):
                lines.append(
                    f"- {label} {name} 首条 {sum(r[name] == 1 for r in rows)}/{len(rows)}，前四 {sum(bool(r[name]) for r in rows)}/{len(rows)}"
                )
    (out / "scorecard.md").write_text("\n".join(lines) + "\n")
    print(len(tests), report["pytest_ms"], path)
    return run.returncode or int(any(t["status"] == "skipped" for t in tests))


if __name__ == "__main__":
    sys.exit(main())
