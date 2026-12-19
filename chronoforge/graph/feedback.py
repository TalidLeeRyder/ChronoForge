"""固定种子、按同序列非重叠预测起点配对，验证集时间块重采样。"""

import random
from collections import defaultdict
from statistics import mean


def feedback(control, candidate, truth, spec):
    if control.keys() != candidate.keys() or control.keys() != truth.keys():
        raise ValueError("不可比协议")
    groups = defaultdict(list)
    for k, y in truth.items():
        groups[k[0], k[2]].append(abs(control[k] - y) - abs(candidate[k] - y))
    pairs = [mean(v) for v in groups.values()]
    out = {
        "status": "inconclusive",
        "blocks": len(pairs),
        "interval": None,
        "threshold": spec["threshold"],
    }
    if not spec.get("reviewed") or len(pairs) < spec["min_blocks"]:
        return out
    rng = random.Random(42)
    # 将相邻起点合并成时间块，限制计算量
    series = defaultdict(list)
    for (sid, _), v in groups.items():
        series[sid].append(v)
    width = max(2, (len(pairs) + 511) // 512)
    blocks = [
        sum(v[i : i + width], [])
        for v in series.values()
        for i in range(0, len(v), width)
    ]
    out.update(blocks=len(blocks), width=width)
    if len(blocks) < spec["min_blocks"]:
        return out
    weights = [(sum(v), len(v)) for v in blocks]

    def sample():
        draw = rng.choices(weights, k=len(weights))
        return sum(s for s, _ in draw) / sum(n for _, n in draw)

    draws = sorted(sample() for _ in range(500))
    lo, hi = draws[12], draws[487]
    out["interval"] = [lo, hi]
    if lo > spec["threshold"]:
        out["status"] = "supported"
    elif hi <= 0:
        out["status"] = "refuted"
    return out
