"""每个查询只处理已授权的片段。向量服务与重排器均可独立降级。"""

import math
import os
import re
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import RLock

import httpx

CPU = RLock()


def tokens(text):
    return re.findall(r"[a-z0-9]+(?:[./-][a-z0-9]+)*|[\u3400-\u9fff]", text.casefold())


def rewrite(text):
    terms = {
        "输入窗口": "look-back window",
        "移动平均核": "moving average kernel size",
        "附录": "implementation",
        "预测": "forecasting",
        "多变量": "multivariate",
        "异常检测": "anomaly detection",
        "缺失": "missing",
        "清洗": "cleaning",
        "方法": "method",
        "实验设置": "experimental settings",
        "表": "table",
    }
    for cn, en in terms.items():
        text = text.replace(cn, " " + en + " ")
    return " ".join(re.findall(r"[a-zA-Z0-9./-]+", text)) or text


def bm25(query, items):
    words = set(tokens(query))
    counts = [Counter(tokens(i["text"])) for i in items]
    df = Counter(t for c in counts for t in c.keys() & words)
    avg = sum(c.total() for c in counts) / max(1, len(items)) or 1

    def score(c):
        return sum(
            math.log(1 + (len(items) - df[t] + 0.5) / (df[t] + 0.5))
            * c[t]
            * 2.2
            / (c[t] + 1.2 * (0.25 + 0.75 * c.total() / avg))
            for t in words & c.keys()
        )

    ordered = sorted(
        ((score(c), i) for c, i in zip(counts, items)), key=lambda p: -p[0]
    )
    return [i for s, i in ordered if s > 0]


def fuse(lists, weights=None):
    scores = Counter()
    by_id = {}
    for group, w in zip(lists, weights or [1] * len(lists)):
        for rank, c in enumerate(group, 1):
            scores[c["id"]] += w / (60 + rank)
            by_id[c["id"]] = c
    return [
        by_id[k]
        for k in sorted(scores, key=lambda k: (-scores[k], by_id[k].get("page", 0), k))
    ]


def windows(ids, budget):
    if budget < 32:
        raise ValueError("查询过长")
    for i in range(0, len(ids), budget):
        yield ids[i : i + budget]


class Onnx:
    def __init__(self, path):
        import onnxruntime as rt
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.truncation = None
        self.tokenizer.padding = None
        self.tokenizer = self.tokenizer.compile()
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.model = rt.InferenceSession(
            str(path / "model.onnx"), opts, providers=["CPUExecutionProvider"]
        )

    def ids(self, text):
        return self.tokenizer.encode(text, add_special_tokens=False).ids

    def predict(self, batch):
        import numpy as np

        length = max(len(ids) for ids, _ in batch)
        data = np.zeros((len(batch), length), dtype=np.int64)
        mask = np.zeros_like(data)
        kinds = np.zeros_like(data)
        for i, (ids, boundary) in enumerate(batch):
            data[i, : len(ids)] = ids
            mask[i, : len(ids)] = 1
            if boundary:
                kinds[i, boundary : len(ids)] = 1
        feeds = {"input_ids": data, "attention_mask": mask, "token_type_ids": kinds}
        return self.model.run(
            None, {i.name: feeds[i.name] for i in self.model.get_inputs()}
        )[0], mask

    def score(self, query, items):
        q = [101] + self.ids(query) + [102]
        batch = []
        for i, item in enumerate(items):
            for span in windows(self.ids(item["text"]), 510 - len(q)):
                batch.append((i, (q + span + [102], len(q))))
                if len(batch) > 96:
                    raise ValueError("窗口过多")
        scores = [-math.inf] * len(items)
        for start in range(0, len(batch), 4):
            group = batch[start : start + 4]
            logits, _ = self.predict([row for _, row in group])
            for (i, _), v in zip(group, logits):
                scores[i] = max(scores[i], float(v[0]))
        return [
            item for _, item in sorted(zip(scores, items), key=lambda pair: -pair[0])
        ]

    def embed(self, texts):
        import numpy as np

        values = []
        for i in range(0, len(texts), 8):
            X, mask = self.predict(
                [([101] + self.ids(t)[:254] + [102], 0) for t in texts[i : i + 8]]
            )
            sums = (X * mask[:, :, None]).sum(1)
            values.extend(
                (
                    sums
                    / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-12)
                ).tolist()
            )
        return values


