"""阶段四。替身只负责模拟执行器，测试不依赖第三阶段是否完成。"""

from unittest.mock import create_autospec

import pytest

from chronoforge.runtime import ToolExecutor
from chronoforge.tracing import MemoryTrace, TraceEvent, execute_traced


@pytest.fixture
def call():
    return {
        "id": "c7",
        "type": "function",
        "function": {"name": "local", "arguments": '{"query":"不应写进日志"}'},
    }


class TestTrace:
    def test_start_precedes_dispatch_and_result_passes_through(self, call):
        events = []
        result = {"role": "tool", "tool_call_id": "c7", "content": "[]"}

        class Recorder:
            def emit(self, event):
                events.append(event)

        def respond(call):
            assert events == [TraceEvent("r1", "c7", "local", "started")]
            return result

        executor = create_autospec(ToolExecutor, instance=True)
        executor.execute.side_effect = respond
        assert execute_traced(executor, call, run_id="r1", trace=Recorder()) == result
        executor.execute.assert_called_once_with(call)
        assert events == [
            TraceEvent("r1", "c7", "local", "started"),
            TraceEvent("r1", "c7", "local", "succeeded"),
        ]

    @pytest.mark.parametrize(
        "error,terminal",
        [
            (PermissionError("不记录权限详情"), "denied"),
            (ValueError("不记录参数正文"), "failed"),
            (TimeoutError("不记录服务地址"), "failed"),
        ],
    )
    def test_reraises_original_error_with_one_terminal_event(self, call, error, terminal):
        trace = MemoryTrace()
        executor = create_autospec(ToolExecutor, instance=True)
        executor.execute.side_effect = error
        with pytest.raises(type(error)) as caught:
            execute_traced(executor, call, run_id="r2", trace=trace)
        assert caught.value is error
        executor.execute.assert_called_once_with(call)
        assert trace.events == [
            TraceEvent("r2", "c7", "local", "started"),
            TraceEvent("r2", "c7", "local", terminal, type(error).__name__),
        ]
