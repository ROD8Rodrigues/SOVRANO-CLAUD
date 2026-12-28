# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import copy
import inspect
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sovrano.application.config import FallbackConfig, load_config
from sovrano.application.system_prompt import SystemPromptLoader
from sovrano.domain.entities import (
    GenerationOptions,
    ProviderChunk,
    ResourceSnapshot,
    TokenUsage,
)
from sovrano.infrastructure.inference.registry import ProviderRegistry
from sovrano.presentation.api.app import create_app
from sovrano.presentation.api.bootstrap import Container, build_container

ROOT = Path(__file__).resolve().parents[1]
PROMPTS_DIR = ROOT / "prompts"
API_KEY = "test-api-key"
ADMIN_KEY = "test-admin-key"


@dataclass
class FakeCall:
    model: str
    messages: list[dict[str, Any]]
    options: GenerationOptions
    tools: list[dict[str, Any]] | None
    tool_choice: Any


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        models: list[str] | None = None,
        running: list[str] | None = None,
        default_reply: str = "Resposta padrão do provedor de teste.",
    ) -> None:
        self.models = list(models if models is not None else ["qwen3:1.7b", "qwen3-coder:30b"])
        self.running = list(running or [])
        self.default_reply = default_reply
        self.calls: list[FakeCall] = []
        self.scripts: list[Any] = []
        self.loaded: list[tuple[str, int]] = []
        self.unloaded: list[str] = []
        self.embed_calls: list[list[str]] = []
        self.closed = False

    def queue(self, *scripts: Any) -> FakeProvider:
        self.scripts.extend(scripts)
        return self

    def queue_texts(self, *texts: str) -> FakeProvider:
        for text in texts:
            self.queue(
                [
                    ProviderChunk(
                        content=text,
                        finish_reason="stop",
                        usage=TokenUsage(
                            prompt_tokens=12,
                            completion_tokens=4,
                            total_tokens=16,
                        ),
                    )
                ]
            )
        return self

    async def chat_stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        options: GenerationOptions,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any | None = None,
        timeout_seconds: float | None = None,
    ):
        del timeout_seconds
        self.calls.append(
            FakeCall(
                model=model,
                messages=copy.deepcopy(messages),
                options=options.model_copy(deep=True),
                tools=copy.deepcopy(tools),
                tool_choice=copy.deepcopy(tool_choice),
            )
        )
        script = self.scripts.pop(0) if self.scripts else None
        if script is None:
            reply = self.default_reply
            midpoint = max(1, len(reply) // 2)
            yield ProviderChunk(content=reply[:midpoint])
            yield ProviderChunk(
                content=reply[midpoint:],
                finish_reason="stop",
                usage=TokenUsage(prompt_tokens=10, completion_tokens=6, total_tokens=16),
            )
            return
        if callable(script):
            produced = script(self.calls[-1])
            if inspect.isawaitable(produced):
                produced = await produced
            if hasattr(produced, "__aiter__"):
                async for chunk in produced:
                    yield chunk
            else:
                for chunk in produced:
                    yield chunk
            return
        for chunk in script:
            yield chunk

    async def list_models(self) -> list[str]:
        return list(self.models)

    async def running_models(self) -> list[str]:
        return list(self.running)

    async def load_model(self, model: str, keep_alive_seconds: int) -> None:
        self.loaded.append((model, keep_alive_seconds))
        if model not in self.running:
            self.running.append(model)

    async def unload_model(self, model: str) -> None:
        self.unloaded.append(model)
        if model in self.running:
            self.running.remove(model)

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        del model
        self.embed_calls.append(list(texts))
        return [char_vector(text) for text in texts]

    async def close(self) -> None:
        self.closed = True


def char_vector(text: str, dimensions: int = 32) -> list[float]:
    vector = [0.0] * dimensions
    for token in text.lower().split():
        bucket = sum(ord(char) for char in token) % dimensions
        vector[bucket] += 1.0
    return vector


class FakeMonitor:
    def __init__(self, total_gb: float = 16.0, available_gb: float = 12.0) -> None:
        self.total_gb = total_gb
        self.available_gb = available_gb

    def snapshot(self) -> ResourceSnapshot:
        return ResourceSnapshot(
            os="TestOS",
            os_version="1.0",
            architecture="x86_64",
            cpu_model="Test CPU",
            cpu_cores=8,
            cpu_threads=16,
            cpu_percent=10.0,
            memory_total_gb=self.total_gb,
            memory_available_gb=self.available_gb,
            memory_used_gb=round(self.total_gb - self.available_gb, 2),
            disk_path="C:\\",
            disk_free_gb=50.0,
            disk_total_gb=200.0,
            gpus=[],
            python_version="3.12.0",
        )


def make_config(
    tmp_path: Path,
    *,
    strategy: str = "auto",
    core_model: str = "qwen3:1.7b",
    code_model: str = "qwen3-coder:30b",
    core_memory_gb: float = 0.2,
    code_memory_gb: float = 0.4,
    api_key: str = API_KEY,
    admin_api_key: str = ADMIN_KEY,
    allow_loopback_without_auth: bool = True,
    auto_builtin_tools: bool = False,
    allowed_roots: list[str] | None = None,
    collaboration_enabled: bool = True,
    store_conversations: bool = False,
    code_fallback: FallbackConfig | None = None,
    core_fallback: FallbackConfig | None = None,
    tools_builtin_enabled: bool = True,
):
    config = load_config()
    config = config.model_copy(deep=True)
    config.server.log_level = "WARNING"
    config.security.api_key = api_key
    config.security.admin_api_key = admin_api_key
    config.security.allow_loopback_without_auth = allow_loopback_without_auth
    config.providers.ollama.enabled = False
    config.providers.openai_compat.enabled = False
    config.models.core.provider = "fake"
    config.models.core.provider_model = core_model
    config.models.core.estimated_memory_gb = core_memory_gb
    config.models.core.fallback = core_fallback
    config.models.code.provider = "fake"
    config.models.code.provider_model = code_model
    config.models.code.estimated_memory_gb = code_memory_gb
    config.models.code.fallback = code_fallback
    config.routing.strategy = strategy  # type: ignore[assignment]
    config.collaboration.enabled = collaboration_enabled
    config.collaboration.stage_timeout_seconds = 5
    config.collaboration.total_timeout_seconds = 15
    config.collaboration.verification.enabled = False
    config.limits.request_timeout_seconds = 10
    config.memory.database_path = str(tmp_path / "memory.sqlite3")
    config.memory.store_conversations = store_conversations
    config.tools.auto_builtin_tools = auto_builtin_tools
    config.tools.builtin_enabled = tools_builtin_enabled
    config.resources.allowed_workspace_roots = allowed_roots or []
    config.resources.enforce_memory_budget = True
    return config


class TestEnv:
    def __init__(self, app, container: Container, fake: FakeProvider) -> None:
        self.app = app
        self.container = container
        self.fake = fake
        self.client: TestClient | None = None
        self.headers = {"Authorization": f"Bearer {API_KEY}"}
        self.admin_headers = {"Authorization": f"Bearer {ADMIN_KEY}"}
        self._manager = None

    def __enter__(self) -> TestEnv:
        self._manager = TestClient(self.app)
        self.client = self._manager.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self._manager is not None:
            self._manager.__exit__(exc_type, exc, traceback)
            self._manager = None
            self.client = None

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        admin: bool = False,
        **extra: Any,
    ):
        payload: dict[str, Any] = {"model": "sovrano-claud", "messages": messages, **extra}
        return self.client.post(
            "/v1/chat/completions",
            json=payload,
            headers=self.admin_headers if admin else self.headers,
        )


def build_env(
    tmp_path: Path,
    *,
    fake: FakeProvider | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> TestEnv:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config = make_config(tmp_path, **(config_overrides or {}))
    provider = fake or FakeProvider()
    container = build_container(
        config,
        providers=ProviderRegistry({"fake": provider}),
        resource_monitor=FakeMonitor(),
        prompt_loader=SystemPromptLoader(PROMPTS_DIR),
    )
    app = create_app(container=container)
    return TestEnv(app, container, provider)


@pytest.fixture
def api_factory(tmp_path):
    environments: list[TestEnv] = []
    counter = 0

    def _make(
        fake: FakeProvider | None = None,
        **config_overrides: Any,
    ) -> TestEnv:
        nonlocal counter
        counter += 1
        env = build_env(tmp_path / f"case-{counter}", fake=fake, config_overrides=config_overrides)
        env.__enter__()
        environments.append(env)
        return env

    yield _make
    for env in reversed(environments):
        env.__exit__(None, None, None)


@pytest.fixture
def api(api_factory) -> TestEnv:
    return api_factory()
