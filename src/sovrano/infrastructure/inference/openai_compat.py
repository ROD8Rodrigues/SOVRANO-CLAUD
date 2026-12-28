# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from sovrano.domain.entities import GenerationOptions, ProviderChunk, TokenUsage
from sovrano.domain.errors import ProviderError, UnsupportedOperationError
from sovrano.domain.interfaces import InferenceProvider
from sovrano.infrastructure.inference._http import (
    extract_error_message,
    parse_json_object,
    wrap_transport_error,
)

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider(InferenceProvider):
    name = "openai_compat"

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 300.0,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key or None
        self._timeout_seconds = timeout_seconds
        self._owns_client = client is None
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            headers=headers,
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
        )

    def _build_body(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        options: GenerationOptions,
        tools: list[dict[str, Any]] | None,
        tool_choice: Any | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_tokens": options.max_tokens,
        }
        if options.temperature is not None:
            body["temperature"] = options.temperature
        if options.top_p is not None:
            body["top_p"] = options.top_p
        if options.presence_penalty is not None:
            body["presence_penalty"] = options.presence_penalty
        if options.frequency_penalty is not None:
            body["frequency_penalty"] = options.frequency_penalty
        if options.stop:
            body["stop"] = options.stop
        if options.seed is not None:
            body["seed"] = options.seed
        if tools:
            body["tools"] = tools
            if tool_choice is not None:
                body["tool_choice"] = tool_choice
        return body

    def _merge_tool_call_delta(
        self,
        accumulated: dict[int, dict[str, Any]],
        deltas: Any,
    ) -> None:
        if not isinstance(deltas, list):
            return
        for position, delta in enumerate(deltas):
            if not isinstance(delta, dict):
                continue
            index = int(delta.get("index", position))
            entry = accumulated.setdefault(
                index,
                {
                    "id": delta.get("id") or f"call_{index}",
                    "type": "function",
                    "function": {"name": "", "arguments": ""},
                },
            )
            if delta.get("id"):
                entry["id"] = delta["id"]
            if delta.get("type"):
                entry["type"] = delta["type"]
            function = delta.get("function") or {}
            if function.get("name"):
                entry["function"]["name"] += str(function["name"])
            if function.get("arguments"):
                entry["function"]["arguments"] += str(function["arguments"])

    async def chat_stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        options: GenerationOptions,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[ProviderChunk]:
        body = self._build_body(
            model=model,
            messages=messages,
            options=options,
            tools=tools,
            tool_choice=tool_choice,
        )
        timeout = httpx.Timeout(timeout_seconds or self._timeout_seconds, connect=5.0)
        accumulated_calls: dict[int, dict[str, Any]] = {}
        finish_reason: str | None = None
        usage: TokenUsage | None = None
        try:
            async with self._client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                json=body,
                timeout=timeout,
            ) as response:
                if response.status_code >= 400:
                    raw_body = await response.aread()
                    message = extract_error_message(response, raw_body)
                    raise ProviderError(
                        f"Provedor OpenAI-compatible respondeu com erro {response.status_code}: {message}"
                    )
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    data = stripped[5:].strip()
                    if data == "[DONE]":
                        break
                    payload = parse_json_object(data)
                    if payload is None:
                        continue
                    if payload.get("error"):
                        error = payload["error"]
                        message = error.get("message") if isinstance(error, dict) else str(error)
                        raise ProviderError(f"Provedor retornou erro: {str(message)[:500]}")
                    usage_payload = payload.get("usage")
                    if isinstance(usage_payload, dict):
                        usage = TokenUsage(
                            prompt_tokens=int(usage_payload.get("prompt_tokens") or 0),
                            completion_tokens=int(usage_payload.get("completion_tokens") or 0),
                            total_tokens=int(usage_payload.get("total_tokens") or 0),
                        )
                    choices = payload.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0] if isinstance(choices[0], dict) else {}
                    delta = choice.get("delta") or {}
                    content = delta.get("content") or ""
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    self._merge_tool_call_delta(accumulated_calls, delta.get("tool_calls"))
                    if content or reasoning:
                        yield ProviderChunk(content=content, reasoning=reasoning)
                    if choice.get("finish_reason"):
                        finish_reason = str(choice["finish_reason"])
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        tool_calls = [accumulated_calls[index] for index in sorted(accumulated_calls)]
        if usage and usage.total_tokens == 0:
            usage = TokenUsage.from_counts(usage.prompt_tokens, usage.completion_tokens)
        final_chunk = ProviderChunk(
            tool_calls=tool_calls,
            finish_reason=finish_reason or ("tool_calls" if tool_calls else "stop"),
            usage=usage,
        )
        if final_chunk.tool_calls or final_chunk.finish_reason or final_chunk.usage:
            yield final_chunk

    async def list_models(self) -> list[str]:
        try:
            response = await self._client.get(
                f"{self._base_url}/models",
                timeout=httpx.Timeout(min(self._timeout_seconds, 10.0), connect=2.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"Provedor respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else []
        return [
            str(item.get("id")) for item in data or [] if isinstance(item, dict) and item.get("id")
        ]

    async def running_models(self) -> list[str]:
        return []

    async def load_model(self, model: str, keep_alive_seconds: int) -> None:
        raise UnsupportedOperationError(
            "O provedor OpenAI-compatible não expõe carregamento/descarregamento de modelos."
        )

    async def unload_model(self, model: str) -> None:
        raise UnsupportedOperationError(
            "O provedor OpenAI-compatible não expõe carregamento/descarregamento de modelos."
        )

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.post(
                f"{self._base_url}/embeddings",
                json={"model": model, "input": texts},
                timeout=httpx.Timeout(min(self._timeout_seconds, 60.0), connect=5.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"Provedor respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise ProviderError("Resposta de embeddings inválida do provedor.")
        ordered = sorted(
            (item for item in data if isinstance(item, dict) and item.get("embedding") is not None),
            key=lambda item: int(item.get("index", 0)),
        )
        return [[float(value) for value in item["embedding"]] for item in ordered]

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
