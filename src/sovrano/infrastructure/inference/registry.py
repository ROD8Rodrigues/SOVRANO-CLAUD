# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import logging
import os

from sovrano.application.config import AppConfig
from sovrano.domain.errors import ConfigurationError
from sovrano.domain.interfaces import InferenceProvider
from sovrano.infrastructure.inference.ollama import OllamaProvider
from sovrano.infrastructure.inference.openai_compat import OpenAICompatibleProvider

logger = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self, providers: dict[str, InferenceProvider] | None = None) -> None:
        self._providers: dict[str, InferenceProvider] = dict(providers or {})

    def get(self, name: str) -> InferenceProvider:
        provider = self._providers.get(name)
        if provider is None:
            raise ConfigurationError(
                f"Provedor '{name}' não está habilitado ou não foi configurado."
            )
        return provider

    def has(self, name: str) -> bool:
        return name in self._providers

    def names(self) -> list[str]:
        return sorted(self._providers)

    def register(self, name: str, provider: InferenceProvider) -> None:
        self._providers[name] = provider

    async def close_all(self) -> None:
        for provider in self._providers.values():
            try:
                await provider.close()
            except Exception:
                logger.exception("Falha ao encerrar provedor de inferência.")


def build_provider_registry(config: AppConfig) -> ProviderRegistry:
    providers: dict[str, InferenceProvider] = {}
    if config.providers.ollama.enabled:
        providers["ollama"] = OllamaProvider(
            base_url=config.providers.ollama.base_url,
            timeout_seconds=config.providers.ollama.timeout_seconds,
        )
    openai_config = config.providers.openai_compat
    if openai_config.enabled:
        if not openai_config.base_url.strip():
            raise ConfigurationError(
                "O provedor openai_compat está habilitado, mas base_url não foi configurada."
            )
        api_key = os.environ.get(openai_config.api_key_env) or None
        providers["openai_compat"] = OpenAICompatibleProvider(
            base_url=openai_config.base_url,
            api_key=api_key,
            timeout_seconds=openai_config.timeout_seconds,
        )
    return ProviderRegistry(providers)
