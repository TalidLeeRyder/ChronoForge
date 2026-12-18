"""Day 1 参考实现。两次模型请求，中间执行一次论文检索。"""

import json
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .papers import search_papers


class SearchRequest(BaseModel):
    """模型提出的检索参数。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    paper_ids: list[Literal["D", "P"]] = Field(min_length=1)
    query: str = Field(min_length=1)


def search_tool_schema() -> dict:
    """把参数规则告诉模型。真正的 Python 函数留在本地。"""
    return {
        "type": "function",
        "function": {
            "name": "search_papers",
            "description": (
                "检索指定论文的 ETTh1 多变量实验行。D 是 DLinear 原论文，P 是 PatchTST 论文。"
                "query 只写空格分隔的关键词，如 ETTh1 DLinear 96 MSE。"
            ),
            "parameters": SearchRequest.model_json_schema(),
        },
    }


def execute_tool(call: dict, allowed_papers: set[str]) -> dict:
    """校验并执行一条工具调用，返回与请求 ID 对应的工具消息。"""
    function = call["function"]
    if function["name"] != "search_papers":
        raise ValueError(f"未知工具 {function['name']}")

    request = SearchRequest.model_validate_json(function["arguments"])

    # 论文 ID 合法，也可能超出本次任务的查阅范围。
    if not set(request.paper_ids).issubset(allowed_papers):
        raise PermissionError("请求中包含本次任务无权查阅的论文")

    rows = search_papers(request.paper_ids, request.query)
    return {
        "role": "tool",
        "tool_call_id": call["id"],
        "content": json.dumps([row.model_dump() for row in rows], ensure_ascii=False),
    }


# complete(messages, tools) 接收消息历史和工具列表，返回一条 assistant 消息。
Complete = Callable[[list[dict], list[dict]], dict]


def run_agent(question: str, allowed_papers: set[str], complete: Complete) -> list[dict]:
    """让模型先提出一次检索请求，再根据工具结果回答。"""
    user = {"role": "user", "content": question}
    assistant = complete([user], [search_tool_schema()])
    calls = assistant.get("tool_calls") or []
    if len(calls) != 1:
        raise ValueError("第一轮必须恰好调用一次工具")

    tool = execute_tool(calls[0], allowed_papers)

    # 保留 assistant 的完整调用记录，第二轮不再提供工具。
    history = [user, assistant, tool]
    answer = complete(history, [])
    return [*history, answer]
