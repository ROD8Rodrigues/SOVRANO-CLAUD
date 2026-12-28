# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sovrano.application.config import load_config
from sovrano.domain.errors import SovranoError
from sovrano.version import VERSION


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sovrano",
        description="SOVRANO Claud — Unified Artificial Intelligence Engine",
    )
    parser.add_argument("--version", action="store_true", help="Mostra a versão e encerra.")
    subparsers = parser.add_subparsers(dest="command")

    serve = subparsers.add_parser("serve", help="Inicia o servidor HTTP local.")
    serve.add_argument(
        "--config", type=Path, default=None, help="Caminho do arquivo de configuração."
    )
    serve.add_argument("--host", default=None, help="Sobrescreve o host configurado.")
    serve.add_argument("--port", type=int, default=None, help="Sobrescreve a porta configurada.")
    serve.add_argument("--log-level", default=None, help="Sobrescreve o nível de log.")

    validate = subparsers.add_parser(
        "validate-config", help="Valida a configuração e imprime um resumo."
    )
    validate.add_argument(
        "--config", type=Path, default=None, help="Caminho do arquivo de configuração."
    )

    config_command = subparsers.add_parser(
        "show-config", help="Exibe a configuração efetiva sem segredos."
    )
    config_command.add_argument(
        "--config", type=Path, default=None, help="Caminho do arquivo de configuração."
    )
    return parser


def _sanitized_config(config) -> dict:
    data = config.model_dump()
    security = data.get("security", {})
    if security.get("api_key"):
        security["api_key"] = "***"
    if security.get("admin_api_key"):
        security["admin_api_key"] = "***"
    return data


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.version or args.command is None:
        if args.version:
            print(f"SOVRANO Claud {VERSION}")
            return 0
        parser.print_help()
        return 0
    try:
        config = load_config(args.config)
    except SovranoError as exc:
        print(f"Erro de configuração: {exc.message}", file=sys.stderr)
        return 2
    if args.command == "validate-config":
        summary = {
            "ok": True,
            "identity": config.identity.name,
            "public_model_id": config.identity.public_model_id,
            "core": {
                "provider": config.models.core.provider,
                "model": config.models.core.provider_model,
                "estimated_memory_gb": config.models.core.estimated_memory_gb,
            },
            "code": {
                "provider": config.models.code.provider,
                "model": config.models.code.provider_model,
                "estimated_memory_gb": config.models.code.estimated_memory_gb,
            },
            "strategy": config.routing.strategy,
            "server": {
                "host": config.server.host,
                "port": config.server.port,
            },
            "memory_database_path": config.memory.database_path,
            "auth_configured": bool(config.security.api_key or config.security.admin_api_key),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    if args.command == "show-config":
        print(json.dumps(_sanitized_config(config), ensure_ascii=False, indent=2))
        return 0
    if args.command == "serve":
        import uvicorn

        from sovrano.presentation.api.app import create_app

        host = args.host or config.server.host
        port = args.port or config.server.port
        log_level = (args.log_level or config.server.log_level).lower()
        if args.host:
            config = config.model_copy(
                update={"server": config.server.model_copy(update={"host": args.host})}
            )
        if args.port:
            config = config.model_copy(
                update={"server": config.server.model_copy(update={"port": args.port})}
            )
        app = create_app(config)
        try:
            uvicorn.run(app, host=host, port=port, log_level=log_level)
        except KeyboardInterrupt:
            return 130
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
