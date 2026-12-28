# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import logging
from typing import Literal

from sovrano.application.config import RoutingConfig
from sovrano.application.routing.classifier import TaskClassifier
from sovrano.domain.entities import ChatMessage, RouteName, RoutingDecision, TaskProfile

logger = logging.getLogger(__name__)

MIN_CODE_SCORE_FOR_COLLABORATION = 0.28
MIN_STRUCTURAL_COLLABORATION = 0.5


class ModelRouter:
    def __init__(self, config: RoutingConfig, classifier: TaskClassifier | None = None) -> None:
        self._config = config
        self._classifier = classifier or TaskClassifier(config)

    def extract_user_text(self, messages: list[ChatMessage]) -> str:
        for message in reversed(messages):
            if message.role == "user" and message.content.strip():
                return message.content
        for message in reversed(messages):
            if message.content.strip():
                return message.content
        return ""

    def decide(
        self,
        messages: list[ChatMessage],
        *,
        strategy: str | None = None,
    ) -> RoutingDecision:
        effective_strategy = strategy or self._config.strategy
        user_text = self.extract_user_text(messages)
        profile = self._classifier.analyze(messages, user_text)
        if effective_strategy in {"core", "code", "collaboration"}:
            route: RouteName = effective_strategy  # type: ignore[assignment]
            reason = f"Estratégia explícita de roteamento: {effective_strategy}."
        else:
            route, reason = self._auto_route(profile)
        engines: list[Literal["core", "code"]] = (
            ["core"] if route == "core" else ["code"] if route == "code" else ["core", "code"]
        )
        logger.debug(
            "Roteamento decidido route=%s code=%.3f collaboration=%.3f complexity=%.3f context_inherited=%s",
            route,
            profile.code_score,
            profile.collaboration_score,
            profile.complexity_score,
            profile.context_inherited,
        )
        return RoutingDecision(
            requested_strategy=effective_strategy,
            route=route,
            engines=engines,
            reason=reason,
            profile=profile,
        )

    def _auto_route(self, profile: TaskProfile) -> tuple[RouteName, str]:
        if self._config.strategy == "collaboration":
            return "collaboration", "Estratégia configurada para colaboração."
        has_strong_collaboration_structure = (
            profile.signals.get("structural_collaboration", 0.0) >= MIN_STRUCTURAL_COLLABORATION
        )
        if profile.collaboration_score >= self._config.collaboration_threshold and (
            profile.code_score >= MIN_CODE_SCORE_FOR_COLLABORATION
            or has_strong_collaboration_structure
        ):
            return (
                "collaboration",
                "Tarefa combina planejamento/arquitetura e implementação: Core planeja, Code implementa e o resultado é consolidado.",
            )
        if profile.code_score >= self._config.code_threshold:
            return "code", "Sinais de engenharia de software/código acima do limite configurado."
        if (
            profile.complexity_score >= self._config.complexity_threshold
            and profile.code_score >= 0.3
        ):
            return "code", "Tarefa complexa com contexto técnico de implementação."
        return (
            "core",
            "Tarefa geral, de conversação, planejamento ou raciocínio sem necessidade predominante de código.",
        )
