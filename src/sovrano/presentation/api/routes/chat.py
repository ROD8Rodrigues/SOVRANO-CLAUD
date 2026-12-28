# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, StreamingResponse

from sovrano.application.orchestration.engine import SovranoEngine
from sovrano.application.orchestration.generation import GenerationManager
from sovrano.domain.errors import GenerationCancelledError, SovranoError
from sovrano.presentation.api.dependencies import (
    get_container,
    get_engine,
    get_generations,
    require_api,
)
from sovrano.presentation.api.schemas import ChatCompletionRequest, build_engine_request
from sovrano.presentation.api.serializers import (
    chat_completion_response,
    completion_timestamps,
    sse_data,
    stream_chunk,
    stream_event_to_chunk_payloads,
    usage_chunk,
)
from sovrano.version import PUBLIC_MODEL_ID, VERSION

logger = logging.getLogger(__name__)

router = APIRouter(tags=["openai"])

REQUEST_ID_HEADER = "X-Sovrano-Request-Id"
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _model_entry(config) -> dict[str, Any]:
    identity = config.identity
    return {
        "id": PUBLIC_MODEL_ID,
        "object": "model",
        "created": int(time.time()),
        "owned_by": identity.organization,
        "name": identity.name,
        "version": VERSION,
        "category": identity.category,
        "language": identity.language,
        "description": (
            "Modelo unificado SOVRANO Claud: roteamento inteligente entre SOVRANO Core "
            "e SOVRANO Code sob uma única identidade pública."
        ),
        "sovrano": {
            "organization": identity.organization,
            "developer": identity.developer,
            "year": identity.year,
            "slogan": identity.slogan,
            "copyright": identity.copyright_notice,
            "engines": ["SOVRANO Core", "SOVRANO Code"],
        },
    }


@router.get("/v1/models")
async def list_models(
    _: None = Depends(require_api),
    container=Depends(get_container),
) -> dict[str, Any]:
    return {"object": "list", "data": [_model_entry(container.config)]}


@router.post("/v1/chat/completions")
async def chat_completions(
    payload: ChatCompletionRequest,
    _: None = Depends(require_api),
    engine: SovranoEngine = Depends(get_engine),
    generations: GenerationManager = Depends(get_generations),
    container=Depends(get_container),
):
    config = container.config
    engine_request = build_engine_request(
        payload,
        public_model_id=PUBLIC_MODEL_ID,
        max_tokens_default=config.limits.max_tokens_default,
        max_tokens_limit=config.limits.max_tokens_limit,
        max_context_window=max(
            config.models.core.context_window, config.models.code.context_window
        ),
    )
    request_id, token = generations.register()
    engine_request = engine_request.model_copy(update={"request_id": request_id})
    completion_id, created = completion_timestamps()
    completion_id = f"chatcmpl-{request_id}"

    if not payload.stream:
        try:
            result = await engine.complete(engine_request, token)
        finally:
            generations.unregister(request_id)
        response = chat_completion_response(
            result,
            completion_id=completion_id,
            created=created,
        )
        return JSONResponse(response, headers={REQUEST_ID_HEADER: request_id})

    try:
        events = await engine.open_stream(engine_request, token)
    except BaseException:
        generations.unregister(request_id)
        raise

    include_usage = bool(payload.stream_options and payload.stream_options.include_usage)

    async def event_generator() -> AsyncIterator[str]:
        try:
            yield sse_data(
                stream_chunk(
                    completion_id=completion_id,
                    created=created,
                    delta={"role": "assistant", "content": ""},
                )
            )
            async for event in events:
                for chunk in stream_event_to_chunk_payloads(
                    event,
                    completion_id=completion_id,
                    created=created,
                ):
                    yield sse_data(chunk)
                if event.type == "final" and include_usage and event.usage is not None:
                    yield sse_data(
                        usage_chunk(
                            completion_id=completion_id,
                            created=created,
                            usage=event.usage,
                        )
                    )
            yield sse_data("[DONE]")
        except asyncio.CancelledError:
            token.cancel()
            raise
        except GenerationCancelledError:
            logger.info("Streaming cancelado request_id=%s", request_id)
            yield sse_data(
                {
                    "error": {
                        "message": "Geração cancelada.",
                        "type": "cancelled",
                        "code": "generation_cancelled",
                        "param": None,
                    }
                }
            )
            yield sse_data("[DONE]")
        except SovranoError as exc:
            logger.warning(
                "Erro durante streaming request_id=%s code=%s",
                request_id,
                exc.code,
            )
            yield sse_data(exc.to_payload())
            yield sse_data("[DONE]")
        except Exception:
            logger.exception("Erro inesperado durante streaming request_id=%s", request_id)
            yield sse_data(
                {
                    "error": {
                        "message": "Erro interno durante a geração em streaming.",
                        "type": "server_error",
                        "code": "internal_error",
                        "param": None,
                    }
                }
            )
            yield sse_data("[DONE]")
        finally:
            generations.unregister(request_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={**SSE_HEADERS, REQUEST_ID_HEADER: request_id},
    )


@router.post("/v1/chat/completions/{request_id}/cancel")
async def cancel_generation(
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
