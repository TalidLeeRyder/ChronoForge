"""python -m evals.retrieval_eval [--reindex]。只在评分端加载答案。"""

import functools
import json
import operator
import statistics
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from chronoforge.literature import retrieve as r
from chronoforge.literature.evidence import validate
from chronoforge.literature.ingest import LAYOUTS, parse


def dataset(alias):
    data = Path(f"artifacts/lab/{alias}.pdf").read_bytes()
    assert LAYOUTS[sha256(data).hexdigest()][0] == alias
    _, blocks = parse(data)
    return [
        dict(
            **b,
            id=uuid5(NAMESPACE_URL, f"eval/{alias}/{i}").hex,
            project="offline-eval",
            paper=alias,
        )
        for i, b in enumerate(blocks)
        if b["kind"] != "bibliography"
    ]


def evaluate():
    bank = {a: dataset(a) for a in ["D", "P"]}
    key = r.vector_key()
    if "--reindex" in sys.argv:
        assert key and key.startswith("local:")
        for docs in bank.values():
            r.index(docs, key)
    cases = [
        json.loads(line) for line in Path("evals/cases.jsonl").read_text().splitlines()
    ]
    out = Path("artifacts/lab")
    report = {}
    for strategy in ("bm25", "dense", "rrf", "balanced"):
        results = []
        for case in cases[:10]:
            docs = functools.reduce(
                operator.iadd, (bank[a] for a in case["available"]), []
            )
            start = time.perf_counter()
            hits, warnings = r.retrieve(case["question"], docs, key, strategy)
            elapsed = (time.perf_counter() - start) * 1000
            expected = case["expected"]["facts"]
            wanted = {(f["paper"], f["page"]) for f in expected}
            actual = {(h["paper"], h["page"]) for h in hits}
            _, facts, _ = validate(
                case["question"],
                {a: [h for h in hits if h["paper"] == a] for a in case["available"]},
                case["papers"],
            )
            results.append(
                {
                    "id": case["id"],
                    "ms": elapsed,
                    "warnings": warnings,
                    "hits": [(h["paper"], h["page"], h["id"]) for h in hits],
                    "coverage": len(actual & wanted) / len(wanted),
                    "exact": all(
                        any(f.items() <= a.items() for a in facts) for f in expected
                    ),
                }
            )
        latency = sorted(t["ms"] for t in results)
        report[strategy] = {
            "coverage": statistics.mean(x["coverage"] for x in results),
            "exact": sum(x["exact"] for x in results),
            "p50": statistics.median(latency),
            "p95": latency[-1],
            "degraded": any(x["warnings"] for x in results),
        }
        print(strategy, report[strategy], flush=True)
        (out / (strategy + ".json")).write_text(
            json.dumps(results, ensure_ascii=False, indent=2)
        )
    (out / "report.json").write_text(json.dumps(report, indent=2))
    with (out / "answers.jsonl").open("w") as file:
        for case in cases:
            groups = {
                a: r.retrieve(case["question"], bank[a], key, limit=40)[0]
                for a in case["available"]
            }
            _, facts, missing = validate(case["question"], groups, case["papers"])
            print(
                json.dumps(
                    {
                        "id": case["id"],
                        "status": "partial" if missing else "complete",
                        "facts": facts,
                    }
                ),
                file=file,
            )


if __name__ == "__main__":
    evaluate()
