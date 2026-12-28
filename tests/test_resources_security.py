# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError as PydanticValidationError

from sovrano.application.config import (
    AppConfig,
    LimitsConfig,
    ModelSlotConfig,
    SecurityConfig,
    load_config,
)
from sovrano.domain.entities import ResourceSnapshot
from sovrano.domain.errors import AuthenticationError, AuthorizationError
from sovrano.infrastructure.monitoring.resources import (
    SystemResourceMonitor,
    check_model_compatibility,
)
from sovrano.infrastructure.security.auth import AuthGuard


def _snapshot(total_gb: float = 8.0, available_gb: float = 4.4) -> ResourceSnapshot:
    return ResourceSnapshot(
        os="Windows",
        os_version="11",
        architecture="AMD64",
        cpu_model="Intel Core i5-1334U",
        cpu_cores=10,
        cpu_threads=12,
        cpu_percent=5.0,
        memory_total_gb=total_gb,
        memory_available_gb=available_gb,
        memory_used_gb=round(total_gb - available_gb, 2),
        disk_path="C:\\",
        disk_free_gb=90.0,
        disk_total_gb=400.0,
        gpus=[{"name": "Intel UHD Graphics", "backend": "detected"}],
        python_version="3.12.16",
    )


def test_system_resource_monitor_returns_real_snapshot() -> None:
    monitor = SystemResourceMonitor()
    snapshot = monitor.snapshot()
    assert snapshot.os
    assert snapshot.architecture
    assert snapshot.cpu_threads >= 1
    assert snapshot.memory_total_gb > 0
    assert 0 <= snapshot.memory_available_gb <= snapshot.memory_total_gb
    assert snapshot.memory_used_gb >= 0
    assert snapshot.disk_total_gb > 0
    assert snapshot.disk_free_gb >= 0
    assert isinstance(snapshot.gpus, list)
    assert snapshot.python_version.count(".") >= 1


def test_model_compatibility_enforces_memory_budget() -> None:
    small = ModelSlotConfig(provider_model="qwen3:1.7b", estimated_memory_gb=1.4)
    huge = ModelSlotConfig(provider_model="qwen3-coder:30b", estimated_memory_gb=18.5)
    snapshot = _snapshot()

    ok, reason = check_model_compatibility(
        small, snapshot, enforce_memory_budget=True, memory_budget_fraction=0.7
    )
    assert ok is True
    assert reason is None

    compatible, reason = check_model_compatibility(
        huge, snapshot, enforce_memory_budget=True, memory_budget_fraction=0.7
    )
    assert compatible is False
    assert reason is not None
    assert "18.5" in reason
    assert "5.6" in reason
    assert "acima do orçamento" in reason
    assert "Nenhum modelo alternativo será substituído silenciosamente" in reason

    disabled, _ = check_model_compatibility(
        huge, snapshot, enforce_memory_budget=False, memory_budget_fraction=0.7
    )
    assert disabled is True

    unknown = ModelSlotConfig(provider_model="custom", estimated_memory_gb=0)
    compatible_unknown, _ = check_model_compatibility(
        unknown, snapshot, enforce_memory_budget=True, memory_budget_fraction=0.7
    )
    assert compatible_unknown is True


def test_default_config_keeps_code_model_incompatible_on_8gb_machine() -> None:
    config = load_config()
    snapshot = _snapshot(total_gb=8.0)
    compatible, reason = check_model_compatibility(
        config.models.code,
        snapshot,
        enforce_memory_budget=config.resources.enforce_memory_budget,
        memory_budget_fraction=config.resources.memory_budget_fraction,
    )
    assert compatible is False
    assert reason is not None
    assert config.models.code.fallback is None
    assert config.identity.public_model_id == "sovrano-claud"
    assert config.security.api_key == ""
    assert config.security.admin_api_key == ""
    assert config.memory.store_conversations is False


def test_config_validation_rules() -> None:
    with pytest.raises(ValueError, match="max_tokens_default"):
        LimitsConfig(max_tokens_default=100, max_tokens_limit=50)
    with pytest.raises(ValueError):
        LimitsConfig(max_tokens_limit=0)
    config = load_config()
    raw = config.model_dump()
    raw["models"]["core"]["context_window"] = 10
    with pytest.raises(PydanticValidationError):
        AppConfig.model_validate(raw)
    raw = config.model_dump()
    raw["collaboration"]["max_stages"] = 2
    with pytest.raises(PydanticValidationError):
        AppConfig.model_validate(raw)


def test_missing_config_file_fails_clearly(tmp_path) -> None:
    from sovrano.domain.errors import ConfigurationError

    with pytest.raises(ConfigurationError, match="não encontrado"):
        load_config(tmp_path / "inexistente.json")


