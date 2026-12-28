# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sovrano.application.config import load_config
from sovrano.application.memory.service import SharedMemoryService
from sovrano.application.tools.registry import (
    ToolContext,
    ToolRegistry,
    build_tool_registry,
    parse_tool_arguments,
)
from sovrano.domain.errors import ToolError
from sovrano.infrastructure.persistence.sqlite_memory import SqliteMemoryRepository


def _build_registry(tmp_path: Path, *, roots: list[str] | None = None, max_file_bytes: int = 64):
    config = load_config()
    config = config.model_copy(deep=True)
    config.resources.allowed_workspace_roots = roots or []
    config.tools.builtin_enabled = True
    config.tools.max_file_bytes = max(256, max_file_bytes)
    config.memory.database_path = str(tmp_path / "memory.sqlite3")
    memory = SharedMemoryService(
        SqliteMemoryRepository(config.memory.database_path),
        config.memory,
    )
    registry = build_tool_registry(config, memory)
    return registry, memory


def test_tool_registry_schema_and_policy() -> None:
    registry = ToolRegistry(enabled=True)
    from sovrano.application.tools.registry import ToolSpec

    async def handler(arguments, context):
        del context
        return json.dumps(arguments)

    registry.register(
        ToolSpec(
            name="demo",
            description="Demonstração",
            parameters={"type": "object", "properties": {}},
            handler=handler,
            requires_confirmation=True,
        )
    )
    assert registry.names() == ["demo"]
    schema = registry.definition("demo")
    assert schema is not None
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "demo"
    disabled = ToolRegistry(enabled=False)
    assert disabled.names() == []
    assert disabled.has("demo") is False
    assert disabled.definitions() == []


async def test_tool_requires_confirmation_and_unknown_tool_rejected(tmp_path: Path) -> None:
    registry, memory = _build_registry(tmp_path)
    context = ToolContext(approved_tools=frozenset())
    with pytest.raises(ToolError, match="exige autorização explícita"):
        await registry.execute("sovrano_read_file", {"path": "x"}, context)
    with pytest.raises(ToolError, match="Ferramenta desconhecida"):
        await registry.execute("nao_existe", {}, context)
    memory.close()


async def test_memory_search_tool_returns_untrusted_results(tmp_path: Path) -> None:
    registry, memory = _build_registry(tmp_path)
    record = await memory.add(content="Meu projeto usa PostgreSQL.", kind="project")
    output = await registry.execute(
        "sovrano_memory_search",
        {"query": "PostgreSQL", "top_k": 3},
        ToolContext(approved_tools=frozenset()),
    )
    payload = json.loads(output)
    assert payload["untrusted"] is True
    assert payload["mode"] == "lexical"
    assert payload["results"][0]["content"] == record.content
    with pytest.raises(ToolError, match="query"):
        await registry.execute("sovrano_memory_search", {}, ToolContext(frozenset()))
    with pytest.raises(ToolError, match="inteiro"):
        await registry.execute(
            "sovrano_memory_search",
            {"query": "x", "top_k": "abc"},
            ToolContext(frozenset()),
        )
    memory.close()


async def test_read_file_tool_restricted_to_allowed_roots(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    nested = root / "pasta"
    nested.mkdir()
    file_path = nested / "arquivo.txt"
    file_path.write_text("conteúdo seguro", encoding="utf-8")
    outside = tmp_path / "fora.txt"
    outside.write_text("segredo", encoding="utf-8")
    binary = root / "binario.bin"
    binary.write_bytes(b"\xff\xfe\x00")
    big = root / "grande.txt"
    big.write_text("x" * 1000, encoding="utf-8")

    registry, memory = _build_registry(tmp_path, roots=[str(root)], max_file_bytes=256)
    approved = ToolContext(approved_tools=frozenset({"sovrano_read_file"}))

    output = await registry.execute("sovrano_read_file", {"path": "pasta/arquivo.txt"}, approved)
    payload = json.loads(output)
    assert payload["content"] == "conteúdo seguro"
    assert payload["untrusted"] is True

    absolute = await registry.execute("sovrano_read_file", {"path": str(file_path)}, approved)
    assert json.loads(absolute)["path"] == str(file_path.resolve())

    with pytest.raises(ToolError, match="Acesso negado"):
        await registry.execute("sovrano_read_file", {"path": "../fora.txt"}, approved)
    with pytest.raises(ToolError, match="Acesso negado"):
        await registry.execute("sovrano_read_file", {"path": str(outside)}, approved)
    with pytest.raises(ToolError, match="Acesso negado"):
        await registry.execute(
            "sovrano_read_file",
            {"path": str(root / ".." / "fora.txt")},
            approved,
        )
    with pytest.raises(ToolError, match="não é texto UTF-8"):
        await registry.execute("sovrano_read_file", {"path": "binario.bin"}, approved)
    with pytest.raises(ToolError, match="excede o limite"):
        await registry.execute("sovrano_read_file", {"path": "grande.txt"}, approved)
    with pytest.raises(ToolError, match="não encontrado"):
        await registry.execute("sovrano_read_file", {"path": "ausente.txt"}, approved)
    with pytest.raises(ToolError, match="obrigatório"):
        await registry.execute("sovrano_read_file", {}, approved)
    memory.close()

    empty_registry, empty_memory = _build_registry(tmp_path)
    with pytest.raises(ToolError, match="não está autorizada"):
        await empty_registry.execute("sovrano_read_file", {"path": "x.txt"}, approved)
    empty_memory.close()


def test_parse_tool_arguments() -> None:
    assert parse_tool_arguments(None) == {}
    assert parse_tool_arguments("") == {}
    assert parse_tool_arguments({"a": 1}) == {"a": 1}
    assert parse_tool_arguments('{"a": 1}') == {"a": 1}
    with pytest.raises(ToolError, match="JSON válido"):
        parse_tool_arguments("{invalido")
    with pytest.raises(ToolError, match="objeto JSON"):
        parse_tool_arguments("[1, 2]")
