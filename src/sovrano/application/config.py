# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from sovrano.domain.errors import ConfigurationError
from sovrano.version import SYSTEM_PROMPT_VERSION

StrategyName = Literal["auto", "core", "code", "collaboration"]
ConsolidatorName = Literal["core", "code"]
EmbeddingProviderName = Literal["none", "ollama", "openai_compat"]


class IdentityConfig(BaseModel):
    name: str = "SOVRANO Claud"
    organization: str = "SOVRANO"
    developer: str = "Christopher Chanquet"
    year: int = 2026
    category: str = "Unified Artificial Intelligence Engine"
    slogan: str = "Intelligenza senza compromessi."
    language: str = "pt-BR"
    public_model_id: str = "sovrano-claud"
    copyright_notice: str = "© 2026 Christopher Chanquet — SOVRANO."
    prompt_version: str = SYSTEM_PROMPT_VERSION


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    docs_enabled: bool = True
    cors_origins: list[str] = Field(default_factory=list)
    log_level: str = "INFO"


class FallbackConfig(BaseModel):
    provider: str
    model: str
    context_window: int = Field(default=8192, ge=512, le=1048576)
    estimated_memory_gb: float = Field(default=0.0, ge=0, le=10000)


class ModelSlotConfig(BaseModel):
    provider: str = "ollama"
    provider_model: str
    context_window: int = Field(default=8192, ge=512, le=1048576)
    estimated_memory_gb: float = Field(default=0.0, ge=0, le=10000)
    description: str = ""
    fallback: FallbackConfig | None = None


class ModelsConfig(BaseModel):
    core: ModelSlotConfig
    code: ModelSlotConfig


class RoutingConfig(BaseModel):
    strategy: StrategyName = "auto"
    code_threshold: float = Field(default=0.45, ge=0, le=1)
    collaboration_threshold: float = Field(default=0.55, ge=0, le=1)
    complexity_threshold: float = Field(default=0.55, ge=0, le=1)
    inherit_context: bool = True
    classifier_weight: float = Field(default=0.55, ge=0, le=1)
    structure_weight: float = Field(default=0.45, ge=0, le=1)

    @model_validator(mode="after")
    def validate_weights(self) -> RoutingConfig:
        if self.classifier_weight + self.structure_weight <= 0:
            raise ValueError("classifier_weight + structure_weight deve ser maior que zero")
        return self


class VerificationConfig(BaseModel):
    enabled: bool = False
    commands: list[list[str]] = Field(default_factory=list)
    timeout_seconds: float = Field(default=60, ge=1, le=1800)

    @field_validator("commands")
    @classmethod
    def validate_commands(cls, commands: list[list[str]]) -> list[list[str]]:
        for command in commands:
            if not command or any(not part.strip() for part in command):
                raise ValueError(
                    "cada comando de verificação deve ser uma lista não vazia de argumentos"
                )
        return commands


class CollaborationConfig(BaseModel):
    enabled: bool = True
    max_stages: int = Field(default=4, ge=4, le=8)
    stage_timeout_seconds: float = Field(default=180, ge=1, le=3600)
    total_timeout_seconds: float = Field(default=420, ge=1, le=7200)
    consolidator: ConsolidatorName = "core"
    verification: VerificationConfig = Field(default_factory=VerificationConfig)


class OllamaConfig(BaseModel):
    enabled: bool = True
    base_url: str = "http://127.0.0.1:11434"
    timeout_seconds: float = Field(default=300, ge=1, le=7200)


class OpenAICompatConfig(BaseModel):
    enabled: bool = False
    base_url: str = ""
    api_key_env: str = "SOVRANO_OPENAI_API_KEY"
    timeout_seconds: float = Field(default=300, ge=1, le=7200)


class ProvidersConfig(BaseModel):
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)
    openai_compat: OpenAICompatConfig = Field(default_factory=OpenAICompatConfig)


class MemoryConfig(BaseModel):
    database_path: str = "var/memory.sqlite3"
    top_k: int = Field(default=5, ge=1, le=50)
    max_chars: int = Field(default=4000, ge=200, le=50000)
    store_conversations: bool = False
    retention_days: int = Field(default=0, ge=0, le=36500)
    embedding_provider: EmbeddingProviderName = "none"
    embedding_model: str = ""
    vector_weight: float = Field(default=0.6, ge=0, le=1)


class ResourcesConfig(BaseModel):
    max_concurrent_requests: int = Field(default=2, ge=1, le=64)
    idle_unload_seconds: int = Field(default=900, ge=0, le=86400)
    idle_check_interval_seconds: float = Field(default=30, ge=1, le=3600)
    enforce_memory_budget: bool = True
    memory_budget_fraction: float = Field(default=0.7, gt=0.1, le=0.95)
    allowed_workspace_roots: list[str] = Field(default_factory=list)
    tool_max_iterations: int = Field(default=4, ge=1, le=20)


class ToolsConfig(BaseModel):
    builtin_enabled: bool = True
    auto_builtin_tools: bool = False
    max_file_bytes: int = Field(default=65536, ge=256, le=1048576)


class SecurityConfig(BaseModel):
    api_key: str = ""
    admin_api_key: str = ""
    allow_loopback_without_auth: bool = True


