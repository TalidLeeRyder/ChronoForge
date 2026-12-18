"""按 TestRequest → TestExecute → TestAgent 逐组运行。所有测试均离线。"""

import json
from copy import deepcopy
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from chronoforge import agent
from chronoforge.models import Q01, replay_q01


def make_call(papers, *, name="search_papers", query="ETTh1 DLinear 96 MSE"):
    """模拟 Chat Completions 返回的 tool_calls 数组中的一个元素。"""
    return {
        "id": "call_42",
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps({"paper_ids": papers, "query": query}),
        },
    }


class TestRequest:
    def test_keeps_both_ids(self):
        raw = make_call(["D", "P"])["function"]["arguments"]
        request = agent.SearchRequest.model_validate_json(raw)
        assert request.paper_ids == ["D", "P"]

    def test_rejects_empty_list(self):
        with pytest.raises(ValidationError):
            agent.SearchRequest(paper_ids=[], query="ETTh1")

    @pytest.mark.parametrize("papers", [["X"], ["D", "X"], "D"])
    def test_rejects_bad_ids(self, papers):
        with pytest.raises(ValidationError):
            agent.SearchRequest(paper_ids=papers, query="ETTh1")

    def test_trims_query_and_rejects_blank(self):
        request = agent.SearchRequest(paper_ids=["P"], query="  ETTh1 96  ")
        assert request.query == "ETTh1 96"
        with pytest.raises(ValidationError):
            agent.SearchRequest(paper_ids=["P"], query="  ")

    def test_rejects_extra_fields(self):
        with pytest.raises(ValidationError):
            agent.SearchRequest(paper_ids=["D"], query="96", debug=True)

    def test_tool_schema_describes_the_same_rules(self):
        schema = agent.search_tool_schema()["function"]["parameters"]
        ids = schema["properties"]["paper_ids"]
        assert ids.get("minItems") == 1
        assert set(ids["items"].get("enum", [])) == {"D", "P"}
        assert schema.get("additionalProperties") is False


class TestExecute:
    def test_matches_call_and_preserves_both_sources(self):
        call = make_call(["D", "P"])
        message = agent.execute_tool(call, {"D", "P"})
        assert message["role"] == "tool"
        assert message["tool_call_id"] == "call_42"
        assert isinstance(message["content"], str)
        rows = json.loads(message["content"])
        assert [(r["paper"], r["page"], r["table"]) for r in rows] == [("D", 5, 2), ("P", 7, 3)]
        assert all(r["model"] == "DLinear" and r["mse"] == 0.375 for r in rows)

    def test_no_match_is_an_empty_list(self):
        call = make_call(["D"], query="ETTh1 48")
        assert json.loads(agent.execute_tool(call, {"D"})["content"]) == []

    @pytest.mark.parametrize(
        "call,error",
        [
            (make_call([], query="ETTh1"), ValidationError),
            (make_call(["X"]), ValidationError),
            (make_call(["D"], name="other_tool"), ValueError),
            (make_call(["D", "P"]), PermissionError),
        ],
        ids=["empty", "unknown-paper", "unknown-tool", "outside-scope"],
    )
    def test_rejects_before_search(self, monkeypatch, call, error):
        search = Mock()
        monkeypatch.setattr(agent, "search_papers", search)
        with pytest.raises(error):
            agent.execute_tool(call, {"D"})
        search.assert_not_called()

    def test_invalid_json(self):
        call = make_call(["D"])
        call["function"]["arguments"] = '{"paper_ids":'
        with pytest.raises(ValidationError):
            agent.execute_tool(call, {"D"})


class TestAgent:
    def test_two_requests_four_messages(self):
        inputs = []

        def record(messages, tools):
            inputs.append(deepcopy((messages, tools)))
            return replay_q01(messages, tools)

        history = agent.run_agent(Q01, {"D"}, record)
        assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"]
        assert history[0]["content"] == Q01
        assert history[1]["tool_calls"][0]["id"] == history[2]["tool_call_id"]
        assert "0.375" in history[3]["content"]
        assert inputs == [(history[:1], [agent.search_tool_schema()]), (history[:3], [])]

    def test_forwards_scope_and_does_not_invent_an_answer(self):
        # 这里仅允许 P，模拟模型却申请查 D。应停止在第一次调用后。
        model = Mock(side_effect=replay_q01)
        with pytest.raises(PermissionError):
            agent.run_agent(Q01, {"P"}, model)
        assert model.call_count == 1

    @pytest.mark.parametrize("count", [0, 2])
    def test_requires_one_call_for_this_exercise(self, count):
        model = Mock(return_value={"role": "assistant", "tool_calls": [make_call(["D"])] * count})
        with pytest.raises(ValueError):
            agent.run_agent(Q01, {"D"}, model)
        assert model.call_count == 1
