"""只在收到完整结束标记后公开工具调用，永不自动重发模型请求。"""

import json
from urllib.parse import urlsplit

import httpx

from .config import load_model_config

GENERATION_TIMEOUT_SECONDS = 300
CHAT_OUTPUT_TOKENS = 2048
PAPER_OUTPUT_TOKENS = 8192


class OutputLimitError(ValueError):
    """模型达到输出上限，已收到的正文可预览，工具调用不可执行。"""


class ModelRequestError(Exception):
    def __init__(self, status, expired=False):
        self.status = status
        self.hint = {
            401: "在线模型 API 密钥已过期，请更新 .env 的 OPENAI_API_KEY。"
            if expired
            else "在线模型认证失败，请检查 .env 的 OPENAI_API_KEY。",
            403: "当前账号无权使用此模型，请检查模型权限。",
            404: "请检查 OPENAI_BASE_URL 和 OPENAI_MODEL_ID，模型或接口不存在。",
            429: "在线模型限流或额度不足，请检查额度或稍后再试。",
            400: "在线模型拒绝了请求，请检查模型对聊天接口和请求参数的支持。",
        }.get(status, "在线模型请求失败，请检查服务状态。")
        super().__init__(self.hint)


class ModelAdapter:
    def __init__(self, config=None, transport=None):
        self.config = config or load_model_config()
        self.transport = transport

    async def astream(
        self,
        messages,
        tools=(),
        max_tokens=CHAT_OUTPUT_TOKENS,
        *,
        read_timeout=GENERATION_TIMEOUT_SECONDS,
        tool_choice="required",
        disable_thinking=False,
    ):
        config = self.config
        # OpenAI 使用新字段，保留第三方兼容接口原有的参数约定。
        limit_field = (
            "max_completion_tokens"
            if urlsplit(config.base_url).hostname == "api.openai.com"
            else "max_tokens"
        )
        payload = {
            "model": config.model,
            "messages": messages,
            "stream": True,
            limit_field: max_tokens,
        }
        if disable_thinking:
            payload["enable_thinking"] = False
        if tools:
            payload.update(tools=tools, tool_choice=tool_choice)
            if tool_choice == "required":
                payload["parallel_tool_calls"] = False
        calls = {}
        async with (
            httpx.AsyncClient(
                transport=self.transport, timeout=httpx.Timeout(45, read=read_timeout)
            ) as client,
            client.stream(
                "POST",
                config.base_url + "/chat/completions",
                headers={"Authorization": "Bearer " + config.api_key},
                json=payload,
            ) as resp,
        ):
            if resp.is_error:
                # 仅保留白名单内的诊断信息，服务商原始响应可能含凭据片段。
                expired = False
                if resp.status_code == 401:
                    await resp.aread()
                    try:
                        expired = (
                            resp.json().get("error", {}).get("code")
                            == "expired_secret_key"
                        )
                    except (ValueError, AttributeError):
                        pass
                raise ModelRequestError(resp.status_code, expired)
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                part = json.loads(raw)
                if part.get("error"):
                    raise ValueError("模型流异常")
                if part.get("usage"):
                    yield "usage", part["usage"]
                for choice in part.get("choices", []):
                    if choice.get("index", 0) != 0:
                        continue
                    if choice.get("finish_reason") == "content_filter":
                        raise ValueError("模型输出不完整")
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        yield "text", delta["content"]
                    if choice.get("finish_reason") == "length":
                        raise OutputLimitError("模型达到输出长度上限")
                    for piece in delta.get("tool_calls") or []:
                        call = calls.setdefault(
                            piece["index"],
                            {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        call["id"] += piece.get("id") or ""
                        for k in ("name", "arguments"):
                            call["function"][k] += (piece.get("function") or {}).get(
                                k
                            ) or ""
            else:
                raise ConnectionError("模型流中断")
        for call in calls.values():
            if (
                not call["id"]
                or not call["function"]["name"]
                or not isinstance(json.loads(call["function"]["arguments"]), dict)
            ):
                raise ValueError("工具调用不完整")
        for idx in sorted(calls):
            yield "call", calls[idx]
