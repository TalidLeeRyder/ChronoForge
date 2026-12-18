"""先确认学习环境、论文样例和两个适配器本身工作正常。"""

import json

import httpx
from langgraph.graph import END, START, StateGraph

from chronoforge import config, models
from chronoforge.agent import search_tool_schema
from chronoforge.graph import ResearchState, initial_state
from chronoforge.papers import search_papers
from chronoforge.runtime import ToolSpec
from chronoforge.tracing import MemoryTrace, TraceEvent


def test_source_and_horizon_are_separate():
    rows = search_papers(["D"], "ETTh1 DLinear 720")
    assert [(r.page, r.table, r.horizon, r.mse) for r in rows] == [(5, 2, 720, 0.472)]
    assert search_papers(["P"], "ETTh1 DLinear 720") == []


def test_replay_reads_the_supplied_result():
    # 用人造数值确认模拟回复读了工具返回的数据。
    row = search_papers(["D"], "DLinear 96")[0].model_dump()
    row["mse"] = 0.123
    result = {"role": "tool", "tool_call_id": "call_01", "content": json.dumps([row])}
    assert "0.123" in models.replay_q01([result], [])["content"]


def test_live_adapter_without_network(monkeypatch, tmp_path):
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs["json"]))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"role": "assistant", "content": "收到"}}]},
        )

    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("OPENAI_MODEL_ID", raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid/v1/")
    monkeypatch.setenv("OPENAI_API_KEY", "offline-placeholder")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(httpx, "post", fake_post)
    messages = [{"role": "user", "content": models.Q01}]
    assert models.live_chat(messages, [{"type": "function"}])["content"] == "收到"
    models.live_chat(messages, [])
    assert requests[0][0] == "https://example.invalid/v1/chat/completions"
    assert requests[0][1]["model"] == "test-model"
    assert requests[0][1]["parallel_tool_calls"] is False
    assert "tools" not in requests[1][1]
    assert requests[1][1]["messages"][1:] == messages


def test_tool_spec_keeps_handler_private():
    schema = search_tool_schema()
    name = schema["function"]["name"]
    spec = ToolSpec(name, schema["function"]["description"], search_papers)
    assert spec.model_schema() == schema
    json.dumps(spec.model_schema())


def test_trace_buffers_are_independent():
    first, second = MemoryTrace(), MemoryTrace()
    event = TraceEvent("test", "c0", "demo", "started")
    first.emit(event)
    assert first.events == [event]
    assert second.events == []


def test_langgraph_appends_one_update_and_preserves_run_id():
    # 独立的单节点环境检查，不调用练习区的 build_graph 或任何模型。
    builder = StateGraph(ResearchState)
    reply = {"role": "assistant", "content": "收到"}
    builder.add_node("echo", lambda state: {"messages": [reply]})
    builder.add_edge(START, "echo")
    builder.add_edge("echo", END)
    state = initial_state("你好", "demo")
    result = builder.compile().invoke(state)
    assert result["run_id"] == "demo"
    assert result["messages"] == [{"role": "user", "content": "你好"}, reply]
