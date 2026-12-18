"""在项目根目录运行 python -m chronoforge inspect。"""

import argparse
import json
from dataclasses import asdict
from functools import partial
from pathlib import Path
from uuid import uuid4

from .agent import run_agent, search_tool_schema
from .config import load_model_config
from .models import Q01, live_chat, replay_q01


def replay_graph() -> list[dict]:
    """用与 replay 相同的输入跑图，便于比较两份消息记录。"""
    from .graph import build_graph, initial_state
    from .runtime import make_executor
    from .tracing import MemoryTrace

    trace = MemoryTrace()
    graph = build_graph(replay_q01, make_executor({"D"}), trace)
    result = graph.invoke(initial_state(Q01, uuid4().hex))
    path = Path("artifacts/q01-trace.jsonl")
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        "".join(json.dumps(asdict(event), ensure_ascii=False) + "\n" for event in trace.events),
        encoding="utf-8",
    )
    print(f"本次的工具事件已保存到 {path}")
    return result["messages"]


def main():
    parser = argparse.ArgumentParser(description="Day 1 · 观察一次论文查询")
    parser.add_argument(
        "mode", choices=("inspect", "replay", "graph", "check-env", "live"),
        nargs="?", default="inspect",
        help="inspect 查看请求，replay 运行手写流程，graph 运行图，check-env 离线检查配置，live 调用真实模型",
    )
    args = parser.parse_args()
    complete = replay_q01
    if args.mode in {"check-env", "live"}:
        try:
            config = load_model_config()
        except ValueError as exc:
            parser.error(str(exc))
        if args.mode == "check-env":
            print("已读取模型名称和 API Key，服务地址格式正常。未发送网络请求。")
            return
        complete = partial(live_chat, config=config)

    print(Q01)
    if args.mode == "inspect":
        schema = search_tool_schema()
        sample = replay_q01([{"role": "user", "content": Q01}], [schema])
        print("\n① 发给模型的工具说明")
        print(json.dumps(schema, ensure_ascii=False, indent=2))
        print("\n② 模拟的第一次模型回复")
        print(json.dumps(sample, ensure_ascii=False, indent=2))
        raw = sample["tool_calls"][0]["function"]["arguments"]
        print("\n③ arguments 的 Python 类型是", type(raw).__name__)
        print("到这里尚未执行 search_papers。")
        return

    try:
        messages = replay_graph() if args.mode == "graph" else run_agent(Q01, {"D"}, complete)
    except NotImplementedError as exc:
        parser.exit(1, f"{exc}。完成练习后再运行，查看示例请用 inspect。\n")
    path = Path("artifacts") / f"q01-{args.mode}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(messages[-1]["content"])
    print(f"本次的消息记录已保存到 {path}")


if __name__ == "__main__":
    main()
