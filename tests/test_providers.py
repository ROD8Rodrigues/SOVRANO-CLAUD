# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json

import httpx
import pytest

from sovrano.application.config import load_config
from sovrano.domain.entities import GenerationOptions
from sovrano.domain.errors import (
    ConfigurationError,
    ModelUnavailableError,
    ProviderError,
    UnsupportedOperationError,
)
from sovrano.infrastructure.inference.ollama import OllamaProvider
from sovrano.infrastructure.inference.openai_compat import OpenAICompatibleProvider
from sovrano.infrastructure.inference.registry import build_provider_registry


def _ollama(handler) -> OllamaProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OllamaProvider("http://ollama.test", timeout_seconds=5, client=client)


def _openai(handler) -> OpenAICompatibleProvider:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer secret-key"},
    )
    return OpenAICompatibleProvider(
        "http://openai.test/v1",
        api_key="secret-key",
        timeout_seconds=5,
        client=client,
    )


async def _collect(stream) -> list:
    return [chunk async for chunk in stream]


async def test_ollama_streaming_options_and_message_normalization() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        lines = [
            {"message": {"content": "Olá "}, "done": False},
            {"message": {"content": "mundo"}, "done": False},
            {
                "message": {"content": ""},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 7,
                "eval_count": 3,
            },
        ]
        return httpx.Response(200, text="\n".join(json.dumps(line) for line in lines))

    provider = _ollama(handler)
    messages = [
        {"role": "system", "content": "sistema"},
        {"role": "user", "content": "oi"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "sovrano_memory_search", "arguments": '{"query":"x"}'},
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "name": "sovrano_memory_search",
            "content": "{}",
        },
    ]
    options = GenerationOptions(
        temperature=0.2,
        top_p=0.9,
        top_k=40,
        max_tokens=128,
        presence_penalty=0.1,
        frequency_penalty=0.2,
        stop=["FIM"],
        seed=42,
        num_ctx=4096,
    )
    tools = [{"type": "function", "function": {"name": "sovrano_memory_search"}}]
    chunks = await _collect(
        provider.chat_stream(model="qwen3:1.7b", messages=messages, options=options, tools=tools)
    )
    assert "".join(chunk.content for chunk in chunks) == "Olá mundo"
    assert chunks[-1].finish_reason == "stop"
    assert chunks[-1].usage is not None
    assert (chunks[-1].usage.prompt_tokens, chunks[-1].usage.completion_tokens) == (7, 3)
    body = captured["body"]
    assert captured["path"] == "/api/chat"
    assert body["model"] == "qwen3:1.7b"
    assert body["stream"] is True
    assert body["options"] == {
        "num_predict": 128,
        "temperature": 0.2,
        "top_p": 0.9,
        "top_k": 40,
        "presence_penalty": 0.1,
        "frequency_penalty": 0.2,
        "stop": ["FIM"],
        "seed": 42,
        "num_ctx": 4096,
    }
    assert body["tools"] == tools
    assistant_message = body["messages"][2]
    assert assistant_message["tool_calls"] == [
        {"function": {"name": "sovrano_memory_search", "arguments": {"query": "x"}}}
    ]
    tool_message = body["messages"][3]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_name"] == "sovrano_memory_search"
    assert "tool_call_id" not in tool_message
    await provider.close()


async def test_ollama_tool_calls_accumulate_into_final_chunk() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        lines = [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "sovrano_memory_search",
                                "arguments": {"query": "gato"},
                            }
                        }
                    ],
                },
                "done": False,
            },
            {"message": {"content": ""}, "done": True, "done_reason": "stop"},
        ]
        return httpx.Response(200, text="\n".join(json.dumps(line) for line in lines))

    provider = _ollama(handler)
    chunks = await _collect(
        provider.chat_stream(
            model="qwen3:1.7b",
            messages=[{"role": "user", "content": "oi"}],
            options=GenerationOptions(max_tokens=10),
        )
    )
    final = chunks[-1]
    assert final.finish_reason == "stop"
    assert final.tool_calls == [
        {
            "id": "call_ollama_0",
            "type": "function",
            "function": {
                "name": "sovrano_memory_search",
                "arguments": '{"query": "gato"}',
            },
        }
    ]
    await provider.close()


