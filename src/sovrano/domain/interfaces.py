# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from sovrano.domain.entities import (
    GenerationOptions,
    MemoryRecord,
    ProviderChunk,
    ResourceSnapshot,
)


class InferenceProvider(Protocol):
    name: str

    def chat_stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        options: GenerationOptions,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[ProviderChunk]: ...

    async def list_models(self) -> list[str]: ...

    async def running_models(self) -> list[str]: ...

    async def load_model(self, model: str, keep_alive_seconds: int) -> None: ...

    async def unload_model(self, model: str) -> None: ...

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]: ...

    async def close(self) -> None: ...


class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class ResourceMonitor(Protocol):
    def snapshot(self) -> ResourceSnapshot: ...


class MemoryRepository(Protocol):
    def add(self, record: MemoryRecord) -> MemoryRecord: ...

    def get(self, record_id: str) -> MemoryRecord | None: ...

    def list(
        self,
        *,
        kind: str | None = None,
        conversation_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MemoryRecord]: ...

    def update(self, record: MemoryRecord) -> MemoryRecord | None: ...

    def delete(self, record_id: str) -> bool: ...

    def delete_filtered(
        self, *, kind: str | None = None, conversation_id: str | None = None
    ) -> int: ...

    def search_fts(
        self,
        query: str,
        *,
        kind: str | None = None,
        conversation_id: str | None = None,
        limit: int = 100,
    ) -> list[tuple[MemoryRecord, float]]: ...

    def get_embeddings(self) -> dict[str, list[float]]: ...

    def set_embedding(self, record_id: str, vector: list[float], model: str) -> None: ...

    def delete_embedding(self, record_id: str) -> None: ...

    def count(self) -> int: ...

    def purge_expired(self) -> int: ...

    def close(self) -> None: ...
