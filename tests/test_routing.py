# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import pytest

from sovrano.application.config import RoutingConfig
from sovrano.application.routing.router import ModelRouter
from sovrano.domain.entities import ChatMessage


def _router(**overrides) -> ModelRouter:
    return ModelRouter(RoutingConfig(**overrides))


def _decide(text: str, *, router: ModelRouter | None = None, messages=None, strategy=None):
    active_router = router or _router()
    history = messages or [ChatMessage(role="user", content=text)]
    return active_router.decide(history, strategy=strategy)


@pytest.mark.parametrize(
    "text",
    [
        "Olá, tudo bem?",
        "Organize minha semana de trabalho e me dê prioridades.",
        "Me ajude a planejar uma viagem para o litoral com minha família.",
        "Explique a diferença entre clima e tempo.",
        "Quais livros você recomenda sobre história?",
    ],
)
def test_conversation_and_planning_tasks_route_to_core(text: str) -> None:
    decision = _decide(text)
    assert decision.route == "core"
    assert decision.engines == ["core"]


@pytest.mark.parametrize(
    "text",
    [
        "Crie uma consulta SQL que liste os clientes ativos dos últimos 30 dias.",
        "Estou recebendo NullPointerException no meu código Java ao chamar o serviço de pagamento.",
        "Explique o que este trecho de código faz:\n```python\ndef soma(a, b): return a + b\n```",
        "Refatore este componente React para melhorar a legibilidade.",
        "Implemente um endpoint FastAPI com validação e testes.",
        "SELECT nome FROM clientes WHERE ativo = 1",
        "```rust\nfn main() { let valor = 1; }\n```",
    ],
)
def test_code_tasks_route_to_code(text: str) -> None:
    decision = _decide(text)
    assert decision.route == "code"
    assert decision.engines == ["code"]
    assert decision.profile.code_score >= 0.45


def test_complex_planning_plus_implementation_routes_to_collaboration() -> None:
    text = (
        "Projete a arquitetura de um sistema de cadastro e implemente o backend em FastAPI "
        "com testes automatizados."
    )
    decision = _decide(text)
    assert decision.route == "collaboration"
    assert decision.engines == ["core", "code"]
    assert decision.profile.collaboration_score >= 0.55
    assert "Consolidad" in decision.reason or "consolidado" in decision.reason.lower()


@pytest.mark.parametrize(
    "strategy,expected", [("core", "core"), ("code", "code"), ("collaboration", "collaboration")]
)
def test_explicit_strategy_overrides_classifier(strategy: str, expected: str) -> None:
    decision = _decide("Olá, tudo bem?", strategy=strategy)
    assert decision.route == expected
    assert decision.requested_strategy == strategy


def test_follow_up_inherits_code_context_from_history() -> None:
    history = [
        ChatMessage(role="user", content="Implemente uma função Python que valide CPF."),
        ChatMessage(
            role="assistant",
            content="```python\ndef valida_cpf(valor):\n    return len(valor) == 11\n```",
        ),
        ChatMessage(role="user", content="Agora corrija o erro."),
    ]
    router = _router()
    decision = router.decide(history)
    standalone = router.decide([ChatMessage(role="user", content="Agora corrija o erro.")])
    assert decision.profile.context_inherited is True
    assert decision.profile.signals.get("assistant_code_context") == 1.0
    assert decision.profile.code_score >= standalone.profile.code_score
    assert decision.route == "code"


def test_follow_up_does_not_inherit_when_disabled() -> None:
    history = [
        ChatMessage(role="user", content="Implemente uma função Python que valide CPF."),
        ChatMessage(role="user", content="Agora corrija o erro."),
    ]
    decision = _decide("", router=_router(inherit_context=False), messages=history)
    assert decision.profile.context_inherited is False


def test_classifier_uses_structure_beyond_keywords() -> None:
    code_without_keywords = (
        "```\nconst total = itens.reduce((acc, item) => acc + item.valor, 0);\n```"
    )
    decision = _decide(code_without_keywords)
    assert decision.route == "code"
    assert decision.profile.signals["structural_code"] > 0.5

    general = _decide("Quero preparar um jantar especial para visitas.")
    assert general.route == "core"
    assert general.profile.signals["structural_code"] < 0.2


def test_profile_scores_are_bounded_and_language_detected() -> None:
    pt = _decide("Como corrigir este erro no meu código Python?")
    en = _decide("How do I fix this bug in my JavaScript function?")
    assert pt.profile.language == "pt-BR"
    assert en.profile.language == "en"
    for profile in (pt.profile, en.profile):
        for field in (
            "code_score",
            "general_score",
            "reasoning_score",
            "collaboration_score",
            "complexity_score",
            "tool_need_score",
        ):
            value = getattr(profile, field)
            assert 0.0 <= value <= 1.0


def test_routing_config_validation() -> None:
    with pytest.raises(ValueError):
        RoutingConfig(classifier_weight=0, structure_weight=0)


def test_router_extracts_last_user_message() -> None:
    router = _router()
    messages = [
        ChatMessage(role="user", content="primeira"),
        ChatMessage(role="assistant", content="resposta"),
        ChatMessage(role="user", content="segunda"),
    ]
    assert router.extract_user_text(messages) == "segunda"
