"""阶段五。先验图结构，再用同一问题对照两条执行路径。"""

import json
from copy import deepcopy
from unittest.mock import Mock

import pytest
from langgraph.graph import END, START

from chronoforge.agent import run_agent, search_tool_schema
from chronoforge.graph import build_graph, initial_state
from chronoforge.models import Q01, replay_q01
from chronoforge.runtime import ToolExecutor, ToolPolicy, ToolRegistry, ToolSpec, make_executor
from chronoforge.tracing import MemoryTrace, TraceEvent


class TestGraph:
    def test_wiring_without_running_nodes(self):
        complete = Mock()
        executor = Mock(spec=ToolExecutor)
        graph = build_graph(complete, executor, MemoryTrace())
        edges = {(edge.source, edge.target) for edge in graph.get_graph().edges}
        assert edges == {
            (START, "reason"), ("reason", "tools"), ("tools", "answer"), ("answer", END)
        }
        complete.assert_not_called()
        executor.execute.assert_not_called()

    @pytest.mark.parametrize("count", [0, 2])
    def test_rejects_bad_call_count_before_dispatch(self, count):
        reply = replay_q01([], [search_tool_schema()])
        reply["tool_calls"] *= count
        model = Mock(return_value=reply)
        executor = Mock(spec=ToolExecutor)
        executor.schemas.return_value = [search_tool_schema()]
        trace = MemoryTrace()
        graph = build_graph(model, executor, trace)
        with pytest.raises(ValueError):
            graph.invoke(initial_state(Q01, "r0"))
        assert model.call_count == 1
        executor.execute.assert_not_called()
        assert trace.events == []

    def test_matches_python_baseline_and_keeps_input_unchanged(self):
        inputs = []

        def record(messages, tools):
            inputs.append(deepcopy((messages, tools)))
            return replay_q01(messages, tools)

        trace = MemoryTrace()
        state = initial_state(Q01, "r1")
        graph = build_graph(record, make_executor({"D"}), trace)
        result = graph.invoke(state)
        assert state == initial_state(Q01, "r1")
        assert result["run_id"] == "r1"
        history = result["messages"]
        assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"]
        assert inputs == [(history[:1], [search_tool_schema()]), (history[:3], [])]
        baseline = run_agent(Q01, {"D"}, replay_q01)
        assert history[:2] == baseline[:2]
        assert json.loads(history[2]["content"]) == json.loads(baseline[2]["content"])
        assert history[3] == baseline[3]
        assert trace.events == [
            TraceEvent("r1", "call_01", "search_papers", "started"),
            TraceEvent("r1", "call_01", "search_papers", "succeeded"),
        ]

    def test_denied_call_stops_before_second_model_request(self):
        trace = MemoryTrace()
        model = Mock(side_effect=replay_q01)
        graph = build_graph(model, make_executor({"P"}), trace)
        with pytest.raises(PermissionError):
            graph.invoke(initial_state(Q01, "r2"))
        assert model.call_count == 1
        assert trace.events == [
            TraceEvent("r2", "call_01", "search_papers", "started"),
            TraceEvent("r2", "call_01", "search_papers", "denied", "PermissionError"),
        ]

    def test_injected_tool_and_empty_evidence(self):
        registry = ToolRegistry()
        handler = Mock(return_value=[])
        spec = ToolSpec("local", "另一种检索", handler)
        registry.register(spec)
        policy = ToolPolicy(frozenset({"local"}), frozenset({"P"}))
        trace = MemoryTrace()

        def model(messages, tools):
            if tools:
                assert tools == [spec.model_schema()]
                assert messages[0]["content"] == "查 P 论文的 48 步结果"
                return {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "c9",
                    "type": "function",
                    "function": {"name": "local", "arguments": '{"paper_ids":["P"],"query":"48"}'},
                }]}
            assert messages[-1]["tool_call_id"] == "c9"
            assert json.loads(messages[-1]["content"]) == []
            return {"role": "assistant", "content": "当前证据不足。"}

        graph = build_graph(model, ToolExecutor(registry, policy), trace)
        result = graph.invoke(initial_state("查 P 论文的 48 步结果", "r3"))
        assert result["messages"][-1]["content"] == "当前证据不足。"
        handler.assert_called_once_with(paper_ids=["P"], query="48")
        assert trace.events[-1] == TraceEvent("r3", "c9", "local", "succeeded")
