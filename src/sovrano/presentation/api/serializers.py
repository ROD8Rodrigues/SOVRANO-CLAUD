# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
import time
from typing import Any

from sovrano.domain.entities import EngineResult, StreamEvent, TokenUsage
from sovrano.version import PUBLIC_MODEL_ID


def normalize_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, call in enumerate(tool_calls):
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict):
            continue
        arguments = function.get("arguments")
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments if arguments is not None else {}, ensure_ascii=False)
        normalized.append(
            {
                "id": str(call.get("id") or f"call_{index}"),
                "type": "function",
                "function": {
                    "name": str(function.get("name") or ""),
                    "arguments": arguments,
                },
            }
        )
    return normalized


def chat_completion_response(
    result: EngineResult,
    *,
    completion_id: str,
    created: int,
    model: str = PUBLIC_MODEL_ID,
) -> dict[str, Any]:
    tool_calls = normalize_tool_calls(result.tool_calls)
    message: dict[str, Any] = {"role": "assistant", "content": result.content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    usage = result.usage or TokenUsage()
    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": message,
                "finish_reason": result.finish_reason or "stop",
            }
        ],
        "usage": {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        },
        "sovrano": result.metadata,
    }


def stream_chunk(
    *,
    completion_id: str,
    created: int,
    delta: dict[str, Any],
    finish_reason: str | None = None,
    usage: TokenUsage | None = None,
    metadata: dict[str, Any] | None = None,
    model: str = PUBLIC_MODEL_ID,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": finish_reason,
            }
        ],
    }
    if usage is not None:
        payload["usage"] = {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        }
    if metadata is not None:
        payload["sovrano"] = metadata
    return payload


def usage_chunk(
    *,
    completion_id: str,
    created: int,
    usage: TokenUsage,
    model: str = PUBLIC_MODEL_ID,
) -> dict[str, Any]:
    return {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [],
        "usage": {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        },
    }


def sse_data(payload: dict[str, Any] | str) -> str:
    if isinstance(payload, str):
        return f"data: {payload}\n\n"
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def completion_timestamps() -> tuple[str, int]:
    return f"chatcmpl-{int(time.time() * 1000)}", int(time.time())


def event_tool_call_deltas(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deltas: list[dict[str, Any]] = []
    for index, call in enumerate(tool_calls):
        deltas.append(
            {
                "index": index,
                "id": call["id"],
                "type": call["type"],
                "function": call["function"],
            }
        )
    return deltas


def stream_event_to_chunk_payloads(
    event: StreamEvent,
    *,
    completion_id: str,
    created: int,
) -> list[dict[str, Any]]:
    if event.type == "delta" and event.content:
        return [
            stream_chunk(
                completion_id=completion_id,
                created=created,
                delta={"content": event.content},
            )
        ]
    if event.type == "final":
        payloads: list[dict[str, Any]] = []
        tool_calls = normalize_tool_calls(event.tool_calls)
        if tool_calls:
            payloads.append(
                stream_chunk(
                    completion_id=completion_id,
                    created=created,
                    delta={"tool_calls": event_tool_call_deltas(tool_calls)},
                )
            )
        payloads.append(
            stream_chunk(
                completion_id=completion_id,
                created=created,
                delta={},
                finish_reason=event.finish_reason or "stop",
                metadata=event.metadata or None,
            )
        )
        return payloads
    return []
