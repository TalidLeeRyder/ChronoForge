"""Day 1 · 阶段三。先让一种输入契约支持多个可替换的论文检索实现。"""

import json
from collections.abc import Callable
from dataclasses import dataclass

from ..agent import SearchRequest, search_tool_schema
from ..papers import Evidence, search_papers


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., list[Evidence]]
    request_model: type[SearchRequest] = SearchRequest

    def model_schema(self) -> dict:
        """给模型的公开说明。handler 只在本地使用。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.request_model.model_json_schema(),
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """同名工具不能覆盖先前的实现。"""
        if spec.name in self._tools:
            raise ValueError("工具名重复")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        """按名称取出工具。未注册时抛出 ValueError。"""
        if name not in self._tools:
            raise ValueError("未知工具")
        return self._tools[name]

    def visible(self, allowed_tools: frozenset[str]) -> list[ToolSpec]:
        """只列出已注册且本轮允许的工具，按名称排序。"""
        return [self._tools[k] for k in sorted(self._tools.keys() & allowed_tools)]


@dataclass(frozen=True)
class ToolPolicy:
    allowed_tools: frozenset[str]
    allowed_papers: frozenset[str]

    def authorize(self, name: str, request: SearchRequest) -> None:
        """允许时正常返回。工具或任意论文越权时抛出 PermissionError。"""
        if name not in self.allowed_tools or not self.allowed_papers.issuperset(
            request.paper_ids
        ):
            raise PermissionError("工具或论文超出授权")


@dataclass
class ToolExecutor:
    registry: ToolRegistry
    policy: ToolPolicy

    def schemas(self) -> list[dict]:
        return [
            spec.model_schema()
            for spec in self.registry.visible(self.policy.allowed_tools)
        ]

    def execute(self, call: dict) -> dict:
        """按注册信息执行一条调用，沿用第一阶段的工具消息与异常约定。"""
        # handler 用关键字参数接收校验后的字段。不要写死函数名或读取全局权限。
        function = call["function"]
        spec = self.registry.get(function["name"])
        request = spec.request_model.model_validate_json(function["arguments"])
        self.policy.authorize(spec.name, request)
        rows = spec.handler(**request.model_dump())
        return {
            "role": "tool",
            "tool_call_id": call["id"],
            "content": json.dumps(
                [row.model_dump() for row in rows], ensure_ascii=False
            ),
        }


def make_executor(allowed_papers: set[str]) -> ToolExecutor:
    """为一次研究任务装配默认依赖。测试也可以自行提供不同的检索实现。"""
    function = search_tool_schema()["function"]
    spec = ToolSpec(function["name"], function["description"], search_papers)
    registry = ToolRegistry()
    registry.register(spec)
    policy = ToolPolicy(frozenset({spec.name}), frozenset(allowed_papers))
    return ToolExecutor(registry, policy)
