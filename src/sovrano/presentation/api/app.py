# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sovrano.application.config import AppConfig, load_config
from sovrano.domain.errors import SovranoError
from sovrano.presentation.api.bootstrap import Container, build_container, ensure_database_directory
from sovrano.presentation.api.routes import chat, memory, system
from sovrano.version import VERSION

logger = logging.getLogger(__name__)


def _configure_logging(level: str) -> None:
    numeric = getattr(logging, level.upper(), None)
    if not isinstance(numeric, int):
        numeric = logging.INFO
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(SovranoError)
    async def handle_sovrano_error(request: Request, exc: SovranoError) -> JSONResponse:
        log = logger.warning if exc.status_code < 500 else logger.error
        # Mensagens dos provedores podem conter dados da requisição.
        log(
            "Erro tratado path=%s status=%s code=%s",
            request.url.path,
            exc.status_code,
            exc.code,
        )
        return JSONResponse(exc.to_payload(), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details: list[str] = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            details.append(f"{location}: {error.get('msg', 'valor inválido')}")
        message = "Requisição inválida: " + "; ".join(details[:5])
        logger.warning("Validação falhou path=%s", request.url.path)
        return JSONResponse(
            {
                "error": {
                    "message": message,
                    "type": "invalid_request_error",
                    "code": "validation_error",
                    "param": None,
                }
            },
            status_code=400,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Erro inesperado path=%s", request.url.path)
        return JSONResponse(
            {
                "error": {
                    "message": "Erro interno inesperado no servidor.",
                    "type": "server_error",
                    "code": "internal_error",
                    "param": None,
                }
            },
            status_code=500,
        )


def create_app(
    config: AppConfig | None = None,
    *,
    container: Container | None = None,
) -> FastAPI:
    resolved_config = container.config if container is not None else (config or load_config())
    _configure_logging(resolved_config.server.log_level)
    if container is None:
        ensure_database_directory(resolved_config)
        container = build_container(resolved_config)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await container.engine.startup()
        try:
            yield
        finally:
            await container.engine.shutdown()

    docs_enabled = resolved_config.server.docs_enabled
    app = FastAPI(
        title="SOVRANO Claud",
        description=(
            "SOVRANO Claud — Unified Artificial Intelligence Engine. "
            "API compatível com OpenAI expondo a identidade unificada 'sovrano-claud'."
        ),
        version=VERSION,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.container = container
    if resolved_config.server.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_config.server.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-API-Key"],
            expose_headers=["X-Sovrano-Request-Id"],
        )
    _register_exception_handlers(app)
    app.include_router(system.router)
    app.include_router(chat.router)
    app.include_router(memory.router)
    return app


def get_app() -> FastAPI:
    return create_app()
