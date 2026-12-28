# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from sovrano.application.orchestration.engine import SovranoEngine
from sovrano.application.orchestration.generation import GenerationManager
from sovrano.presentation.api.dependencies import (
    get_container,
    get_engine,
    get_generations,
    require_admin,
    require_api,
)
from sovrano.presentation.api.schemas import LoadModelRequest, UnloadModelRequest
from sovrano.version import VERSION

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(engine: SovranoEngine = Depends(get_engine)) -> dict[str, Any]:
    summary = await engine.health_summary()
    return {
        **summary,
        "version": VERSION,
        "checks": {
            "api": "ok",
            "models_available": summary["models_available"],
        },
    }


@router.get("/api/system/status")
async def system_status(
    _: None = Depends(require_admin),
    engine: SovranoEngine = Depends(get_engine),
) -> dict[str, Any]:
    return await engine.system_status()


@router.get("/api/system/resources")
async def system_resources(
    _: None = Depends(require_admin),
    container=Depends(get_container),
) -> dict[str, Any]:
    snapshot = container.monitor.snapshot()
    config = container.config
    return {
        "resources": snapshot.model_dump(),
        "budget": {
            "max_concurrent_requests": config.resources.max_concurrent_requests,
            "enforce_memory_budget": config.resources.enforce_memory_budget,
            "memory_budget_fraction": config.resources.memory_budget_fraction,
            "memory_budget_gb": round(
                snapshot.memory_total_gb * config.resources.memory_budget_fraction, 2
            ),
            "idle_unload_seconds": config.resources.idle_unload_seconds,
        },
    }


@router.get("/api/models/status")
async def models_status(
    _: None = Depends(require_admin),
    engine: SovranoEngine = Depends(get_engine),
) -> dict[str, Any]:
    return {"models": await engine.model_status()}


@router.post("/api/models/load")
async def load_model(
    payload: LoadModelRequest,
    _: None = Depends(require_admin),
    engine: SovranoEngine = Depends(get_engine),
) -> dict[str, Any]:
    return await engine.load_model(payload.slot, payload.keep_alive_seconds)


@router.post("/api/models/unload")
async def unload_model(
    payload: UnloadModelRequest,
    _: None = Depends(require_admin),
    engine: SovranoEngine = Depends(get_engine),
) -> dict[str, Any]:
    return await engine.unload_model(payload.slot)


@router.get("/api/generations")
async def active_generations(
    _: None = Depends(require_admin),
    generations: GenerationManager = Depends(get_generations),
) -> dict[str, Any]:
    return {
        "active_count": generations.active_count(),
        "request_ids": generations.active_ids(),
    }


@router.post("/api/generations/{request_id}/cancel")
async def cancel_generation_admin(
    request_id: str,
    _: None = Depends(require_api),
    generations: GenerationManager = Depends(get_generations),
) -> dict[str, Any]:
    cancelled = generations.cancel(request_id)
    return {
        "ok": cancelled,
        "request_id": request_id,
        "message": "Cancelamento solicitado." if cancelled else "Requisição ativa não encontrada.",
    }
