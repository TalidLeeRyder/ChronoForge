"""Offline repair benchmark. Never feed clean validation labels to detectors."""

import random
from collections import defaultdict
from statistics import median

import numpy as np


def diagnose(groups):
    rows = sum(map(len, groups.values()))
    missing = violations = steps = peaks = 0
    stats = []
    for seq in groups.values():
        # The supervisor may tune a plan. Keep sealed values out of its observations.
        seq = seq[: int(0.8 * len(seq))]
        steps += len(seq)
        x = np.array([v for _, _, v in seq if v is not None], dtype=float)
        missing += len(seq) - len(x)
        if not len(x):
            continue
        diffs = np.diff(x)
        mid = median(x)
        mad = median(abs(x - mid))
        peaks += int(np.sum(abs(x - mid) > max(6 * mad, 1e-12)))
        violations += int(np.sum(diffs < 0))
        den = float(np.sum((x - x.mean()) ** 2))
        acf = [
            round(float(np.dot(x[:-k] - x.mean(), x[k:] - x.mean())) / den, 4)
            if den
            else None
            for k in range(1, min(len(x), 5))
        ]
        stats.append(
            dict(
                acf=acf,
                max_step=float(max(abs(diffs), default=0)),
                minimum=float(min(x)),
                maximum=float(max(x)),
            )
        )
    return dict(
        summary=f"{len(groups)} 条序列，原表 {rows} 行。前 80% 共 {steps} 行，缺失 {missing}，全局 MAD 可疑点 {peaks}，相邻有效点下降 {violations} 次。",
        series=stats[:3],
    )


def detect(x, kind, radius):
    values = np.array(x)
    if kind == "iqr":
        lo, hi = np.percentile(values, [25, 75])
        return (values < lo - 1.5 * (hi - lo)) | (values > hi + 1.5 * (hi - lo))
    if kind == "mad":
        mid = np.median(values)
        return abs(values - mid) > max(1e-12, 3 * 1.4826 * np.median(abs(values - mid)))
    flags = []
    for i, v in enumerate(x):
        local = x[max(0, i - radius) : i + radius + 1]
        mid = median(local)
        flags.append(
            abs(v - mid) > max(1e-12, 3 * 1.4826 * median(abs(a - mid) for a in local))
        )
    return flags


def restore(x, flags, method, radius, initial):
    good = [i for i, b in enumerate(flags) if not b]
    if not good:
        return [initial] * len(x)
    if method == "linear":
        return np.interp(range(len(x)), good, [x[i] for i in good]).tolist()
    result = []
    estimate = initial
    variance = 1
    for i, v in enumerate(x):
        variance += 0.1
        if not flags[i]:
            gain = variance / (variance + 1)
            estimate += gain * (v - estimate)
            variance *= 1 - gain
        elif method == "kalman":
            v = estimate
        else:
            nearby = [
                x[j]
                for j in range(max(0, i - radius), min(len(x), i + radius + 1))
                if not flags[j]
            ]
            v = median(nearby) if nearby else estimate
        result.append(v)
    return result


def benchmark(truth, train, spec):
    keys = defaultdict(list)
    for k in truth:
        keys[k[0]].append(k)
    raw, clean = {}, {}
    rng = random.Random(42)
    tp = fp = fn = 0
    for sid, batch in keys.items():
        training = [v for v in train[sid] if v is not None]
        scale = max(float(np.std(training)), abs(median(training)) * 0.01, 1e-6)
        positives = set(rng.sample(range(len(batch)), max(1, len(batch) // 10)))
        x = [
            truth[k] + (rng.choice([-1, 1]) * 8 * scale if i in positives else 0)
            for i, k in enumerate(batch)
        ]
        flags = detect(x, spec["method"], spec["window"])
        predicted = {i for i, f in enumerate(flags) if f}
        tp += len(predicted & positives)
        fp += len(predicted - positives)
        fn += len(positives - predicted)
        raw.update(zip(batch, x, strict=True))
        clean.update(
            zip(
                batch,
                restore(x, flags, spec["repair"], spec["window"], training[-1]),
                strict=True,
            )
        )
    stats = dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=tp / max(1, tp + fp),
        recall=tp / max(1, tp + fn),
        f1=2 * tp / max(1, 2 * tp + fp + fn),
    )
    return {"corrupted": raw, "repaired": clean}, stats


def constraint_report(groups, lower=None, upper=None, max_rate=None, period=0):
    """Use only adjacent valid pairs for rate checks. ISO intervals are in seconds."""
    if lower is not None and upper is not None and upper < lower:
        raise ValueError("范围倒置")
    below = above = fast = falling = 0
    decomposition = []
    for rows in groups.values():
        seq = rows[: int(0.8 * len(rows))]
        for i, (raw, t, v) in enumerate(seq):
            if v is None:
                continue
            below += int(lower is not None and v < lower)
            above += int(upper is not None and v > upper)
            if not i:
                continue
            _, last, y = seq[i - 1]
            if y is None or t <= last:
                continue
            interval = (t - last) / (1 if raw.lstrip("+-").isdigit() else 1_000_000)
            falling += int(v < y)
            fast += int(max_rate is not None and abs(v - y) > interval * max_rate)
        if (
            len(decomposition) >= 3
            or len(seq) < 10
            or any(v is None for _, _, v in seq)
        ):
            continue
        x = np.asarray([v for _, _, v in seq], dtype=float)
        if np.ptp(x) == 0:
            continue
        x = (x - np.mean(x)) / np.std(x)
        pacf = []
        for k in range(1, 5):
            samples = np.lib.stride_tricks.sliding_window_view(x, k + 1)
            coef = np.linalg.lstsq(
                np.column_stack([np.ones(len(samples)), samples[:, :-1]]),
                samples[:, -1],
                rcond=None,
            )[0]
            pacf.append(round(float(coef[1]), 4))
        entry = {
            "pacf": pacf,
            "half_mean_shift_sd": round(
                float(np.mean(x[len(x) // 2 :]) - np.mean(x[: len(x) // 2])), 4
            ),
        }
        if period >= 2 and len(x) >= period * 3:
            trend = np.convolve(
                np.pad(x, (period // 2, (period - 1) // 2), mode="edge"),
                np.ones(period) / period,
                mode="valid",
            )
            residual = x - trend
            cycle = np.array([residual[j::period].mean() for j in range(period)])
            entry["season_strength"] = round(
                float(
                    max(
                        0,
                        1
                        - np.var(residual - cycle[np.arange(len(x)) % period])
                        / max(1e-12, np.var(residual)),
                    )
                ),
                4,
            )
        decomposition.append(entry)
    return {
        "bounds": [lower, upper],
        "max_rate": max_rate,
        "period": period,
        "below": below,
        "above": above,
        "fast": fast,
        "decreases": falling,
        "series": decomposition,
    }