@lru_cache(maxsize=2)
def model(path):
    return Onnx(Path(path))


def vector_key(cloud=False):
    if cloud and os.getenv("CF_EMBED_URL") and os.getenv("CF_EMBED_MODEL"):
        return (
            "cloud:"
            + sha256(
                (os.environ["CF_EMBED_URL"] + os.environ["CF_EMBED_MODEL"]).encode()
            ).hexdigest()
        )
    if os.getenv("CF_EMBED_DIR"):
        return "local:" + os.environ["CF_EMBED_DIR"]
    return None


def embed(texts, key):
    if key.startswith("local:"):
        with CPU:
            return model(key[6:]).embed(texts)
    if key != vector_key(True):
        raise ValueError("索引版本不匹配")
    result = httpx.post(
        os.environ["CF_EMBED_URL"].rstrip("/") + "/embeddings",
        headers={"Authorization": "Bearer " + os.environ["CF_EMBED_KEY"]},
        json={"model": os.environ["CF_EMBED_MODEL"], "input": texts},
        timeout=25,
    )
    result.raise_for_status()
    return [
        x["embedding"] for x in sorted(result.json()["data"], key=lambda r: r["index"])
    ]


def endpoint(key):
    return (
        os.getenv("CF_QDRANT", "http://127.0.0.1:56333")
        + "/collections/cf_"
        + sha256(key.encode()).hexdigest()[:16]
    )


def index(blocks, key):
    if not key or not blocks:
        return
    url = endpoint(key)
    with httpx.Client(timeout=30, trust_env=False) as c:
        for start in range(0, len(blocks), 32):
            group = blocks[start : start + 32]
            vectors = embed([b["text"] for b in group], key)
            if start == 0 and c.get(url).status_code == 404:
                r = c.put(
                    url,
                    json={"vectors": {"size": len(vectors[0]), "distance": "Cosine"}},
                )
                if r.status_code != 409:
                    r.raise_for_status()
            points = [
                {
                    "id": b["id"],
                    "vector": v,
                    "payload": {"project": b["project"], "paper": b["paper"]},
                }
                for b, v in zip(group, vectors, strict=True)
            ]
            c.put(url + "/points?wait=true", json={"points": points}).raise_for_status()


def dense(query, items, key):
    by_id = {b["id"]: b for b in items}
    match = [
        {"key": field, "match": {"any": sorted({b[field] for b in items})}}
        for field in ["project", "paper"]
    ]
    r = httpx.post(
        endpoint(key) + "/points/query",
        trust_env=False,
        json={"query": embed([query], key)[0], "filter": {"must": match}, "limit": 40},
        timeout=10,
    )
    r.raise_for_status()
    ids = [str(row["id"]).replace("-", "") for row in r.json()["result"]["points"]]
    return [by_id[i] for i in ids if i in by_id]


def retrieve(question, items, key=None, strategy="balanced", limit=5):
    items = [b for b in items if b["kind"] != "bibliography"]
    query = rewrite(question)
    sparse = bm25(question + " " + query, items)[:40]
    warnings = []
    if strategy == "bm25" or not items:
        return sparse[:limit], warnings
    semantic = []
    if key:
        try:
            semantic = dense(query, items, key)
        except (httpx.HTTPError, KeyError, ValueError, OSError, RuntimeError):
            warnings.append("向量服务异常")
    if not semantic:
        warnings.append("未使用向量召回，使用 BM25")
    if strategy == "dense":
        return semantic[:limit], warnings
    ranked = fuse([sparse, semantic])[:40]
    if strategy == "balanced" and ranked:
        path = os.getenv("CF_RERANK_DIR", "artifacts/reranker")
        try:
            with CPU:
                reranked = model(path).score(query, ranked)
            ranked = fuse([ranked, reranked], [0.75, 0.25])
        except Exception:  # noqa: BLE001 — 独立隔离原生模型和分词器异常
            warnings.append("重排未启用或不可用，保留召回排序")
    return ranked[:limit], warnings