def test_env_overrides_are_applied(monkeypatch) -> None:
    monkeypatch.setenv("SOVRANO_PORT", "9123")
    monkeypatch.setenv("SOVRANO_API_KEY", "chave-env")
    monkeypatch.setenv("SOVRANO_STRATEGY", "code")
    monkeypatch.setenv("SOVRANO_STORE_CONVERSATIONS", "true")
    monkeypatch.setenv("SOVRANO_ALLOW_LOOPBACK_WITHOUT_AUTH", "false")
    config = load_config()
    assert config.server.port == 9123
    assert config.security.api_key == "chave-env"
    assert config.routing.strategy == "code"
    assert config.memory.store_conversations is True
    assert config.security.allow_loopback_without_auth is False
    assert config.identity.name == "SOVRANO Claud"


def test_env_boolean_validation(monkeypatch) -> None:
    from sovrano.domain.errors import ConfigurationError

    monkeypatch.setenv("SOVRANO_STORE_CONVERSATIONS", "talvez")
    with pytest.raises(ConfigurationError, match="booleano inválido"):
        load_config()


@pytest.mark.parametrize(
    "security",
    [
        "valor-sensivel-de-teste",
        {"admin_api_key": {"valor": "valor-sensivel-de-teste"}},
    ],
)
def test_invalid_config_does_not_expose_input(tmp_path, security) -> None:
    from sovrano.domain.errors import ConfigurationError

    config = load_config().model_dump()
    config["security"] = security
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ConfigurationError, match="security") as error:
        load_config(config_path)

    assert "valor-sensivel-de-teste" not in str(error.value)


class _RequestStub:
    def __init__(self, client_host: str | None, headers: dict[str, str] | None = None) -> None:
        self.client = type("Client", (), {"host": client_host})() if client_host else None
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}


async def test_auth_guard_loopback_and_keys() -> None:
    guard_open = AuthGuard(
        SecurityConfig(api_key="", admin_api_key="", allow_loopback_without_auth=True)
    )
    await guard_open.require_api(_RequestStub("127.0.0.1"))
    await guard_open.require_admin(_RequestStub("::1"))
    with pytest.raises(AuthorizationError):
        await guard_open.require_api(_RequestStub("192.168.0.10"))
    with pytest.raises(AuthorizationError):
        await guard_open.require_admin(_RequestStub("192.168.0.10"))

    guard_closed = AuthGuard(
        SecurityConfig(api_key="", admin_api_key="", allow_loopback_without_auth=False)
    )
    with pytest.raises(AuthorizationError, match="nenhuma chave"):
        await guard_closed.require_api(_RequestStub("127.0.0.1"))

    guard_keys = AuthGuard(
        SecurityConfig(
            api_key="api-secreta",
            admin_api_key="admin-secreta",
            allow_loopback_without_auth=True,
        )
    )
    with pytest.raises(AuthenticationError, match="ausente"):
        await guard_keys.require_api(_RequestStub("127.0.0.1"))
    await guard_keys.require_api(_RequestStub("10.0.0.5", {"Authorization": "Bearer api-secreta"}))
    await guard_keys.require_api(_RequestStub("10.0.0.5", {"X-API-Key": "api-secreta"}))
    await guard_keys.require_api(
        _RequestStub("10.0.0.5", {"Authorization": "Bearer admin-secreta"})
    )
    with pytest.raises(AuthenticationError, match="inválida"):
        await guard_keys.require_api(_RequestStub("10.0.0.5", {"Authorization": "Bearer errada"}))
    await guard_keys.require_admin(
        _RequestStub("10.0.0.5", {"Authorization": "Bearer admin-secreta"})
    )
    with pytest.raises(AuthorizationError, match="administrativa"):
        await guard_keys.require_admin(
            _RequestStub("10.0.0.5", {"Authorization": "Bearer api-secreta"})
        )
    with pytest.raises(AuthenticationError, match="ausente"):
        await guard_keys.require_admin(_RequestStub("10.0.0.5"))

    guard_admin_only = AuthGuard(
        SecurityConfig(api_key="", admin_api_key="admin", allow_loopback_without_auth=True)
    )
    with pytest.raises(AuthenticationError):
        await guard_admin_only.require_api(_RequestStub("10.0.0.5"))
    await guard_admin_only.require_api(_RequestStub("10.0.0.5", {"Authorization": "Bearer admin"}))


def test_cli_never_prints_secrets(monkeypatch, capsys, tmp_path) -> None:
    from sovrano.cli import main

    monkeypatch.setenv("SOVRANO_API_KEY", "segredo-super-api")
    monkeypatch.setenv("SOVRANO_ADMIN_API_KEY", "segredo-super-admin")
    code = main(["show-config"])
    assert code == 0
    output = capsys.readouterr().out
    assert "segredo-super-api" not in output
    assert "segredo-super-admin" not in output
    parsed = json.loads(output)
    assert parsed["security"]["api_key"] == "***"
    assert parsed["security"]["admin_api_key"] == "***"

    validate_code = main(["validate-config"])
    assert validate_code == 0
    validate_output = capsys.readouterr().out
    assert "segredo-super" not in validate_output
    assert json.loads(validate_output)["ok"] is True

    missing_code = main(["validate-config", "--config", str(tmp_path / "nao-existe.json")])
    assert missing_code == 2
    assert "não encontrado" in capsys.readouterr().err