class LimitsConfig(BaseModel):
    max_messages: int = Field(default=200, ge=1, le=2000)
    max_message_chars: int = Field(default=200000, ge=100, le=5000000)
    max_tokens_default: int = Field(default=2048, ge=1, le=131072)
    max_tokens_limit: int = Field(default=8192, ge=1, le=131072)
    request_timeout_seconds: float = Field(default=300, ge=1, le=7200)

    @model_validator(mode="after")
    def validate_token_limits(self) -> LimitsConfig:
        if self.max_tokens_default > self.max_tokens_limit:
            raise ValueError("max_tokens_default não pode exceder max_tokens_limit")
        return self


class AppConfig(BaseModel):
    identity: IdentityConfig = Field(default_factory=IdentityConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    models: ModelsConfig
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    collaboration: CollaborationConfig = Field(default_factory=CollaborationConfig)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    resources: ResourcesConfig = Field(default_factory=ResourcesConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def default_config_path() -> Path:
    return project_root() / "config" / "sovrano.json"


def _env_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"Valor booleano inválido para {name}: use true ou false.")


def _env_str(name: str) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    return raw.strip()


def _env_float(name: str) -> float | None:
    raw = _env_str(name)
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Valor numérico inválido para {name}.") from exc


def _env_int(name: str) -> int | None:
    raw = _env_str(name)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Valor inteiro inválido para {name}.") from exc


def _config_section(data: dict[str, Any], name: str) -> dict[str, Any]:
    section = data.get(name)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise ConfigurationError(f"Configuração inválida: '{name}' deve ser um objeto JSON.")
    return section.copy()


def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
    server = _config_section(data, "server")
    providers = _config_section(data, "providers")
    ollama = _config_section(providers, "ollama")
    openai_compat = _config_section(providers, "openai_compat")
    models = _config_section(data, "models")
    core = _config_section(models, "core")
    code = _config_section(models, "code")
    routing = _config_section(data, "routing")
    memory = _config_section(data, "memory")
    security = _config_section(data, "security")

    if value := _env_str("SOVRANO_HOST"):
        server["host"] = value
    if (value_int := _env_int("SOVRANO_PORT")) is not None:
        server["port"] = value_int
    if value := _env_str("SOVRANO_LOG_LEVEL"):
        server["log_level"] = value
    if (value_bool := _env_bool("SOVRANO_DOCS_ENABLED")) is not None:
        server["docs_enabled"] = value_bool
    if value := _env_str("SOVRANO_STRATEGY"):
        routing["strategy"] = value
    if value := _env_str("SOVRANO_CORE_PROVIDER"):
        core["provider"] = value
    if value := _env_str("SOVRANO_CORE_MODEL"):
        core["provider_model"] = value
    if value := _env_str("SOVRANO_CODE_PROVIDER"):
        code["provider"] = value
    if value := _env_str("SOVRANO_CODE_MODEL"):
        code["provider_model"] = value
    if (value_bool := _env_bool("SOVRANO_OLLAMA_ENABLED")) is not None:
        ollama["enabled"] = value_bool
    if value := _env_str("SOVRANO_OLLAMA_BASE_URL"):
        ollama["base_url"] = value
    if (value_float := _env_float("SOVRANO_OLLAMA_TIMEOUT_SECONDS")) is not None:
        ollama["timeout_seconds"] = value_float
    if (value_bool := _env_bool("SOVRANO_OPENAI_ENABLED")) is not None:
        openai_compat["enabled"] = value_bool
    if value := _env_str("SOVRANO_OPENAI_BASE_URL"):
        openai_compat["base_url"] = value
    if value := _env_str("SOVRANO_OPENAI_API_KEY_ENV"):
        openai_compat["api_key_env"] = value
    if value := _env_str("SOVRANO_MEMORY_DB"):
        memory["database_path"] = value
    if (value_bool := _env_bool("SOVRANO_STORE_CONVERSATIONS")) is not None:
        memory["store_conversations"] = value_bool
    if value := _env_str("SOVRANO_API_KEY"):
        security["api_key"] = value
    if value := _env_str("SOVRANO_ADMIN_API_KEY"):
        security["admin_api_key"] = value
    if (value_bool := _env_bool("SOVRANO_ALLOW_LOOPBACK_WITHOUT_AUTH")) is not None:
        security["allow_loopback_without_auth"] = value_bool

    if models or core or code:
        models["core"] = core
        models["code"] = code
        data["models"] = models
    if providers or ollama or openai_compat:
        providers["ollama"] = ollama
        providers["openai_compat"] = openai_compat
        data["providers"] = providers
    if routing:
        data["routing"] = routing
    if memory:
        data["memory"] = memory
    if security:
        data["security"] = security
    if server:
        data["server"] = server
    return data


def load_config(config_path: Path | str | None = None) -> AppConfig:
    load_dotenv(override=False)
    env_path = _env_str("SOVRANO_CONFIG_PATH")
    resolved = (
        Path(config_path) if config_path else Path(env_path) if env_path else default_config_path()
    )
    if not resolved.is_absolute():
        resolved = Path.cwd() / resolved
    if not resolved.exists():
        raise ConfigurationError(f"Arquivo de configuração não encontrado: {resolved}")
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"Arquivo de configuração inválido: {resolved}") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError("A configuração deve ser um objeto JSON.")
    data = _apply_env_overrides(raw)
    try:
        return AppConfig.model_validate(data)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(map(str, error['loc']))}: {error['type']}"
            for error in exc.errors(include_input=False, include_context=False)
        )
        raise ConfigurationError(f"Configuração inválida: {details}") from None


def resolve_path(value: str | Path, *, base: Path | None = None) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (base or Path.cwd()) / path
