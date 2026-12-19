"""单一目标的等间隔长表。验证集使用不重叠滚动起点，最终测试段不参与调参。"""

import csv
import io
import json
import math
import statistics as stats
from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256

KEY = ("series_id", "target_col", "origin_ts", "target_ts", "horizon_step")


def digest(x):
    return sha256(json.dumps(x, sort_keys=True, allow_nan=False).encode()).hexdigest()


def csv_rows(data):
    rows = csv.DictReader(
        io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True
    )
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames):
        raise ValueError("空文件或重复列名")
    for i, row in enumerate(rows):
        if i >= 50000 or None in row or None in row.values():
            raise ValueError("最多 5 万行，列数须一致")
        yield row


def timestamp(s):
    try:
        return int(s)
    except ValueError:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000000)


def parse(data):
    groups = defaultdict(list)
    for row in csv_rows(data):
        if not {"time", "value"} <= row.keys():
            raise ValueError("CSV 必须有 time,value 两列，可加 series_id")
        sid = row.get("series_id", "main").strip()
        t = row["time"].strip()
        if not sid or sid[0] in "=+-@" or len(sid) > 60 or len(t) > 48:
            raise ValueError("序列 ID 或时间格式不正确")
        x = row["value"].strip()
        value = None if x.lower() in ("", "na", "null", "nan") else float(x)
        if value is not None and (not math.isfinite(value) or abs(value) > 1e50):
            raise ValueError("数据超出范围")
        groups[sid].append((t, timestamp(t), value))
    if not groups or len(groups) > 100:
        raise ValueError("需要 1 到 100 条序列")
    return dict(groups)


def profile(groups):
    report = []
    for sid, rows in groups.items():
        times = [r[1] for r in rows]
        diff = [b - a for a, b in zip(times, times[1:])]
        freq = stats.mode(diff) if diff else 0
        vals = [v for _, _, v in rows if v is not None]
        median = stats.median(vals) if vals else 0
        mad = stats.median([abs(v - median) for v in vals]) if vals else 0
        dirty = [
            i
            for i, (_, _, v) in enumerate(rows)
            if v is None or abs(v - median) > max(6 * mad, 1e-12)
        ]
        spans = []
        for i in dirty:
            if spans and i == spans[-1][1] + 1:
                spans[-1][1] = i
            else:
                spans.append([i, i])
        report.append(
            dict(
                series=sid,
                n=len(rows),
                missing=len(rows) - len(vals),
                peaks=len(dirty) - len(rows) + len(vals),
                duplicates=len(times) - len(set(times)),
                unordered=sum(d <= 0 for d in diff),
                freq=freq,
                gaps=sum(d != freq for d in diff),
                spans=spans[:50],
                sample=[
                    (t, v, i in set_dirty)
                    for set_dirty in [set(dirty)]
                    for i, (t, _, v) in enumerate(rows)
                    if i % max(1, len(rows) // 250) == 0
                ],
            )
        )
    return report


def baseline(train, horizon, window):
    clean = [x for x in train if x is not None]
    if len(clean) < window:
        raise ValueError("可用历史不足")
    return {
        "repeat": [clean[-1]] * horizon,
        "moving_average": [stats.mean(clean[-window:])] * horizon,
    }


def freeze(groups, spec):
    h = spec["horizon"]
    truth = {}
    cut = {}
    train = {}
    for item in profile(groups):
        sid = item["series"]
        rows = groups[sid]
        if item["unordered"] or item["gaps"]:
            raise ValueError("时间必须单调、无重复且等间隔，请先修正时间断层")
        left = int(0.6 * len(rows))
        right = int(0.8 * len(rows))
        cut[sid] = [left, right, len(rows)]
        train[sid] = [v for _, _, v in rows[:left]]
        if sum(x is not None for x in train[sid]) < spec["window"]:
            raise ValueError("训练集短于窗口")
        for start in range(left, right - h + 1, h):
            for step in range(1, h + 1):
                t, _, y = rows[start + step - 1]
                if y is not None:
                    truth[(sid, "value", rows[start - 1][0], t, step)] = y
    if not truth:
        raise ValueError("验证集没有可评分真值，请缩短预测步长或增加样本")
    return truth, train, cut


def predict(groups, truth, window):
    index = {
        (sid, t): i for sid, seq in groups.items() for i, (t, _, _) in enumerate(seq)
    }
    preds = {"repeat": {}, "moving_average": {}}
    for k in truth:
        sid, _, origin, _, step = k
        i = index[sid, origin]
        history = []
        while i >= 0 and len(history) < window:
            y = groups[sid][i][2]
            if y is not None:
                history.append(y)
            i -= 1
        for method, values in baseline(history[::-1], 1, window).items():
            preds[method][k] = values[0]
    return preds


def imported(data, truth):
    output = {}
    for r in csv_rows(data):
        if not set((*KEY, "y_pred")) <= r.keys():
            raise ValueError("预测文件缺列")
        k = tuple(r[a] for a in KEY[:-1]) + (int(r["horizon_step"]),)
        v = float(r["y_pred"])
        if k in output or k not in truth or not math.isfinite(v) or abs(v) > 1e50:
            raise ValueError("重复、错位或无效预测")
        output[k] = v
    if output.keys() != truth.keys():
        raise ValueError("预测键不完整")
    return output


def score(pred, truth, train, m=1):
    if not truth or pred.keys() != truth.keys():
        raise ValueError("预测与真值不对齐")
    scales = {}
    for sid, values in train.items():
        gaps = (
            [
                abs(b - a)
                for a, b in zip(values, values[m:])
                if a is not None and b is not None
            ]
            if m > 0
            else []
        )
        scales[sid] = stats.mean(gaps) if gaps else 0
    slices = defaultdict(list)
    residuals = []
    centers = {}
    for sid, values in train.items():
        v = [x for x in values if x is not None]
        mid = stats.median(v) if v else 0
        centers[sid] = (
            mid,
            max(stats.median([abs(x - mid) for x in v]) * 6, 1e-12) if v else 0,
        )
    for k, y in truth.items():
        v = pred[k]
        if not math.isfinite(v) or not math.isfinite(y):
            raise ValueError("非有限值")
        error = v - y
        sid = k[0]
        mid, cut = centers[sid]
        peak = abs(y - mid) > cut
        for label in [
            "all",
            "series:" + sid,
            "step:" + str(k[-1]),
            "peak" if peak else "normal",
        ]:
            slices[label].append((abs(error), scales[sid]))
        residuals.append([*k, y, v, error, peak])
    metrics = {}
    for label, items in slices.items():
        mse = stats.mean(e**2 for e, _ in items)
        scaled = [e / d for e, d in items if d]
        metrics[label] = dict(
            n=len(items),
            mae=stats.mean(e for e, _ in items),
            mse=mse,
            rmse=math.sqrt(mse),
            mase=stats.mean(scaled) if scaled else None,
            mase_n=len(scaled),
        )
    return metrics, residuals
