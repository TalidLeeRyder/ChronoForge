"""两种模型接口。默认练习只用 replay_q01，无网络请求。"""

import json

import httpx

from .config import ModelConfig, load_model_config

Q01 = "查 D 论文表 2，DLinear 在 ETTh1 多变量预测 96 步的 MSE 是多少？"


def replay_q01(messages: list[dict], tools: list[dict]) -> dict:
    """模拟模型的两次回复，第二次回复中的数值来自实际工具结果。"""
    if tools:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": "call_01",
                "type": "function",
                "function": {
                    "name": "search_papers",
                    "arguments": json.dumps({"paper_ids": ["D"], "query": "ETTh1 DLinear 96 MSE"}),
                },
            }],
        }

    result = messages[-1]
    if result.get("role") != "tool" or result.get("tool_call_id") != "call_01":
        raise ValueError("检查第二次请求中的工具消息及其 tool_call_id")
    rows = json.loads(result["content"])
    text = "当前证据不足。"
    if len(rows) == 1:
        row = rows[0]
        text = (
            f"{row['model']} 在 {row['dataset']} 上预测 {row['horizon']} 步的 MSE "
            f"是 {row['mse']}（{row['paper']} 论文第 {row['page']} 页，表 {row['table']}）。"
        )
    return {"role": "assistant", "content": text}


def live_chat(
    messages: list[dict], tools: list[dict], *, config: ModelConfig | None = None
) -> dict:
    """仅用于明确支持 Chat Completions 工具调用的服务。"""
    config = config or load_model_config()
    system = {
        "role": "system",
        "content": "先查指定论文，再依据工具返回的实验行回答。附页码和表号。无证据时说明缺失。",
    }
    payload = {"model": config.model, "messages": [system, *messages]}
    if tools:
        payload.update(tools=tools, tool_choice="required", parallel_tool_calls=False)
    response = httpx.post(
        f"{config.base_url}/chat/completions",
        headers={"Authorization": f"Bearer {config.api_key}"},
        json=payload,
        timeout=45,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]
