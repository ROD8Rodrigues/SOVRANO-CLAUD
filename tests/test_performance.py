# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import time

from sovrano.application.config import RoutingConfig
from sovrano.application.routing.router import ModelRouter
from sovrano.domain.entities import ChatMessage


def test_router_overhead_is_bounded() -> None:
    router = ModelRouter(RoutingConfig())
    samples = [
        "Olá, tudo bem?",
        "Crie uma consulta SQL para listar clientes ativos dos últimos 30 dias.",
        "Projete a arquitetura de um sistema de cadastro e implemente o backend com testes.",
    ]
    router.decide([ChatMessage(role="user", content=samples[0])])
    decisions = 150
    started = time.perf_counter()
    for index in range(decisions):
        router.decide([ChatMessage(role="user", content=samples[index % len(samples)])])
    elapsed_ms = (time.perf_counter() - started) * 1000
    average_ms = elapsed_ms / decisions
    assert average_ms < 25.0, f"Overhead médio do roteador alto demais: {average_ms:.2f} ms"
