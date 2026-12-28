# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from starlette.requests import Request

from sovrano.application.orchestration.engine import SovranoEngine
from sovrano.application.orchestration.generation import GenerationManager
from sovrano.application.tools.registry import ToolRegistry
from sovrano.infrastructure.security.auth import AuthGuard


def get_container(request: Request):
    return request.app.state.container


async def require_api(request: Request) -> None:
    container = get_container(request)
    auth: AuthGuard = container.auth
    await auth.require_api(request)


async def require_admin(request: Request) -> None:
    container = get_container(request)
    auth: AuthGuard = container.auth
    await auth.require_admin(request)


def get_engine(request: Request) -> SovranoEngine:
    return get_container(request).engine


def get_generations(request: Request) -> GenerationManager:
    return get_container(request).generations


def get_tools(request: Request) -> ToolRegistry:
    return get_container(request).tools
