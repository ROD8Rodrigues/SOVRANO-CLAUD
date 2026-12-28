# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from sovrano.domain.entities import GenerationOptions, ProviderChunk, TokenUsage
from sovrano.domain.errors import ModelUnavailableError, ProviderError
from sovrano.domain.interfaces import InferenceProvider
from sovrano.infrastructure.inference._http import (
    extract_error_message,
    parse_json_object,
    wrap_transport_error,
)

logger = logging.getLogger(__name__)


class OllamaProvider(InferenceProvider):
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 300.0,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
        )

    def _endpoint(self, path: str) -> str:
        return f"{self._base_url}{path}"

    def _build_options(self, options: GenerationOptions) -> dict[str, Any]:
        payload: dict[str, Any] = {"num_predict": options.max_tokens}
        if options.temperature is not None:
            payload["temperature"] = options.temperature
        if options.top_p is not None:
            payload["top_p"] = options.top_p
        if options.top_k is not None:
            payload["top_k"] = options.top_k
        if options.presence_penalty is not None:
            payload["presence_penalty"] = options.presence_penalty
        if options.frequency_penalty is not None:
            payload["frequency_penalty"] = options.frequency_penalty
        if options.stop:
            payload["stop"] = options.stop
        if options.seed is not None:
            payload["seed"] = options.seed
        if options.num_ctx is not None:
            payload["num_ctx"] = options.num_ctx
        return payload

    def _normalize_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for message in messages:
            item = {key: value for key, value in message.items() if value is not None}
            if item.get("role") == "tool":
                call_id = item.pop("tool_call_id", None)
                name = item.pop("name", None)
                item["tool_name"] = item.get("tool_name") or name or call_id
            tool_calls = item.get("tool_calls")
            if tool_calls:
                converted_calls: list[dict[str, Any]] = []
                for call in tool_calls:
                    function = dict(call.get("function") or {})
                    arguments = function.get("arguments")
                    if isinstance(arguments, str):
                        parsed = parse_json_object(arguments)
                        function["arguments"] = parsed if parsed is not None else {}
                    converted_calls.append({"function": function})
                item["tool_calls"] = converted_calls
            normalized.append(item)
        return normalized

    def _normalize_tool_calls(self, raw_calls: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_calls, list):
            return []
        normalized: list[dict[str, Any]] = []
        for index, call in enumerate(raw_calls):
            if not isinstance(call, dict):
                continue
            function = call.get("function") or {}
            arguments = function.get("arguments")
            if not isinstance(arguments, str):
                arguments = json.dumps(
                    arguments if arguments is not None else {}, ensure_ascii=False
                )
            normalized.append(
                {
                    "id": call.get("id") or f"call_ollama_{index}",
                    "type": "function",
                    "function": {
                        "name": str(function.get("name") or ""),
                        "arguments": arguments,
                    },
                }
            )
        return normalized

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
        del tool_choice
        body: dict[str, Any] = {
            "model": model,
            "messages": self._normalize_messages(messages),
            "stream": True,
            "options": self._build_options(options),
        }
        if tools:
            body["tools"] = tools
        timeout = httpx.Timeout(timeout_seconds or self._timeout_seconds, connect=5.0)
        tool_calls: list[dict[str, Any]] = []
        finish_reason: str | None = None
        usage: TokenUsage | None = None
        try:
            async with self._client.stream(
                "POST",
                self._endpoint("/api/chat"),
                json=body,
                timeout=timeout,
            ) as response:
                if response.status_code >= 400:
                    raw_body = await response.aread()
                    message = extract_error_message(response, raw_body)
                    if response.status_code == 404:
                        raise ModelUnavailableError(
                            f"Modelo '{model}' não encontrado no Ollama ({message}). "
                            f"Instale-o explicitamente com: ollama pull {model}",
                            code="model_not_installed",
                        )
                    raise ProviderError(
                        f"Ollama respondeu com erro {response.status_code}: {message}"
                    )
                async for line in response.aiter_lines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    payload = parse_json_object(stripped)
                    if payload is None:
                        continue
                    if payload.get("error"):
                        raise ProviderError(f"Ollama retornou erro: {str(payload['error'])[:500]}")
                    message = payload.get("message") or {}
                    content = message.get("content") or ""
                    reasoning = message.get("thinking") or ""
                    raw_tool_calls = message.get("tool_calls")
                    if raw_tool_calls:
                        tool_calls.extend(self._normalize_tool_calls(raw_tool_calls))
                    if content or reasoning:
                        yield ProviderChunk(content=content, reasoning=reasoning)
                    if payload.get("done"):
                        finish_reason = payload.get("done_reason") or "stop"
                        usage = TokenUsage.from_counts(
                            payload.get("prompt_eval_count"),
                            payload.get("eval_count"),
                        )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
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
                self._endpoint("/api/tags"),
                timeout=httpx.Timeout(min(self._timeout_seconds, 10.0), connect=2.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"Ollama respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )
        payload = response.json()
        models = payload.get("models") if isinstance(payload, dict) else []
        return [
            str(item.get("name"))
            for item in models or []
            if isinstance(item, dict) and item.get("name")
        ]

    async def running_models(self) -> list[str]:
        try:
            response = await self._client.get(
                self._endpoint("/api/ps"),
                timeout=httpx.Timeout(min(self._timeout_seconds, 10.0), connect=2.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"Ollama respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )
        payload = response.json()
        models = payload.get("models") if isinstance(payload, dict) else []
        return [
            str(item.get("name"))
            for item in models or []
            if isinstance(item, dict) and item.get("name")
        ]

    async def _generate_keep_alive(self, model: str, keep_alive: int | str) -> None:
        try:
            response = await self._client.post(
                self._endpoint("/api/generate"),
                json={"model": model, "prompt": "", "stream": False, "keep_alive": keep_alive},
                timeout=httpx.Timeout(min(self._timeout_seconds, 60.0), connect=5.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code == 404:
            raise ModelUnavailableError(
                f"Modelo '{model}' não encontrado no Ollama. Instale-o explicitamente com: ollama pull {model}",
                code="model_not_installed",
            )
        if response.status_code >= 400:
            raise ProviderError(
                f"Ollama respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )

    async def load_model(self, model: str, keep_alive_seconds: int) -> None:
        logger.info("Carregando modelo no Ollama: %s", model)
        await self._generate_keep_alive(model, max(0, keep_alive_seconds))

    async def unload_model(self, model: str) -> None:
        logger.info("Descarregando modelo do Ollama: %s", model)
        await self._generate_keep_alive(model, 0)

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.post(
                self._endpoint("/api/embed"),
                json={"model": model, "input": texts},
                timeout=httpx.Timeout(min(self._timeout_seconds, 60.0), connect=5.0),
            )
        except httpx.HTTPError as exc:
            raise wrap_transport_error(self.name, exc) from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"Ollama respondeu com erro {response.status_code}: {extract_error_message(response)}"
            )
        payload = response.json()
        embeddings = payload.get("embeddings") if isinstance(payload, dict) else None
        if not isinstance(embeddings, list):
            raise ProviderError("Resposta de embeddings inválida do Ollama.")
        return [[float(value) for value in vector] for vector in embeddings]

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