async def test_ollama_error_mapping() -> None:
    def not_found(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(404, json={"error": "model 'missing' not found"})

    provider = _ollama(not_found)
    with pytest.raises(ModelUnavailableError) as exc_info:
        await _collect(
            provider.chat_stream(
                model="missing",
                messages=[{"role": "user", "content": "oi"}],
                options=GenerationOptions(max_tokens=10),
            )
        )
    assert "não encontrado no Ollama" in exc_info.value.message
    assert "ollama pull missing" in exc_info.value.message
    await provider.close()

    def server_error(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(500, json={"error": "internal failure"})

    provider = _ollama(server_error)
    with pytest.raises(ProviderError, match="internal failure"):
        await _collect(
            provider.chat_stream(
                model="qwen3:1.7b",
                messages=[{"role": "user", "content": "oi"}],
                options=GenerationOptions(max_tokens=10),
            )
        )
    await provider.close()

    def connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("conexão recusada", request=request)

    provider = _ollama(connect_error)
    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()
    assert exc_info.value.code == "provider_unreachable"
    assert exc_info.value.status_code == 502
    await provider.close()

    def timeout_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    provider = _ollama(timeout_error)
    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()
    assert exc_info.value.code == "provider_timeout"
    assert exc_info.value.status_code == 504
    await provider.close()


async def test_ollama_management_and_embedding_endpoints() -> None:
    calls: list[tuple[str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append((request.url.path, body))
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:1.7b"}, {"name": "x"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:1.7b"}]})
        if request.url.path == "/api/generate":
            return httpx.Response(200, json={"done": True})
        if request.url.path == "/api/embed":
            return httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]})
        return httpx.Response(404, json={"error": "not found"})

    provider = _ollama(handler)
    assert await provider.list_models() == ["qwen3:1.7b", "x"]
    assert await provider.running_models() == ["qwen3:1.7b"]
    await provider.load_model("qwen3:1.7b", 300)
    await provider.unload_model("qwen3:1.7b")
    assert await provider.embed("embed-model", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]
    generate_bodies = [body for path, body in calls if path == "/api/generate"]
    assert generate_bodies[0] == {
        "model": "qwen3:1.7b",
        "prompt": "",
        "stream": False,
        "keep_alive": 300,
    }
    assert generate_bodies[1]["keep_alive"] == 0
    embed_body = next(body for path, body in calls if path == "/api/embed")
    assert embed_body == {"model": "embed-model", "input": ["a", "b"]}
    await provider.close()


async def test_ollama_load_missing_model_returns_clear_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(404, json={"error": "model not found"})

    provider = _ollama(handler)
    with pytest.raises(ModelUnavailableError, match="ollama pull missing"):
        await provider.load_model("missing", 10)
    await provider.close()


async def test_openai_compat_streaming_tool_calls_usage_and_request_body() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        sse_lines = [
            'data: {"choices":[{"delta":{"role":"assistant","content":"Olá"}}]}',
            'data: {"choices":[{"delta":{"content":" mundo"}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","type":"function","function":{"name":"consultar","arguments":"{\\"x\\":"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"1}"}}]}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
            'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":3,"total_tokens":8}}',
            "data: [DONE]",
        ]
        return httpx.Response(200, text="\n".join(sse_lines) + "\n")

    provider = _openai(handler)
    options = GenerationOptions(
        temperature=0.3,
        top_p=0.8,
        max_tokens=64,
        presence_penalty=0.2,
        frequency_penalty=0.1,
        stop=["FIM"],
        seed=7,
    )
    tools = [{"type": "function", "function": {"name": "consultar"}}]
    chunks = await _collect(
        provider.chat_stream(
            model="qwen3-coder",
            messages=[{"role": "user", "content": "oi"}],
            options=options,
            tools=tools,
            tool_choice="auto",
        )
    )
    assert "".join(chunk.content for chunk in chunks) == "Olá mundo"
    final = chunks[-1]
    assert final.finish_reason == "tool_calls"
    assert final.usage is not None
    assert final.usage.total_tokens == 8
    assert final.tool_calls == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "consultar", "arguments": '{"x":1}'},
        }
    ]
    assert captured["path"] == "/v1/chat/completions"
    assert captured["auth"] == "Bearer secret-key"
    body = captured["body"]
    assert body["model"] == "qwen3-coder"
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["max_tokens"] == 64
    assert body["temperature"] == 0.3
    assert body["top_p"] == 0.8
    assert body["presence_penalty"] == 0.2
    assert body["frequency_penalty"] == 0.1
    assert body["stop"] == ["FIM"]
    assert body["seed"] == 7
    assert body["tools"] == tools
    assert body["tool_choice"] == "auto"
    await provider.close()


