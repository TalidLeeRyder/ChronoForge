"""Day 1 · 阶段四。把模型和事件接收端作为依赖传入。"""

from dataclasses import dataclass, field
from typing import Literal, Protocol

from .runtime import ToolExecutor


class ModelPort(Protocol):
    def __call__(self, messages: list[dict], tools: list[dict], /) -> dict: ...


@dataclass(frozen=True)
class TraceEvent:
    run_id: str
    call_id: str
    tool: str
    event: Literal["started", "succeeded", "denied", "failed"]
    error_type: str | None = None


class TraceSink(Protocol):
    def emit(self, event: TraceEvent) -> None: ...


@dataclass
class MemoryTrace:
    events: list[TraceEvent] = field(default_factory=list)

    def emit(self, event: TraceEvent) -> None:
        self.events.append(event)


def execute_traced(
    executor: ToolExecutor, call: dict, *, run_id: str, trace: TraceSink
) -> dict:
    """仅包装一次 execute。记录开始和终态，保留返回值或原始异常。"""
    # call 的外层结构由模型适配器提供，arguments 仍须由执行器校验。
    # 不向 Trace 写入查询正文、检索结果或异常消息。
    args = (run_id, call["id"], call["function"]["name"])
    trace.emit(TraceEvent(*args, "started"))
    try:
        result = executor.execute(call)
    except Exception as exc:
        terminal = "denied" if isinstance(exc, PermissionError) else "failed"
        trace.emit(TraceEvent(*args, terminal, type(exc).__name__))
        raise
    trace.emit(TraceEvent(*args, "succeeded"))
    return result
