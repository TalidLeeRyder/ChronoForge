"""Bounded model calls. Never retry an uncertain paid request."""

import asyncio
import os
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import replace

import httpx

from ..models_stream import ModelAdapter, ModelRequestError

slots = threading.BoundedSemaphore(2)
lock = threading.Lock()
failures = defaultdict(int)
until = defaultdict(float)


class Unavailable(RuntimeError):
    pass


@contextmanager
def capacity(key):
    with lock:
        if until[key] > time.monotonic():
            raise Unavailable("模型暂时熔断")
    if not slots.acquire(timeout=3):
        raise Unavailable("模型繁忙")
    try:
        yield
    except (TimeoutError, httpx.HTTPError, ConnectionError, ModelRequestError) as err:
        if (
            not isinstance(err, ModelRequestError)
            or err.status == 429
            or err.status >= 500
        ):
            with lock:
                failures[key] += 1
                if failures[key] >= 3:
                    until[key] = time.monotonic() + 60
        raise
    else:
        with lock:
            failures[key] = 0
    finally:
        slots.release()


async def invoke(stage, messages, emit, tools=(), limit=900, seconds=300):
    adapter = ModelAdapter()
    model = os.getenv("CF_" + stage.upper() + "_MODEL") or adapter.config.model
    adapter.config = replace(adapter.config, model=model)
    start = time.monotonic()
    parts, calls, usage = [], [], {}
    first = None
    emit("agent.request", {"stage": stage, "model": model, "limit": limit})
    with capacity(model):
        async with asyncio.timeout(seconds):
            async for kind, value in adapter.astream(
                messages,
                tools,
                max_tokens=limit,
                tool_choice="auto",
                disable_thinking=model.lower().startswith("qwen/qwen3"),
            ):
                if first is None and kind in ("call", "text"):
                    first = round(1000 * (time.monotonic() - start))
                if kind == "call":
                    calls.append(value)
                elif kind == "text":
                    parts.append(value)
                else:
                    usage = {
                        k: value[k]
                        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if type(value.get(k)) == int
                    }
    cost = None
    if "prompt_tokens" in usage and "completion_tokens" in usage:
        try:
            cost = (
                sum(
                    usage[k + "_tokens"]
                    * float(os.environ["CF_" + k.upper() + "_USD_PER_MILLION"])
                    for k in ("prompt", "completion")
                )
                / 1e6
            )
        except (KeyError, ValueError):
            pass
    emit(
        "agent.usage",
        {
            "stage": stage,
            "model": model,
            "first_ms": first,
            "duration_ms": round(1000 * (time.monotonic() - start)),
            "cost_usd": cost,
            **usage,
        },
    )
    return "".join(parts), calls
