import json
import sys
from hashlib import sha256
from pathlib import Path


def scoped(req, path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError()
    data = json.loads(raw)
    name = data["tool"]
    if name not in ("get_paper_chunks", "get_experiment_results"):
        raise ValueError()
    if req["method"] == "tools/list":
        return {
            "tools": [
                {
                    "name": name,
                    "description": "只读访问本轮授权的论文片段或实验记录",
                    "annotations": {"readOnlyHint": True},
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "minItems": 1,
                                "maxItems": 8,
                                "uniqueItems": True,
                            }
                        },
                        "required": ["ids"],
                        "additionalProperties": False,
                    },
                }
            ]
        }
    params = req["params"]
    args = params["arguments"]
    ids = args["ids"]
    if (
        req["method"] != "tools/call"
        or params["name"] != name
        or set(args) != {"ids"}
        or not isinstance(ids, list)
        or not 1 <= len(ids) <= 8
        or not all(isinstance(i, str) for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError()
    rows = [data["rows"][i] for i in ids]
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {"snapshot": digest, "rows": rows}, ensure_ascii=False
                ),
            }
        ]
    }


GUIDES = {
    "hampel": "局部中位数与 MAD 识别孤立尖峰。局部窗口居中，适用于离线清洗，连续污染会影响中位数。",
    "mad": "全局中位数绝对偏差适合稳定分布。趋势明显时需检查误报。",
    "iqr": "四分位距围栏对孤立异常较稳健。多峰分布下需分组检查。",
}


def respond(req):
    method = req["method"]
    if method == "initialize":
        return {
            "protocolVersion": req["params"]["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "methods", "version": "1"},
        }
    if len(sys.argv) == 3:
        return scoped(req, Path(sys.argv[1]), sys.argv[2])
    if method == "tools/list":
        return {
            "tools": [
                {
                    "name": "method_guide",
                    "description": "离线清洗方法限制",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "method": {"type": "string", "enum": list(GUIDES)}
                        },
                        "required": ["method"],
                    },
                }
            ]
        }
    if method == "tools/call" and req["params"]["name"] == "method_guide":
        return {
            "content": [
                {"type": "text", "text": GUIDES[req["params"]["arguments"]["method"]]}
            ]
        }
    raise ValueError()


if __name__ == "__main__":
    for line in sys.stdin:
        req = json.loads(line)
        if "id" not in req:
            continue
        try:
            body = {"result": respond(req)}
        except (ValueError, KeyError, TypeError, OSError):
            body = {"error": {"code": -32602, "message": "Invalid params"}}
        print(json.dumps({"jsonrpc": "2.0", "id": req["id"], **body}), flush=True)
