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
    "检索": "overview|qdrant|uploaded_papers",
    "引用": "metric|private|grounding|papers_and_context",
    "工具与权限": "runtime|scope",
    "Agent": "graph|intent|followup|grounding",
    "记忆与上下文": "history|restart_approval|papers_and_context|lab_feedback",
    "独立评分": "ts_protocol|lab_feedback",
    "报告与反馈": "feedback",
    "隔离与恢复": "streams|restart|interrupted|isolation|account_limits|sse|outbox",
    "追踪与预算": "tracing|token|stream_limit|account_limits",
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
    (out / "scorecard.md").write_text("\n".join(lines) + "\n")
    print(len(tests), report["pytest_ms"], path)
    return run.returncode or int(any(t["status"] == "skipped" for t in tests))


if __name__ == "__main__":
    sys.exit(main())
