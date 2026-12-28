# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from sovrano.application.memory.service import SharedMemoryService
from sovrano.domain.errors import SovranoError
from sovrano.presentation.api.dependencies import get_container, require_admin, require_api
from sovrano.presentation.api.schemas import (
    MemoryClearRequest,
    MemoryCreateRequest,
    MemorySearchRequest,
    MemoryUpdateRequest,
)

router = APIRouter(prefix="/api/memory", tags=["memory"])


def _memory_service(container=Depends(get_container)) -> SharedMemoryService:
    return container.memory


def _not_found(record_id: str) -> SovranoError:
    return SovranoError(
        f"Registro de memória não encontrado: '{record_id}'.",
        code="memory_not_found",
        error_type="not_found_error",
        status_code=404,
    )


@router.get("")
async def list_memory(
    _: None = Depends(require_api),
    memory: SharedMemoryService = Depends(_memory_service),
    kind: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    records = await memory.list(
        kind=kind,
        conversation_id=conversation_id,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [record.model_dump() for record in records],
        "count": len(records),
        "total": await memory.count(),
    }


@router.post("")
async def create_memory(
    payload: MemoryCreateRequest,
    _: None = Depends(require_admin),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    record = await memory.add(
        content=payload.content,
        kind=payload.kind,
        source=payload.source,
        conversation_id=payload.conversation_id,
        tags=payload.tags,
        metadata=payload.metadata,
        expires_at=payload.expires_at,
    )
    return {"record": record.model_dump()}


@router.post("/search")
async def search_memory(
    payload: MemorySearchRequest,
    _: None = Depends(require_api),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    hits, mode = await memory.search(
        payload.query,
        top_k=payload.top_k,
        kind=payload.kind,
        conversation_id=payload.conversation_id,
    )
    return {
        "mode": mode,
        "query": payload.query,
        "results": [hit.model_dump() for hit in hits],
        "count": len(hits),
    }


@router.post("/clear")
async def clear_memory(
    payload: MemoryClearRequest,
    _: None = Depends(require_admin),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    deleted = await memory.clear(
        confirm=payload.confirm,
        kind=payload.kind,
        conversation_id=payload.conversation_id,
    )
    return {"ok": True, "deleted": deleted}


@router.get("/{record_id}")
async def get_memory(
    record_id: str,
    _: None = Depends(require_api),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    record = await memory.get(record_id)
    if record is None:
        raise _not_found(record_id)
    return {"record": record.model_dump()}


@router.patch("/{record_id}")
async def update_memory(
    record_id: str,
    payload: MemoryUpdateRequest,
    _: None = Depends(require_admin),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    fields = payload.model_fields_set
    record = await memory.update(
        record_id,
        content=payload.content if "content" in fields else None,
        kind=payload.kind if "kind" in fields else None,
        tags=payload.tags if "tags" in fields else None,
        metadata=payload.metadata if "metadata" in fields else None,
        expires_at=payload.expires_at if "expires_at" in fields else None,
    )
    if record is None:
        raise _not_found(record_id)
    return {"record": record.model_dump()}


@router.delete("/{record_id}")
async def delete_memory(
    record_id: str,
    _: None = Depends(require_admin),
    memory: SharedMemoryService = Depends(_memory_service),
) -> dict[str, Any]:
    deleted = await memory.delete(record_id)
    if not deleted:
        raise _not_found(record_id)
    return {"ok": True, "id": record_id, "deleted": True}
