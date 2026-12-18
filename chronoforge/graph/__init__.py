"""Day 1 · 阶段五。将一次论文查询拆成三个 LangGraph 节点。"""

from operator import add
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ..runtime import ToolExecutor
from ..tracing import ModelPort, TraceSink, execute_traced


class ResearchState(TypedDict):
    run_id: str
    messages: Annotated[list[dict], add]


def initial_state(question: str, run_id: str) -> ResearchState:
    return {"run_id": run_id, "messages": [{"role": "user", "content": question}]}


def build_graph(
    complete: ModelPort, executor: ToolExecutor, trace: TraceSink
) -> CompiledStateGraph:
    """装配后返回编译好的图。模型、工具、Trace 都在节点执行时使用。"""

    def reason(state: ResearchState) -> dict:
        """模型看到本轮可用的工具。要求恰好一条调用。"""
        reply = complete(state["messages"], executor.schemas())
        if len(reply.get("tool_calls") or []) != 1:
            raise ValueError("需要一次工具调用")
        return {"messages": [reply]}

    def tools(state: ResearchState) -> dict:
        """将 assistant 提出的调用交给第四阶段的带追踪执行器。"""
        call = state["messages"][-1]["tool_calls"][0]
        return {
            "messages": [
                execute_traced(executor, call, run_id=state["run_id"], trace=trace)
            ]
        }

    def answer(state: ResearchState) -> dict:
        """依据已有证据回答。本轮不再提供工具。"""
        return {"messages": [complete(state["messages"], [])]}

    builder = StateGraph(ResearchState)
    # 先完成接线，再逐个填上面的节点。节点只返回新增消息。
    builder.add_sequence([reason, tools, answer])
    builder.add_edge(START, "reason")
    builder.add_edge("answer", END)
    return builder.compile()
