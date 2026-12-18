"""阶段三。先单测注册与权限，再把它们接进执行器。"""

import json
from unittest.mock import Mock, create_autospec

import pytest
from pydantic import ValidationError

from chronoforge.agent import SearchRequest, search_tool_schema
from chronoforge.papers import search_papers
from chronoforge.runtime import ToolExecutor, ToolPolicy, ToolRegistry, ToolSpec, make_executor


def make_call(name="search_papers", **fields):
    args = {"paper_ids": ["D"], "query": "ETTh1 DLinear 96", **fields}
    return {
        "id": "call_73",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


class TestRegistry:
    def test_registered_object_is_retrievable(self):
        registry = ToolRegistry()
        spec = ToolSpec("local", "本地检索", search_papers)
        registry.register(spec)
        assert registry.get("local") is spec
        with pytest.raises(ValueError):
            registry.get("unknown")

    def test_duplicate_does_not_replace_original(self):
        registry = ToolRegistry()
        first = ToolSpec("local", "本地检索", search_papers)
        registry.register(first)
        with pytest.raises(ValueError):
            registry.register(ToolSpec("local", "同名工具", Mock()))
        assert registry.get("local") is first

    def test_visibility_is_sorted_and_scoped(self):
        registry = ToolRegistry()
        for name in ["z", "hidden", "a"]:
            registry.register(ToolSpec(name, "检索", search_papers))
        visible = registry.visible(frozenset({"a", "missing", "z"}))
        assert [spec.name for spec in visible] == ["a", "z"]
        assert registry.visible(frozenset()) == []


class TestPolicy:
    def test_all_requested_papers_are_in_scope(self):
        policy = ToolPolicy(frozenset({"local"}), frozenset({"D", "P"}))
        for papers in [["P"], ["P", "D"]]:
            request = SearchRequest(paper_ids=papers, query="96")
            assert policy.authorize("local", request) is None

    @pytest.mark.parametrize(
        "name,papers,scope",
        [("other", ["D"], {"D"}), ("local", ["P", "D"], {"D"}), ("local", ["D"], set())],
        ids=["tool", "mixed-papers", "empty-scope"],
    )
    def test_refuses_the_whole_call(self, name, papers, scope):
        policy = ToolPolicy(frozenset({"local"}), frozenset(scope))
        with pytest.raises(PermissionError):
            policy.authorize(name, SearchRequest(paper_ids=papers, query="96"))


class TestExecutor:
    def test_default_executor_preserves_sources_and_id(self):
        executor = make_executor({"D", "P"})
        assert executor.schemas() == [search_tool_schema()]
        message = executor.execute(make_call(paper_ids=["D", "P"]))
        assert message["role"] == "tool"
        assert message["tool_call_id"] == "call_73"
        rows = json.loads(message["content"])
        assert rows == [r.model_dump() for r in search_papers(["D", "P"], "DLinear 96")]

    def test_uses_registered_model_and_handler(self):
        class LimitedSearch(SearchRequest):
            limit: int

        handler = Mock(return_value=[])
        registry = ToolRegistry()
        registry.register(ToolSpec("limited", "限制条数", handler, LimitedSearch))
        executor = ToolExecutor(registry, ToolPolicy(frozenset({"limited"}), frozenset({"P"})))
        with pytest.raises(ValidationError):
            executor.execute(make_call("limited", paper_ids=["P"]))
        handler.assert_not_called()
        call = make_call("limited", paper_ids=["P"], query="  ETTh1 48  ", limit=2)
        assert json.loads(executor.execute(call)["content"]) == []
        handler.assert_called_once_with(paper_ids=["P"], query="ETTh1 48", limit=2)

    @pytest.mark.parametrize(
        "call,error",
        [
            (make_call("unknown"), ValueError),
            (make_call("hidden"), PermissionError),
            (make_call(paper_ids=["P", "D"]), PermissionError),
            (make_call(paper_ids=["X"]), ValidationError),
            (make_call(allowed_papers=["P"]), ValidationError),
        ],
        ids=["unknown", "hidden", "mixed-papers", "bad-id", "forged-scope"],
    )
    def test_rejection_precedes_dispatch(self, call, error):
        handler = Mock(return_value=[])
        registry = ToolRegistry()
        for name in ["search_papers", "hidden"]:
            registry.register(ToolSpec(name, "检索", handler))
        policy = ToolPolicy(frozenset({"search_papers"}), frozenset({"D"}))
        executor = ToolExecutor(registry, policy)
        with pytest.raises(error):
            executor.execute(call)
        handler.assert_not_called()

    def test_executor_obeys_injected_policy_even_for_a_visible_tool(self):
        executor = make_executor({"D"})
        policy = create_autospec(ToolPolicy, instance=True)
        policy.allowed_tools = frozenset({"search_papers"})
        policy.authorize.side_effect = PermissionError("任务已撤销")
        executor.policy = policy
        with pytest.raises(PermissionError):
            executor.execute(make_call())
        policy.authorize.assert_called_once_with(
            "search_papers", SearchRequest(paper_ids=["D"], query="ETTh1 DLinear 96")
        )