async def test_openai_compat_provider_sets_bearer_header_when_owning_client() -> None:
    provider = OpenAICompatibleProvider("http://openai.test/v1", api_key="secret-key")
    assert provider._client.headers["authorization"] == "Bearer secret-key"
    await provider.close()


async def test_openai_compat_error_mapping_and_unsupported_management() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(
                429, json={"error": {"message": "limite de requisições excedido"}}
            )
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m1"}, {"id": "m2"}]})
        if request.url.path.endswith("/embeddings"):
            payload = json.loads(request.content)
            assert payload == {"model": "embed", "input": ["a", "b"]}
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"index": 1, "embedding": [0.3, 0.4]},
                        {"index": 0, "embedding": [0.1, 0.2]},
                    ]
                },
            )
        return httpx.Response(500, text="falha bruta")

    provider = _openai(handler)
    with pytest.raises(ProviderError, match="limite de requisições excedido"):
        await _collect(
            provider.chat_stream(
                model="m1",
                messages=[{"role": "user", "content": "oi"}],
                options=GenerationOptions(max_tokens=10),
            )
        )
    assert await provider.list_models() == ["m1", "m2"]
    assert await provider.running_models() == []
    assert await provider.embed("embed", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]
    with pytest.raises(UnsupportedOperationError):
        await provider.load_model("m1", 10)
    with pytest.raises(UnsupportedOperationError):
        await provider.unload_model("m1")
    await provider.close()

    def error_stream(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            text='data: {"error":{"message":"erro durante stream"}}\ndata: [DONE]\n',
        )

    provider = _openai(error_stream)
    with pytest.raises(ProviderError, match="erro durante stream"):
        await _collect(
            provider.chat_stream(
                model="m1",
                messages=[{"role": "user", "content": "oi"}],
                options=GenerationOptions(max_tokens=10),
            )
        )
    await provider.close()


async def test_openai_compat_error_status_and_transport_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem conexão", request=request)

    provider = _openai(handler)
    with pytest.raises(ProviderError) as exc_info:
        await provider.list_models()
    assert exc_info.value.code == "provider_unreachable"
    await provider.close()

    def bad_request(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(500, json={"error": {"message": "falha do servidor"}})

    provider = _openai(bad_request)
    with pytest.raises(ProviderError, match="falha do servidor"):
        await provider.list_models()
    await provider.close()


async def test_provider_registry_from_config(monkeypatch) -> None:
    config = load_config()
    config = config.model_copy(deep=True)
    config.providers.ollama.enabled = False
    config.providers.openai_compat.enabled = False
    assert build_provider_registry(config).names() == []

    config.providers.openai_compat.enabled = True
    config.providers.openai_compat.base_url = ""
    with pytest.raises(ConfigurationError, match="base_url"):
        build_provider_registry(config)

    config.providers.openai_compat.base_url = "http://localhost:8080/v1"
    config.providers.openai_compat.api_key_env = "TEST_SOVRANO_PROVIDER_KEY"
    monkeypatch.setenv("TEST_SOVRANO_PROVIDER_KEY", "chave-teste")
    registry = build_provider_registry(config)
    assert registry.names() == ["openai_compat"]
    assert registry.has("openai_compat") is True
    provider = registry.get("openai_compat")
    assert provider._client.headers["authorization"] == "Bearer chave-teste"
    with pytest.raises(ConfigurationError):
        registry.get("inexistente")
    await registry.close_all()
