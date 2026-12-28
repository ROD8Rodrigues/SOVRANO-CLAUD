# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from sovrano.domain.entities import ChatMessage, EngineRequest, GenerationOptions
from sovrano.domain.errors import ValidationError
from sovrano.version import PUBLIC_MODEL_ID


class SovranoOptions(BaseModel):
    model_config = ConfigDict(extra="ignore")

    memory: bool = True
    conversation_id: str | None = None
    context_window: int | None = Field(default=None, ge=512, le=1048576)
    approved_tools: list[str] = Field(default_factory=list)
    authorize_checks: bool = False


class StreamOptions(BaseModel):
    include_usage: bool = False


class ChatMessageInput(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = PUBLIC_MODEL_ID
    messages: list[ChatMessageInput] = Field(default_factory=list)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    top_k: int | None = Field(default=None, ge=0, le=1000)
    max_tokens: int | None = Field(default=None, ge=1)
    max_completion_tokens: int | None = Field(default=None, ge=1)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    stop: str | list[str] | None = None
    seed: int | None = None
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any | None = None
    user: str | None = None
    stream_options: StreamOptions | None = None
    sovrano: SovranoOptions = Field(default_factory=SovranoOptions)


class LoadModelRequest(BaseModel):
    slot: str
    keep_alive_seconds: int | None = Field(default=None, ge=0, le=86400)


class UnloadModelRequest(BaseModel):
    slot: str


class MemoryCreateRequest(BaseModel):
    content: str
    kind: str = "fact"
    source: str | None = None
    conversation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    expires_at: str | None = None


class MemoryUpdateRequest(BaseModel):
    content: str | None = None
    kind: str | None = None
    tags: list[str] | None = None
    metadata: dict[str, Any] | None = None
    expires_at: str | None = None


class MemorySearchRequest(BaseModel):
    query: str
    top_k: int | None = Field(default=None, ge=1, le=50)
    kind: str | None = None
    conversation_id: str | None = None


class MemoryClearRequest(BaseModel):
    confirm: bool = False
    kind: str | None = None
    conversation_id: str | None = None


def _normalize_content(content: str | list[dict[str, Any]] | None, index: int) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for part in content:
        if not isinstance(part, dict):
            raise ValidationError(f"Mensagem {index}: parte de conteúdo inválida.")
        part_type = part.get("type")
        if part_type in {"text", "input_text"} and isinstance(part.get("text"), str):
            parts.append(part["text"])
            continue
        raise ValidationError(
            f"Mensagem {index}: conteúdo multimodal ('{part_type}') não é suportado pelos "
            "modelos configurados. Envie apenas texto."
        )
    return "\n".join(parts)


def build_engine_request(
    payload: ChatCompletionRequest,
    *,
    public_model_id: str,
    max_tokens_default: int,
    max_tokens_limit: int,
    max_context_window: int,
) -> EngineRequest:
    if payload.model.strip() != public_model_id:
        from sovrano.domain.errors import SovranoError

        raise SovranoError(
            f"Modelo público não encontrado: '{payload.model}'. Este endpoint expõe somente "
            f"a identidade unificada '{public_model_id}'.",
            code="model_not_found",
            error_type="invalid_request_error",
            status_code=404,
        )
    if not payload.messages:
        raise ValidationError("A lista de mensagens não pode ficar vazia.")
    messages: list[ChatMessage] = []
    for index, message in enumerate(payload.messages):
        role = message.role.strip().lower()
        if role not in {"system", "user", "assistant", "tool"}:
            raise ValidationError(
                f"Mensagem {index}: papel inválido '{message.role}'. Use system, user, assistant ou tool."
            )
        content = _normalize_content(message.content, index)
        if role == "tool" and not message.tool_call_id:
            raise ValidationError(f"Mensagem {index}: mensagens de ferramenta exigem tool_call_id.")
        if role != "assistant" and not content.strip() and role != "tool":
            raise ValidationError(f"Mensagem {index}: conteúdo vazio não é permitido.")
        messages.append(
            ChatMessage(
                role=role,  # type: ignore[arg-type]
                content=content,
                name=message.name,
                tool_call_id=message.tool_call_id,
                tool_calls=message.tool_calls,
            )
        )
    requested_max_tokens = payload.max_tokens or payload.max_completion_tokens or max_tokens_default
    if requested_max_tokens > max_tokens_limit:
        raise ValidationError(
            f"max_tokens={requested_max_tokens} excede o limite máximo permitido de "
            f"{max_tokens_limit}."
        )
    if payload.sovrano.context_window and payload.sovrano.context_window > max_context_window:
        raise ValidationError(
            f"sovrano.context_window={payload.sovrano.context_window} excede o contexto máximo "
            f"configurado de {max_context_window} tokens."
        )
    stop = payload.stop
    if isinstance(stop, str):
        stop = [stop]
    options = GenerationOptions(
        temperature=payload.temperature,
        top_p=payload.top_p,
        top_k=payload.top_k,
        max_tokens=requested_max_tokens,
        presence_penalty=payload.presence_penalty,
        frequency_penalty=payload.frequency_penalty,
        stop=stop,
        seed=payload.seed,
        num_ctx=payload.sovrano.context_window,
    )
    return EngineRequest(
        messages=messages,
        options=options,
        tools=payload.tools,
        tool_choice=payload.tool_choice,
        user=payload.user,
        conversation_id=payload.sovrano.conversation_id,
        use_memory=payload.sovrano.memory,
        approved_tools=payload.sovrano.approved_tools,
        authorize_checks=payload.sovrano.authorize_checks,
    )
