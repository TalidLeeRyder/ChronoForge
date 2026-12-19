import asyncio
import subprocess

import pytest

from chronoforge.literature.investigate import audit, investigate
from chronoforge.runtime import gateway
from chronoforge.runtime.mcp import guide
from chronoforge.timeseries.cleaning import benchmark, constraint_report, diagnose
from chronoforge.timeseries.protocol import freeze


@pytest.mark.parametrize("method", ["mad", "iqr", "hampel"])
@pytest.mark.parametrize("repair", ["linear", "median", "kalman"])
def test_cleaning(method, repair):
    data = {"a": [(str(i), i, 1.0) for i in range(240)]}
    spec = dict(method=method, repair=repair, window=3, horizon=1)
    truth, train, _ = freeze(data, spec)
    preds, metrics = benchmark(truth, train, spec)
    assert metrics["tp"] == 4 and metrics["f1"] == 1
    assert preds["repaired"] == truth and preds["corrupted"] != truth
    summary = diagnose(data)
    data["a"][-1] = ("239", 239, 1e20)
    assert summary == diagnose(data)
    new, history, _ = freeze(data, spec)
    assert benchmark(new, history, spec) == (preds, metrics)


def test_cleaning_constraints():
    groups = {"a": [(str(i), i, float(i % 4)) for i in range(100)]}
    r = constraint_report(groups, 0, 2, 1, 4)
    assert r["above"] == 20 and r["fast"] == r["decreases"] == 19
    assert r["series"][0]["season_strength"] > 0.8
    with pytest.raises(ValueError):
        constraint_report(groups, 4, 2)


def test_audit_investigate():
    docs = [
        dict(id="1", paper="a", kind="text", page=1, text="Actual quote from a paper."),
        dict(id="2", paper="a", kind="bibliography", page=2, text="reference"),
    ]
    assert not investigate(docs, None, "summary", page=2)[0]
    assert investigate(docs, None, "overview", page=1)[0] == docs[:1]
    good = dict(source=1, claim="已核对", quote="Actual quote")
    assert not audit([good], docs, ["a"])[1]
    for bad in [
        dict(source=2),
        dict(source=77),
        dict(quote="bogus quote"),
        dict(claim="伪造 [2]"),
    ]:
        assert audit([{**good, **bad}], docs[:1], ["a"])[1]
    assert audit([good], docs, ["a", "b"])[1]


def test_mcp_timeout():
    assert "MAD" in guide("hampel")
    with pytest.raises(ValueError):
        guide("exec")
    with pytest.raises(subprocess.TimeoutExpired):
        guide("mad", timeout=0.000001)


def test_gateway_breaker(monkeypatch):
    for _ in range(3):
        with pytest.raises(TimeoutError), gateway.capacity("down"):
            raise TimeoutError()
    with pytest.raises(gateway.Unavailable), gateway.capacity("down"):
        pass
    monkeypatch.setitem(gateway.until, "down", 0)
    with gateway.capacity("down"):
        pass
    assert not gateway.failures["down"]


def test_gateway_usage(monkeypatch):
    from chronoforge.config import ModelConfig

    class Adapter:
        config = ModelConfig("base", "private", "https://example.invalid")

        async def astream(self, *a, **k):
            yield "text", "ok"
            yield "usage", dict(prompt_tokens=10, completion_tokens=10, total_tokens=20)

    trace = []
    monkeypatch.setattr(gateway, "ModelAdapter", Adapter)
    monkeypatch.setenv("CF_WRITER_MODEL", "writer")
    monkeypatch.setenv("CF_PROMPT_USD_PER_MILLION", "1")
    monkeypatch.setenv("CF_COMPLETION_USD_PER_MILLION", "2")
    assert asyncio.run(gateway.invoke("writer", [], lambda k, v: trace.append(v))) == (
        "ok",
        [],
    )
    assert trace[-1]["model"] == "writer" and trace[-1]["cost_usd"] == 0.00003
    assert "private" not in str(trace)


def test_planner_auto_tool_compatibility(monkeypatch):
    import json

    import httpx

    from chronoforge.config import ModelConfig
    from chronoforge.models_stream import ModelAdapter

    def respond(request):
        body = json.loads(request.content)
        assert body["tool_choice"] == "auto" and "parallel_tool_calls" not in body
        assert body["enable_thinking"] is False
        assert body["tools"][0]["function"]["name"] == "finish"
        call = dict(index=0, id="1", function=dict(name="finish", arguments="{}"))
        event = json.dumps(dict(choices=[dict(delta=dict(tool_calls=[call]))]))
        return httpx.Response(200, text=f"data: {event}\n\ndata: [DONE]\n\n")

    adapter = ModelAdapter(
        ModelConfig("Qwen/Qwen3.8-27B", "placeholder", "https://example.invalid"),
        httpx.MockTransport(respond),
    )
    monkeypatch.setattr(gateway, "ModelAdapter", lambda: adapter)
    _, calls = asyncio.run(
        gateway.invoke(
            "planner",
            [],
            lambda *_: None,
            [dict(type="function", function=dict(name="finish"))],
        )
    )
    assert calls[0]["function"]["name"] == "finish"


def test_mcp_scope_and_tamper(tmp_path):
    from chronoforge.runtime.mcp import read_snapshot
    from chronoforge.runtime.method_server import scoped

    rows = [{"id": "a", "text": "authorized"}]
    assert read_snapshot("get_paper_chunks", rows, ["a"])[0] == rows
    with pytest.raises(ValueError):
        read_snapshot("get_paper_chunks", rows, ["other"])
    f = tmp_path / "scope"
    f.write_text("{}")
    with pytest.raises(ValueError):
        scoped({"method": "tools/list"}, f, "old")


def test_graph_dependencies():
    from chronoforge.graph.schedule import schedule
    from chronoforge.graph.supervisor import intent

    tasks = [intent("draft_plan", method="iqr")]
    agenda = [
        intent("constraints", period=7),
        intent("read_paper", paper=1),
        intent("read_results"),
    ]
    ordered = schedule(tasks, agenda, set())
    names = [x["name"] for x in ordered]
    assert (
        names.index("inspect_dataset")
        < names.index("constraints")
        < names.index("draft_plan")
    )
    assert (
        names[-1] == "draft_plan" and "method_guide" in names and "read_paper" in names
    )
    assert not any(
        x["name"] == "inspect_dataset"
        for x in schedule(tasks, agenda, {("inspect_dataset", None)})
    )


def test_memory_semantics(monkeypatch):
    from chronoforge.runtime import profile

    monkeypatch.setenv("CF_EMBED_DIR", "mock")
    monkeypatch.setenv("CF_EMBED_URL", "https://invalid.local")

    def vectors(texts, key):
        assert key == "local:mock"
        return [[1, 0], [0, 1], [1, 0]]

    monkeypatch.setattr(profile, "embed", vectors)
    rows = [
        dict(id=str(i), kind="goal", revision=1, content=t)
        for i, t in enumerate(["stock", "outlier"])
    ]
    hits, mode = profile.rank("检测离群值", rows)
    assert mode == "hybrid" and hits[0]["text"] == "outlier"
    monkeypatch.setattr(profile, "embed", lambda *_: 1 / 0)
    hits, mode = profile.rank("stock", rows)
    assert mode == "bm25-fallback" and hits[0]["text"] == "stock"
