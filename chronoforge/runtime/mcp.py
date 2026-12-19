"""One bounded SDK session per authorized snapshot. No model-supplied paths."""

import asyncio
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


def read_snapshot(name, rows, ids, timeout=8):
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    key = {"get_paper_chunks": "id", "get_experiment_results": "experiment"}[name]
    if not ids or len(ids) > 8 or len(set(ids)) != len(ids):
        raise ValueError("无效的取证范围")
    index = {row[key]: row for row in rows}
    raw = json.dumps(
        {"tool": name, "rows": index}, ensure_ascii=False, allow_nan=False
    ).encode()
    if len(raw) > 2_000_000:
        raise ValueError("取证快照过大")
    digest = sha256(raw).hexdigest()

    async def invoke(path):
        server = StdioServerParameters(
            command=sys.executable,
            args=[
                "-I",
                str(Path(__file__).with_name("method_server.py")),
                str(path),
                digest,
            ],
            cwd=str(path.parent),
            env={},
        )
        async with (
            asyncio.timeout(timeout),
            stdio_client(server) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            if name not in {t.name for t in tools.tools}:
                raise ValueError("缺少工具")
            response = await session.call_tool(name, {"ids": ids})
            if response.is_error:
                raise ValueError("范围外请求")
            return json.loads(response.content[0].text)

    with TemporaryDirectory() as d:
        path = Path(d) / "scope.json"
        path.write_bytes(raw)
        try:
            result = asyncio.run(invoke(path))
        except Exception as exc:
            raise ValueError("MCP 快照读取失败") from exc
    if result.get("snapshot") != digest or result.get("rows") != [
        index[i] for i in ids
    ]:
        raise ValueError("MCP 数据完整性校验失败")
    return result["rows"], {"tool": name, "snapshot": digest, "count": len(ids)}


def guide(method, timeout=4):
    if method not in ("hampel", "iqr", "mad"):
        raise ValueError("未知方法")
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "method_guide", "arguments": {"method": method}},
        },
    ]
    wire = "".join(json.dumps(dict(jsonrpc="2.0", **r)) + "\n" for r in requests)
    result = subprocess.run(
        [sys.executable, "-I", str(Path(__file__).with_name("method_server.py"))],
        input=wire,
        text=True,
        capture_output=True,
        env={},
        timeout=timeout,
        check=True,
    )
    replies = {
        r["id"]: r["result"] for r in map(json.loads, result.stdout.splitlines())
    }
    if (
        replies[1]["protocolVersion"] != "2025-03-26"
        or replies[2]["tools"][0]["name"] != "method_guide"
    ):
        raise ValueError("MCP 协议不匹配")
    return replies[3]["content"][0]["text"][:500]
