# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MessageRole = Literal["system", "user", "assistant", "tool"]
RouteName = Literal["core", "code", "collaboration"]
SlotName = Literal["core", "code"]


class ChatMessage(BaseModel):
    role: MessageRole
    content: str = ""
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

    def to_provider_message(self) -> dict[str, Any]:
        message: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.name:
            message["name"] = self.name
        if self.tool_call_id:
            message["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        return message


class GenerationOptions(BaseModel):
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    top_k: int | None = Field(default=None, ge=0, le=1000)
    max_tokens: int = Field(default=2048, ge=1)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    stop: list[str] | None = None
    seed: int | None = None
    num_ctx: int | None = None


class EngineRequest(BaseModel):
    messages: list[ChatMessage]
    options: GenerationOptions = Field(default_factory=GenerationOptions)
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any | None = None
    user: str | None = None
    conversation_id: str | None = None
    use_memory: bool = True
    approved_tools: list[str] = Field(default_factory=list)
    authorize_checks: bool = False
    route_strategy: str | None = None
    request_id: str | None = None


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @classmethod
    def from_counts(cls, prompt_tokens: int | None, completion_tokens: int | None) -> TokenUsage:
        prompt = prompt_tokens or 0
        completion = completion_tokens or 0
        return cls(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
        )


class ProviderChunk(BaseModel):
    content: str = ""
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    finish_reason: str | None = None
    usage: TokenUsage | None = None


class TaskProfile(BaseModel):
    code_score: float = Field(ge=0, le=1)
    general_score: float = Field(ge=0, le=1)
    reasoning_score: float = Field(ge=0, le=1)
    collaboration_score: float = Field(ge=0, le=1)
    complexity_score: float = Field(ge=0, le=1)
    tool_need_score: float = Field(ge=0, le=1)
    language: str = "pt-BR"
    context_inherited: bool = False
    signals: dict[str, float] = Field(default_factory=dict)


class RoutingDecision(BaseModel):
    requested_strategy: str
    route: RouteName
    engines: list[SlotName]
    reason: str
    profile: TaskProfile


class ModelAvailability(BaseModel):
    slot: SlotName
    display_name: str
    provider: str
    provider_model: str
    configured: bool
    provider_available: bool
    installed: bool
    loaded: bool
    compatible: bool
    available: bool
    estimated_memory_gb: float
    context_window: int
    reason: str | None = None
    fallback_configured: bool = False


class ResourceSnapshot(BaseModel):
    os: str
    os_version: str
    architecture: str
    cpu_model: str
    cpu_cores: int
    cpu_threads: int
    cpu_percent: float
    memory_total_gb: float
    memory_available_gb: float
    memory_used_gb: float
    disk_path: str
    disk_free_gb: float
    disk_total_gb: float
    gpus: list[dict[str, Any]] = Field(default_factory=list)
    python_version: str


class MemoryRecord(BaseModel):
    id: str
    content: str
    kind: str = "fact"
    source: str | None = None
    conversation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str
    expires_at: str | None = None


class MemorySearchHit(BaseModel):
    record: MemoryRecord
    score: float
    lexical_score: float = 0.0
    vector_score: float | None = None


class EngineResult(BaseModel):
    content: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    finish_reason: str = "stop"
    usage: TokenUsage = Field(default_factory=TokenUsage)
    metadata: dict[str, Any] = Field(default_factory=dict)


class StreamEvent(BaseModel):
    type: Literal["delta", "final", "error"] = "delta"
    content: str = ""
    finish_reason: str | None = None
    usage: TokenUsage | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: dict[str, Any] | None = None
