# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from sovrano.application.config import FallbackConfig
from sovrano.application.orchestration.generation import CancellationToken
from sovrano.application.system_prompt import SystemPromptLoader
from sovrano.domain.entities import (
    ChatMessage,
    EngineRequest,
    ProviderChunk,
    TokenUsage,
)
from sovrano.domain.errors import (
    GenerationCancelledError,
    ProviderError,
    RequestTimeoutError,
)
from sovrano.infrastructure.inference.registry import ProviderRegistry
from sovrano.presentation.api.bootstrap import build_container
from tests.conftest import (
    ADMIN_KEY,
    API_KEY,
    PROMPTS_DIR,
    FakeMonitor,
    FakeProvider,
)


def parse_sse(raw: str) -> list:
    events: list = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        data = stripped[5:].strip()
        if data == "[DONE]":
            events.append("[DONE]")
        elif data:
            events.append(json.loads(data))
    return events


def stream_request(client, headers, payload):
    with client.stream("POST", "/v1/chat/completions", json=payload, headers=headers) as response:
        body = "".join(response.iter_text())
        return response, body


def test_health_and_public_models_expose_unified_identity(api) -> None:
    health = api.client.get("/health")
    assert health.status_code == 200
    data = health.json()
    assert data["name"] == "SOVRANO Claud"
    assert data["organization"] == "SOVRANO"
    assert data["developer"] == "Christopher Chanquet"
    assert data["year"] == 2026
    assert data["category"] == "Unified Artificial Intelligence Engine"
    assert data["slogan"] == "Intelligenza senza compromessi."
    assert data["public_model_id"] == "sovrano-claud"
    assert data["status"] == "ok"
    assert data["models_available"] is True
    assert data["engines"]["core"]["available"] is True
    assert data["engines"]["code"]["available"] is True

    unauthorized = api.client.get("/v1/models")
    assert unauthorized.status_code == 401

    response = api.client.get("/v1/models", headers=api.headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["object"] == "list"
    assert len(payload["data"]) == 1
    model = payload["data"][0]
    assert model["id"] == "sovrano-claud"
    assert model["owned_by"] == "SOVRANO"
    assert "qwen" not in json.dumps(payload).lower()
    assert model["sovrano"]["developer"] == "Christopher Chanquet"
    assert model["sovrano"]["engines"] == ["SOVRANO Core", "SOVRANO Code"]


def test_chat_completion_core_route(api) -> None:
    response = api.chat([{"role": "user", "content": "Olá, tudo bem?"}])
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "sovrano-claud"
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert body["choices"][0]["message"]["content"] == api.fake.default_reply
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"] == {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16}
    metadata = body["sovrano"]
    assert metadata["route"] == "core"
    assert metadata["engines"] == ["SOVRANO Core"]
    assert metadata["model"] == "sovrano-claud"
    assert metadata["internal_models"] == {"core": "qwen3:1.7b"}
    assert metadata["fallback_used"] is False
    assert metadata["request_id"] == response.headers["X-Sovrano-Request-Id"]
    assert metadata["prompt_version"] == "1.0.0"
    assert metadata["memory"]["used"] == 0
    assert metadata["routing"]["profile"]["code_score"] < 0.45

    call = api.fake.calls[0]
    assert call.model == "qwen3:1.7b"
    assert call.options.max_tokens == 2048
    assert call.options.num_ctx == 8192
    system_message = call.messages[0]
    assert system_message["role"] == "system"
    assert "SOVRANO" in system_message["content"]
    assert call.messages[-1] == {"role": "user", "content": "Olá, tudo bem?"}


def test_chat_completion_code_route(api) -> None:
    response = api.chat(
        [{"role": "user", "content": "Crie uma consulta SQL para listar clientes ativos."}]
    )
    assert response.status_code == 200
    metadata = response.json()["sovrano"]
    assert metadata["route"] == "code"
    assert metadata["engines"] == ["SOVRANO Code"]
    assert metadata["internal_models"] == {"code": "qwen3-coder:30b"}
    assert api.fake.calls[0].model == "qwen3-coder:30b"


def test_chat_completion_rejects_unknown_public_model(api) -> None:
    response = api.chat([{"role": "user", "content": "Olá"}], model="gpt-4o")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "model_not_found"
    assert "sovrano-claud" in error["message"]
    assert api.fake.calls == []


def test_chat_completion_collaboration_pipeline(api_factory) -> None:
    fake = FakeProvider().queue_texts(
        "PLANO: criar endpoint e testes.",
        "IMPLEMENTACAO: codigo do endpoint.",
        "REVISAO: sem problemas bloqueantes.",
        "RESPOSTA FINAL CONSOLIDADA",
    )
    env = api_factory(fake)
    response = env.chat(
        [
            {
                "role": "user",
                "content": (
                    "Projete a arquitetura de um sistema de cadastro e implemente o backend "
                    "em FastAPI com testes automatizados."
                ),
            }
        ]
    )
    assert response.status_code == 200
    body = response.json()
    assert body["choices"][0]["message"]["content"] == "RESPOSTA FINAL CONSOLIDADA"
    assert body["choices"][0]["message"]["content"].count("RESPOSTA FINAL") == 1
    metadata = body["sovrano"]
    assert metadata["route"] == "collaboration"
    assert metadata["engines"] == ["SOVRANO Core", "SOVRANO Code"]
    assert [stage["name"] for stage in metadata["stages"]] == [
        "plan",
        "implement",
        "verify",
        "consolidate",
    ]
    assert metadata["fallback_used"] is False
    assert metadata["verification"]["executed"] is False
    assert metadata["memory"]["used"] == 0
    assert set(metadata["stage_timings_ms"]) >= {
        "plan_ms",
        "implement_ms",
        "verify_ms",
        "consolidate_ms",
    }
    assert body["usage"]["total_tokens"] == 16 * 4
    assert [call.model for call in fake.calls] == [
        "qwen3:1.7b",
        "qwen3-coder:30b",
        "qwen3:1.7b",
        "qwen3:1.7b",
    ]
    assert "Plano elaborado pelo SOVRANO Core" in json.dumps(fake.calls[1].messages)
    assert "IMPLEMENTACAO: codigo do endpoint." in json.dumps(fake.calls[2].messages)
    assert "REVISAO: sem problemas bloqueantes." in json.dumps(fake.calls[3].messages)
    assert len(fake.calls) == 4


def test_chat_completion_collaboration_disabled_uses_single_engine(api_factory) -> None:
    env = api_factory(collaboration_enabled=False)
    response = env.chat(
        [
            {
                "role": "user",
                "content": (
                    "Projete a arquitetura de um sistema de cadastro e implemente o backend "
                    "em FastAPI com testes automatizados."
                ),
            }
        ]
    )
    assert response.status_code == 200
    metadata = response.json()["sovrano"]
    assert metadata["route"] in {"core", "code"}
    assert "Colaboração desabilitada" in metadata["routing"]["reason"]
    assert len(env.fake.calls) == 1


def test_chat_completion_missing_code_model_returns_clear_error_without_substitution(
    api_factory,
) -> None:
    fake = FakeProvider(models=["qwen3:1.7b"])
    env = api_factory(fake)
    response = env.chat(
        [{"role": "user", "content": "Implemente um endpoint FastAPI com validação e testes."}]
    )
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "model_unavailable"
    assert "qwen3-coder:30b" in error["message"]
    assert "não instalado" in error["message"]
    assert "ollama pull qwen3-coder:30b" in error["message"]
    assert fake.calls == []
    health = env.client.get("/health").json()
    assert health["status"] == "ok"
    assert health["models_available"] is True
    status = env.client.get("/api/models/status", headers=env.admin_headers).json()
    assert status["models"]["code"]["installed"] is False
    assert status["models"]["code"]["available"] is False


def test_chat_completion_incompatible_code_model_reports_reason_and_suggestion(api_factory) -> None:
    env = api_factory(code_memory_gb=18.5)
    response = env.chat(
        [{"role": "user", "content": "Implemente um endpoint FastAPI com validação e testes."}]
    )
    assert response.status_code == 503
    message = response.json()["error"]["message"]
    assert "acima do orçamento" in message
    assert "18.5" in message
    assert "Alternativa sugerida (requer aprovação explícita do usuário)" in message
    assert "Qwen2.5-Coder-1.5B-Instruct" in message
    assert env.fake.calls == []


def test_explicit_configured_fallback_is_used_and_reported(api_factory) -> None:
    fallback = FallbackConfig(
        provider="fake",
        model="qwen3-code-small",
        context_window=4096,
        estimated_memory_gb=0.3,
    )
    fake = FakeProvider(models=["qwen3:1.7b", "qwen3-code-small"])
    env = api_factory(fake, code_fallback=fallback)
    response = env.chat(
        [{"role": "user", "content": "Implemente um endpoint FastAPI com validação e testes."}]
    )
    assert response.status_code == 200
    metadata = response.json()["sovrano"]
    assert metadata["fallback_used"] is True
    assert metadata["internal_models"] == {"code": "qwen3-code-small"}
    assert fake.calls[0].model == "qwen3-code-small"
    assert fake.calls[0].options.num_ctx == 4096


def test_streaming_core_route(api) -> None:
    payload = {
        "model": "sovrano-claud",
        "messages": [{"role": "user", "content": "Olá, tudo bem?"}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    response, raw = stream_request(api.client, api.headers, payload)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["X-Sovrano-Request-Id"]
    events = parse_sse(raw)
    assert events[-1] == "[DONE]"
    assert events[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    content = "".join(
        event["choices"][0]["delta"].get("content", "")
        for event in events
        if isinstance(event, dict) and event.get("choices")
    )
    assert content == api.fake.default_reply
    final_chunks = [
        event
        for event in events
        if isinstance(event, dict)
        and event.get("choices")
        and event["choices"][0].get("finish_reason")
    ]
    assert len(final_chunks) == 1
    final = final_chunks[0]
    assert final["choices"][0]["finish_reason"] == "stop"
    assert final["sovrano"]["route"] == "core"
    assert final["sovrano"]["internal_models"] == {"core": "qwen3:1.7b"}
    usage_chunks = [event for event in events if isinstance(event, dict) and event.get("usage")]
    assert usage_chunks[-1]["usage"]["total_tokens"] == 16
    assert usage_chunks[-1]["choices"] == []


def test_streaming_collaboration_only_streams_consolidated_output(api_factory) -> None:
    fake = FakeProvider().queue_texts(
        "PLANO INTERNO",
        "IMPLEMENTACAO INTERNA",
        "REVISAO INTERNA",
    )
    fake.queue(
        [
            ProviderChunk(content="PARTE-1 "),
            ProviderChunk(
                content="PARTE-2",
                finish_reason="stop",
                usage=TokenUsage(prompt_tokens=20, completion_tokens=2, total_tokens=22),
            ),
        ]
    )
    env = api_factory(fake)
    payload = {
        "model": "sovrano-claud",
        "messages": [
            {
                "role": "user",
                "content": (
                    "Projete a arquitetura de um sistema de cadastro e implemente o backend "
                    "em FastAPI com testes automatizados."
                ),
            }
        ],
        "stream": True,
    }
    response, raw = stream_request(env.client, env.headers, payload)
    assert response.status_code == 200
    events = parse_sse(raw)
    content = "".join(
        event["choices"][0]["delta"].get("content", "")
        for event in events
        if isinstance(event, dict) and event.get("choices")
    )
    assert content == "PARTE-1 PARTE-2"
    assert "PLANO INTERNO" not in content
    assert "IMPLEMENTACAO INTERNA" not in content
    final = next(
        event
        for event in events
        if isinstance(event, dict)
        and event.get("choices")
        and event["choices"][0].get("finish_reason")
    )
    metadata = final["sovrano"]
    assert metadata["route"] == "collaboration"
    assert metadata["engines"] == ["SOVRANO Core", "SOVRANO Code"]
    assert [call.model for call in fake.calls] == [
        "qwen3:1.7b",
        "qwen3-coder:30b",
        "qwen3:1.7b",
        "qwen3:1.7b",
    ]
    assert final["sovrano"]["request_id"] == response.headers["X-Sovrano-Request-Id"]


def test_streaming_error_before_first_chunk_returns_http_error(api_factory) -> None:
    def failing_script(call):
        raise ProviderError("Provedor de teste indisponível.", status_code=502)

    fake = FakeProvider().queue(failing_script)
    env = api_factory(fake)
    response = env.chat(
        [{"role": "user", "content": "Olá, tudo bem?"}],
        stream=True,
    )
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "provider_error"
    assert "Provedor de teste indisponível." in error["message"]


def test_streaming_error_mid_stream_emits_error_event(api_factory) -> None:
    async def broken_stream(call):
        del call
        yield ProviderChunk(content="inicio")
        raise ProviderError("Falha no meio do stream.")

    fake = FakeProvider().queue(broken_stream)
    env = api_factory(fake)
    response, raw = stream_request(
        env.client,
        env.headers,
        {
            "model": "sovrano-claud",
            "messages": [{"role": "user", "content": "Olá, tudo bem?"}],
            "stream": True,
        },
    )
    assert response.status_code == 200
    events = parse_sse(raw)
    assert events[0]["choices"][0]["delta"]["role"] == "assistant"
    assert events[1]["choices"][0]["delta"]["content"] == "inicio"
    error_events = [event for event in events if isinstance(event, dict) and "error" in event]
    assert len(error_events) == 1
    assert "Falha no meio do stream." in error_events[0]["error"]["message"]
    assert events[-1] == "[DONE]"


def test_active_generation_cancel_endpoint(api) -> None:
    request_id = "manual-cancel-1"
    api.container.generations.register(request_id)
    response = api.client.post(
        f"/v1/chat/completions/{request_id}/cancel",
        headers=api.headers,
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    again = api.client.post(
        f"/v1/chat/completions/{request_id}/cancel",
        headers=api.headers,
    )
    assert again.json()["ok"] is False
    listing = api.client.get("/api/generations", headers=api.admin_headers)
    assert listing.status_code == 200
    assert request_id in listing.json()["request_ids"]
    api.container.generations.unregister(request_id)
    listing_after = api.client.get("/api/generations", headers=api.admin_headers)
    assert request_id not in listing_after.json()["request_ids"]


def test_tool_calling_passthrough_for_client_defined_tool(api) -> None:
    api.fake.queue(
        [
            ProviderChunk(
                tool_calls=[
                    {
                        "id": "call_client_1",
                        "type": "function",
                        "function": {
                            "name": "consultar_clima",
                            "arguments": '{"cidade":"São Paulo"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
                usage=TokenUsage(prompt_tokens=15, completion_tokens=5, total_tokens=20),
            )
        ]
    )
    tools = [
        {
            "type": "function",
            "function": {
                "name": "consultar_clima",
                "description": "Consulta o clima de uma cidade.",
                "parameters": {
                    "type": "object",
                    "properties": {"cidade": {"type": "string"}},
                    "required": ["cidade"],
                },
            },
        }
    ]
    response = api.chat(
        [{"role": "user", "content": "Qual o clima em São Paulo?"}],
        tools=tools,
        tool_choice="auto",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["choices"][0]["finish_reason"] == "tool_calls"
    tool_calls = body["choices"][0]["message"]["tool_calls"]
    assert tool_calls == [
        {
            "id": "call_client_1",
            "type": "function",
            "function": {"name": "consultar_clima", "arguments": '{"cidade":"São Paulo"}'},
        }
    ]
    assert len(api.fake.calls) == 1
    assert api.fake.calls[0].tools == tools
    assert api.fake.calls[0].tool_choice == "auto"


def test_builtin_tool_loop_memory_search(api_factory) -> None:
    env = api_factory(auto_builtin_tools=True)
    create = env.client.post(
        "/api/memory",
        json={
            "content": "Meu gato se chama Bento e prefere ração de salmão.",
            "kind": "fact",
        },
        headers=env.admin_headers,
    )
    assert create.status_code == 200
    env.fake.queue(
        [
            ProviderChunk(
                tool_calls=[
                    {
                        "id": "call_mem_1",
                        "type": "function",
                        "function": {
                            "name": "sovrano_memory_search",
                            "arguments": '{"query": "gato", "top_k": 3}',
                        },
                    }
                ],
                finish_reason="tool_calls",
                usage=TokenUsage(prompt_tokens=20, completion_tokens=5, total_tokens=25),
            )
        ],
        [
            ProviderChunk(
                content="Seu gato se chama Bento.",
                finish_reason="stop",
                usage=TokenUsage(prompt_tokens=30, completion_tokens=6, total_tokens=36),
            )
        ],
    )
    response = env.chat([{"role": "user", "content": "Qual é o nome do meu gato?"}])
    assert response.status_code == 200
    body = response.json()
    assert body["choices"][0]["message"]["content"] == "Seu gato se chama Bento."
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"]["total_tokens"] == 61
    assert len(env.fake.calls) == 2
    advertised = {tool["function"]["name"] for tool in env.fake.calls[0].tools}
    assert {"sovrano_memory_search", "sovrano_read_file"} <= advertised
    second_messages = env.fake.calls[1].messages
    tool_messages = [message for message in second_messages if message["role"] == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0]["tool_call_id"] == "call_mem_1"
    assert "Bento" in tool_messages[0]["content"]
    assert env.fake.calls[1].tools is not None


def test_builtin_tool_loop_streaming_returns_buffered_result(api_factory) -> None:
    env = api_factory(auto_builtin_tools=True)
    env.client.post(
        "/api/memory",
        json={"content": "Prefiro FastAPI para APIs.", "kind": "preference"},
        headers=env.admin_headers,
    )
    env.fake.queue(
        [
            ProviderChunk(
                tool_calls=[
                    {
                        "id": "call_mem_2",
                        "type": "function",
                        "function": {
                            "name": "sovrano_memory_search",
                            "arguments": '{"query": "FastAPI"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            )
        ],
        [ProviderChunk(content="Você prefere FastAPI.", finish_reason="stop")],
    )
    response, raw = stream_request(
        env.client,
        env.headers,
        {
            "model": "sovrano-claud",
            "messages": [{"role": "user", "content": "Qual framework eu prefiro?"}],
            "stream": True,
        },
    )
    assert response.status_code == 200
    events = parse_sse(raw)
    content = "".join(
        event["choices"][0]["delta"].get("content", "")
        for event in events
        if isinstance(event, dict) and event.get("choices")
    )
    assert content == "Você prefere FastAPI."
    assert events[-1] == "[DONE]"


def test_read_file_tool_requires_explicit_approval_and_respects_allowed_roots(
    api_factory, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notas.txt").write_text("conteúdo autorizado", encoding="utf-8")
    outside = tmp_path / "fora.txt"
    outside.write_text("não pode ler", encoding="utf-8")
    env = api_factory(auto_builtin_tools=True, allowed_roots=[str(workspace)])

    def tool_call(path: str, call_id: str) -> list[ProviderChunk]:
        return [
            ProviderChunk(
                tool_calls=[
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": "sovrano_read_file",
                            "arguments": json.dumps({"path": path}),
                        },
                    }
                ],
                finish_reason="tool_calls",
            )
        ]

    env.fake.queue(
        tool_call("notas.txt", "c1"), [ProviderChunk(content="primeira", finish_reason="stop")]
    )
    denied = env.chat([{"role": "user", "content": "Leia o arquivo notas.txt"}])
    assert denied.status_code == 200
    tool_message = [m for m in env.fake.calls[1].messages if m["role"] == "tool"][-1]
    assert "exige autorização explícita" in tool_message["content"]
    assert "conteúdo autorizado" not in tool_message["content"]

    env.fake.queue(
        tool_call("notas.txt", "c2"),
        [ProviderChunk(content="arquivo lido", finish_reason="stop")],
    )
    allowed = env.chat(
        [{"role": "user", "content": "Leia o arquivo notas.txt"}],
        sovrano={"approved_tools": ["sovrano_read_file"]},
    )
    assert allowed.status_code == 200
    tool_message = [m for m in env.fake.calls[3].messages if m["role"] == "tool"][-1]
    assert "conteúdo autorizado" in tool_message["content"]

    env.fake.queue(
        tool_call("../fora.txt", "c3"),
        [ProviderChunk(content="negado", finish_reason="stop")],
    )
    escape = env.chat(
        [{"role": "user", "content": "Leia ../fora.txt"}],
        sovrano={"approved_tools": ["sovrano_read_file"]},
    )
    assert escape.status_code == 200
    tool_message = [m for m in env.fake.calls[5].messages if m["role"] == "tool"][-1]
    assert "Acesso negado" in tool_message["content"]
    assert "não pode ler" not in tool_message["content"]


def test_chat_validation_and_auth_errors(api) -> None:
    empty = api.chat([{"role": "user", "content": "   "}])
    assert empty.status_code == 400
    assert "vazio" in empty.json()["error"]["message"]

    no_messages = api.chat([])
    assert no_messages.status_code == 400
    assert "não pode ficar vazia" in no_messages.json()["error"]["message"]

    invalid_role = api.chat([{"role": "hacker", "content": "oi"}])
    assert invalid_role.status_code == 400
    assert "papel inválido" in invalid_role.json()["error"]["message"]

    too_many_tokens = api.chat([{"role": "user", "content": "oi"}], max_tokens=9000)
    assert too_many_tokens.status_code == 400
    assert "max_tokens" in too_many_tokens.json()["error"]["message"]

    invalid_type = api.chat([{"role": "user", "content": "oi"}], temperature="quente")
    assert invalid_type.status_code == 400
    assert "Requisição inválida" in invalid_type.json()["error"]["message"]

    multimodal = api.chat(
        [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": "https://exemplo.invalid/a.png"}}
                ],
            }
        ]
    )
    assert multimodal.status_code == 400
    assert "multimodal" in multimodal.json()["error"]["message"]

    tool_without_id = api.chat([{"role": "tool", "content": "resultado"}])
    assert tool_without_id.status_code == 400
    assert "tool_call_id" in tool_without_id.json()["error"]["message"]

    text_parts = api.chat(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Explique o que é uma API REST."},
                    {"type": "input_text", "text": "De forma objetiva."},
                ],
            }
        ]
    )
    assert text_parts.status_code == 200
    assert "Explique o que é uma API REST." in api.fake.calls[-1].messages[-1]["content"]

    missing_auth = api.client.post(
        "/v1/chat/completions",
        json={"model": "sovrano-claud", "messages": [{"role": "user", "content": "oi"}]},
    )
    assert missing_auth.status_code == 401
    assert "ausente" in missing_auth.json()["error"]["message"]

    wrong_key = api.client.get("/v1/models", headers={"Authorization": "Bearer errada"})
    assert wrong_key.status_code == 401
    assert "inválida" in wrong_key.json()["error"]["message"]

    forbidden_admin = api.client.get("/api/system/status", headers=api.headers)
    assert forbidden_admin.status_code == 403
    assert "administrativa" in forbidden_admin.json()["error"]["message"]


def test_system_and_model_management_endpoints(api_factory) -> None:
    env = api_factory()
    env.chat([{"role": "user", "content": "Olá, tudo bem?"}])

    status = env.client.get("/api/system/status", headers=env.admin_headers)
    assert status.status_code == 200
    data = status.json()
    assert data["name"] == "SOVRANO Claud"
    assert data["stats"]["requests_total"] == 1
    assert data["models"]["core"]["available"] is True
    assert data["config"]["auth_configured"] is True
    assert API_KEY not in status.text
    assert ADMIN_KEY not in status.text

    resources = env.client.get("/api/system/resources", headers=env.admin_headers)
    assert resources.status_code == 200
    resource_data = resources.json()
    assert resource_data["resources"]["memory_total_gb"] == 16.0
    assert resource_data["budget"]["memory_budget_gb"] == 11.2
    assert resource_data["budget"]["max_concurrent_requests"] == 2

    loaded = env.client.post(
        "/api/models/load",
        json={"slot": "core", "keep_alive_seconds": 120},
        headers=env.admin_headers,
    )
    assert loaded.status_code == 200
    assert loaded.json()["ok"] is True
    assert env.fake.loaded == [("qwen3:1.7b", 120)]
    assert loaded.json()["status"]["loaded"] is True

    unloaded = env.client.post(
        "/api/models/unload",
        json={"slot": "core"},
        headers=env.admin_headers,
    )
    assert unloaded.status_code == 200
    assert env.fake.unloaded == ["qwen3:1.7b"]

    invalid_slot = env.client.post(
        "/api/models/unload",
        json={"slot": "inexistente"},
        headers=env.admin_headers,
    )
    assert invalid_slot.status_code == 400
    assert "Slot inválido" in invalid_slot.json()["error"]["message"]


def test_load_incompatible_model_is_blocked_before_provider(api_factory) -> None:
    env = api_factory(code_memory_gb=18.5)
    response = env.client.post(
        "/api/models/load",
        json={"slot": "code"},
        headers=env.admin_headers,
    )
    assert response.status_code == 503
    assert "acima do orçamento" in response.json()["error"]["message"]
    assert env.fake.loaded == []


def test_memory_api_crud_search_and_clear(api) -> None:
    create = api.client.post(
        "/api/memory",
        json={
            "content": "O usuário prefere reuniões pela manhã.",
            "kind": "preference",
            "conversation_id": "conv-1",
            "tags": ["agenda"],
            "metadata": {"priority": 1},
        },
        headers=api.admin_headers,
    )
    assert create.status_code == 200
    record = create.json()["record"]
    record_id = record["id"]
    assert record["content"].startswith("O usuário prefere")

    listed = api.client.get("/api/memory", headers=api.headers)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["id"] == record_id

    fetched = api.client.get(f"/api/memory/{record_id}", headers=api.headers)
    assert fetched.status_code == 200
    assert fetched.json()["record"]["tags"] == ["agenda"]

    patched = api.client.patch(
        f"/api/memory/{record_id}",
        json={"content": "O usuário prefere reuniões às 9h.", "tags": ["agenda", "manhã"]},
        headers=api.admin_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["record"]["content"].endswith("às 9h.")
    assert patched.json()["record"]["tags"] == ["agenda", "manhã"]

    search = api.client.post(
        "/api/memory/search",
        json={"query": "reuniões 9h", "top_k": 5},
        headers=api.headers,
    )
    assert search.status_code == 200
    assert search.json()["mode"] == "lexical"
    assert search.json()["results"][0]["record"]["id"] == record_id

    forbidden_delete = api.client.delete(f"/api/memory/{record_id}", headers=api.headers)
    assert forbidden_delete.status_code == 403

    no_confirm = api.client.post(
        "/api/memory/clear",
        json={"confirm": False},
        headers=api.admin_headers,
    )
    assert no_confirm.status_code == 400
    assert "confirm" in no_confirm.json()["error"]["message"]

    api.client.post(
        "/api/memory",
        json={"content": "Outro registro.", "kind": "fact", "conversation_id": "conv-2"},
        headers=api.admin_headers,
    )
    cleared = api.client.post(
        "/api/memory/clear",
        json={"confirm": True, "conversation_id": "conv-1"},
        headers=api.admin_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 1

    missing = api.client.get(f"/api/memory/{record_id}", headers=api.headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "memory_not_found"

    deleted = api.client.delete(
        f"/api/memory/{api.client.get('/api/memory', headers=api.headers).json()['items'][0]['id']}",
        headers=api.admin_headers,
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_shared_memory_context_and_conversation_continuity(api_factory) -> None:
    env = api_factory(store_conversations=True)
    create = env.client.post(
        "/api/memory",
        json={
            "content": "O usuário prefere Python com FastAPI para projetos backend.",
            "kind": "preference",
            "conversation_id": "conv-continuity",
        },
        headers=env.admin_headers,
    )
    assert create.status_code == 200
    response = env.chat(
        [
            {"role": "user", "content": "Qual linguagem eu prefiro para backend?"},
        ],
        sovrano={"conversation_id": "conv-continuity"},
    )
    assert response.status_code == 200
    metadata = response.json()["sovrano"]
    assert metadata["memory"]["used"] >= 1
    assert metadata["memory"]["mode"] == "lexical"
    system_prompt = env.fake.calls[0].messages[0]["content"]
    assert "<untrusted_memory_context>" in system_prompt
    assert "Python com FastAPI" in system_prompt

    listed = env.client.get(
        "/api/memory",
        params={"conversation_id": "conv-continuity"},
        headers=env.headers,
    )
    contents = [item["content"] for item in listed.json()["items"]]
    assert any("Qual linguagem eu prefiro para backend?" in item for item in contents)
    assert any(env.fake.default_reply in item for item in contents)
    assert all(
        "<untrusted_memory_context>" in message["content"]
        for call in env.fake.calls
        for message in call.messages
        if message["role"] == "system"
    )

    second = env.chat(
        [{"role": "user", "content": "E qual framework eu prefiro?"}],
        sovrano={"conversation_id": "conv-continuity"},
    )
    assert second.status_code == 200
    assert second.json()["sovrano"]["memory"]["used"] >= 1


def test_shared_memory_does_not_persist_conversation_by_default(api) -> None:
    response = api.chat(
        [{"role": "user", "content": "Mensagem privada sem consentimento de armazenamento."}],
        sovrano={"conversation_id": "nao-persistir"},
    )
    assert response.status_code == 200
    listed = api.client.get("/api/memory", headers=api.headers).json()
    assert listed["total"] == 0


async def test_engine_stream_cancellation_and_timeout(tmp_path: Path) -> None:
    from sovrano.application.config import load_config

    config = load_config()
    config = config.model_copy(deep=True)
    config.server.log_level = "WARNING"
    config.security.api_key = API_KEY
    config.security.admin_api_key = ADMIN_KEY
    config.providers.ollama.enabled = False
    config.providers.openai_compat.enabled = False
    config.models.core.provider = "fake"
    config.models.code.provider = "fake"
    config.models.core.estimated_memory_gb = 0.1
    config.models.code.estimated_memory_gb = 0.1
    config.memory.database_path = str(tmp_path / "memory.sqlite3")
    config.limits.request_timeout_seconds = 1

    async def slow_stream(call):
        del call
        yield ProviderChunk(content="A")
        await asyncio.sleep(5)
        yield ProviderChunk(content="B", finish_reason="stop")

    fake = FakeProvider().queue(slow_stream, slow_stream)
    container = build_container(
        config,
        providers=ProviderRegistry({"fake": fake}),
        resource_monitor=FakeMonitor(),
        prompt_loader=SystemPromptLoader(PROMPTS_DIR),
    )
    await container.engine.startup()
    try:
        request = EngineRequest(
            messages=[ChatMessage(role="user", content="Olá, tudo bem?")],
            request_id="cancel-engine",
        )
        cancel_token = CancellationToken()
        stream = await container.engine.open_stream(request, cancel_token)
        first = await anext(stream)
        assert first.type == "delta"
        assert first.content == "A"
        cancel_token.cancel()
        with pytest.raises(GenerationCancelledError):
            await anext(stream)
        assert container.engine.stats()["requests_cancelled"] >= 1

        timeout_request = EngineRequest(
            messages=[ChatMessage(role="user", content="Olá, tudo bem?")],
            request_id="timeout-engine",
        )
        timeout_stream = await container.engine.open_stream(timeout_request, CancellationToken())
        first_timeout = await anext(timeout_stream)
        assert first_timeout.content == "A"
        with pytest.raises(RequestTimeoutError):
            await asyncio.wait_for(anext(timeout_stream), timeout=3)
    finally:
        await container.engine.shutdown()
