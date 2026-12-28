# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sovrano.application.config import AppConfig, resolve_path
from sovrano.application.memory.service import ProviderEmbeddingAdapter, SharedMemoryService
from sovrano.application.orchestration.engine import SovranoEngine
from sovrano.application.orchestration.generation import GenerationManager
from sovrano.application.system_prompt import SystemPromptLoader
from sovrano.application.tools.registry import ToolRegistry, build_tool_registry
from sovrano.domain.errors import ConfigurationError
from sovrano.domain.interfaces import ResourceMonitor
from sovrano.infrastructure.inference.registry import ProviderRegistry, build_provider_registry
from sovrano.infrastructure.monitoring.resources import SystemResourceMonitor
from sovrano.infrastructure.persistence.sqlite_memory import SqliteMemoryRepository
from sovrano.infrastructure.security.auth import AuthGuard


@dataclass
class Container:
    config: AppConfig
    providers: ProviderRegistry
    memory: SharedMemoryService
    monitor: ResourceMonitor
    tools: ToolRegistry
    engine: SovranoEngine
    generations: GenerationManager
    auth: AuthGuard


def _build_embedder(config: AppConfig, providers: ProviderRegistry):
    embedding_provider = config.memory.embedding_provider
    if embedding_provider == "none":
        return None
    if not providers.has(embedding_provider):
        raise ConfigurationError(
            f"memory.embedding_provider='{embedding_provider}' exige que o provedor "
            f"'{embedding_provider}' esteja habilitado em providers."
        )
    if not config.memory.embedding_model.strip():
        raise ConfigurationError(
            "memory.embedding_model é obrigatório quando memory.embedding_provider não é 'none'."
        )
    return ProviderEmbeddingAdapter(
        providers.get(embedding_provider),
        config.memory.embedding_model.strip(),
    )


def build_container(
    config: AppConfig,
    *,
    providers: ProviderRegistry | None = None,
    memory_service: SharedMemoryService | None = None,
    resource_monitor: ResourceMonitor | None = None,
    tools: ToolRegistry | None = None,
    prompt_loader: SystemPromptLoader | None = None,
) -> Container:
    registry = providers or build_provider_registry(config)
    monitor = resource_monitor or SystemResourceMonitor()
    if memory_service is None:
        database_path = resolve_path(config.memory.database_path)
        repository = SqliteMemoryRepository(database_path)
        memory_service = SharedMemoryService(
            repository,
            config.memory,
            embedder=_build_embedder(config, registry),
        )
    tool_registry = tools or build_tool_registry(config, memory_service)
    engine = SovranoEngine(
        config=config,
        providers=registry,
        memory_service=memory_service,
        resource_monitor=monitor,
        tools=tool_registry,
        prompt_loader=prompt_loader,
    )
    return Container(
        config=config,
        providers=registry,
        memory=memory_service,
        monitor=monitor,
        tools=tool_registry,
        engine=engine,
        generations=GenerationManager(),
        auth=AuthGuard(config.security),
    )


def ensure_database_directory(config: AppConfig, *, base: Path | None = None) -> None:
    database_path = resolve_path(config.memory.database_path, base=base)
    if str(database_path) != ":memory:":
        database_path.parent.mkdir(parents=True, exist_ok=True)
