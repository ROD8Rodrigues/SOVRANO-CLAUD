from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sovrano.application.config import AppConfig, FallbackConfig, ModelSlotConfig
from sovrano.application.memory.service import SharedMemoryService
from sovrano.application.routing.router import ModelRouter
from sovrano.application.system_prompt import PromptTemplate, SystemPromptLoader
from sovrano.application.tools.registry import ToolContext, ToolRegistry, parse_tool_arguments
from sovrano.domain.entities import (
    EngineRequest,
    EngineResult,
    ModelAvailability,
    ProviderChunk,
    ResourceSnapshot,
    RoutingDecision,
    StreamEvent,
    TokenUsage,
)
from sovrano.domain.errors import (
    GenerationCancelledError,
    ModelUnavailableError,
    ProviderError,
    RequestTimeoutError,
    SovranoError,
    ToolError,
    ValidationError,
)
from sovrano.domain.interfaces import InferenceProvider, ResourceMonitor
from sovrano.infrastructure.inference.registry import ProviderRegistry
from sovrano.infrastructure.monitoring.resources import check_model_compatibility
from sovrano.version import ENGINE_NAME, PUBLIC_MODEL_ID, VERSION

logger = logging.getLogger(__name__)

AVAILABILITY_CACHE_SECONDS = 5.0
SLOT_NAMES = ("core", "code")
SLOT_DISPLAY_NAMES = {"core": "SOVRANO Core", "code": "SOVRANO Code"}
CODE_ALTERNATIVE_SUGGESTION = (
    "Alternativa sugerida (requer aprovação explícita do usuário): configurar no slot 'code' "
    "um modelo de código menor e compatível, como Qwen2.5-Coder-1.5B-Instruct ou Qwen3-1.7B, "
    "sem substituição automática do modelo solicitado."
)
MAX_STAGE_OUTPUT_CHARS = 14000
MAX_VERIFICATION_OUTPUT_CHARS = 8000


@dataclass
class ResolvedModel:
    slot: str
    display_name: str
    provider_name: str
    provider: InferenceProvider
    model: str
    context_window: int
    fallback_used: bool = False


@dataclass
class PreparedRequest:
    request: EngineRequest
    request_id: str
    decision: RoutingDecision
    base_system_prompt: str
    system_prompt: PromptTemplate
    conversation_messages: list[dict[str, Any]]
    memory_hits_count: int
    memory_mode: str
    routing_ms: float
    memory_ms: float
    tools_for_model: list[dict[str, Any]] | None
    tool_choice: Any | None
    deadline: float
    started_perf: float
    user_text: str

    def build_messages(
        self,
        *,
        role_prompt: str = "",
        extra_messages: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        system_parts = [self.base_system_prompt]
        for message in self.request.messages:
            if message.role == "system" and message.content.strip():
                system_parts.append(message.content.strip())
        if role_prompt:
            system_parts.append(role_prompt)
        messages: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(system_parts)}]
        messages.extend(dict(message) for message in self.conversation_messages)
        if extra_messages:
            messages.extend(extra_messages)
        return messages

    def base_metadata(
        self,
        *,
        route: str,
        engines: list[str],
        resolved_models: dict[str, ResolvedModel],
        timings: dict[str, float],
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fallback_used = any(model.fallback_used for model in resolved_models.values())
        metadata: dict[str, Any] = {
            "engine": ENGINE_NAME,
            "version": VERSION,
            "model": PUBLIC_MODEL_ID,
            "request_id": self.request_id,
            "route": route,
            "engines": engines,
            "routing": {
                "strategy": self.decision.requested_strategy,
                "reason": self.decision.reason,
                "profile": self.decision.profile.model_dump(),
            },
            "memory": {
                "used": self.memory_hits_count,
                "mode": self.memory_mode,
            },
            "prompt_version": self.system_prompt.version,
            "fallback_used": fallback_used,
            "providers": {slot: model.provider_name for slot, model in resolved_models.items()},
            "internal_models": {slot: model.model for slot, model in resolved_models.items()},
            "timings_ms": {key: round(value, 2) for key, value in timings.items()},
        }
        if extra:
            metadata = _merge_metadata(metadata, extra)
            metadata["fallback_used"] = fallback_used or bool(extra.get("fallback_used"))
        return metadata


@dataclass
class CollaborationState:
    final_messages: list[dict[str, Any]]
    resolved_final: ResolvedModel
    resolved_models: dict[str, ResolvedModel]
    metadata_extra: dict[str, Any]
    usage: TokenUsage = field(default_factory=TokenUsage)
    timings: dict[str, float] = field(default_factory=dict)


def _merge_metadata(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def _add_usage(left: TokenUsage, right: TokenUsage | None) -> TokenUsage:
    if right is None:
        return left
    return TokenUsage(
        prompt_tokens=left.prompt_tokens + right.prompt_tokens,
        completion_tokens=left.completion_tokens + right.completion_tokens,
        total_tokens=left.total_tokens + right.total_tokens,
    )


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[conteúdo truncado para caber no contexto]"


class SovranoEngine:
    def __init__(
        self,
        config: AppConfig,
        providers: ProviderRegistry,
        memory_service: SharedMemoryService,
        resource_monitor: ResourceMonitor,
        tools: ToolRegistry,
        prompt_loader: SystemPromptLoader | None = None,
    ) -> None:
        self._config = config
        self._providers = providers
        self._memory = memory_service
        self._monitor = resource_monitor
        self._tools = tools
        self._prompts = prompt_loader or SystemPromptLoader()
        self._router = ModelRouter(config.routing)
        self._semaphore = asyncio.Semaphore(config.resources.max_concurrent_requests)
        self._availability_cache: tuple[float, dict[str, ModelAvailability]] | None = None
        self._last_used: dict[str, float] = {}
        self._idle_task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()
        self._started_at = time.time()
        self._stats: dict[str, int] = {
            "requests_total": 0,
            "requests_failed": 0,
            "requests_cancelled": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }
        self._verification_runner = None

    def _verification(self):
        if self._verification_runner is None:
            from sovrano.application.orchestration.verification import VerificationRunner

            self._verification_runner = VerificationRunner()
        return self._verification_runner

    async def startup(self) -> None:
        purged = await self._memory.purge_expired()
        if purged:
            logger.info("Registros de memória expirados removidos: %s", purged)
        system_prompt = self._prompts.load("system")
        logger.info(
            "SOVRANO Claud iniciado version=%s prompt_version=%s host=%s",
            VERSION,
            system_prompt.version,
            self._config.server.host,
        )
        if (
            not self._config.security.api_key
            and not self._config.security.admin_api_key
            and self._config.server.host not in {"127.0.0.1", "localhost", "::1"}
        ):
            logger.warning(
                "Servidor configurado em %s sem chaves de API; mantenha acesso restrito à rede local.",
                self._config.server.host,
            )
        if self._config.resources.idle_unload_seconds > 0:
            self._idle_task = asyncio.create_task(self._idle_unload_loop(), name="sovrano-idle-unload")

    async def shutdown(self) -> None:
        self._shutdown_event.set()
        if self._idle_task is not None:
            self._idle_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._idle_task
            self._idle_task = None
        await self._providers.close_all()
        self._memory.close()

    # ------------------------------------------------------------------ availability

    def invalidate_availability_cache(self) -> None:
        self._availability_cache = None

    @staticmethod
    def _model_installed(installed_models: list[str], wanted: str) -> bool:
        for candidate in installed_models:
            if candidate == wanted:
                return True
            if ":" not in wanted and candidate == f"{wanted}:latest":
                return True
        return False

    def _slot_config(self, slot: str) -> ModelSlotConfig:
        if slot == "core":
            return self._config.models.core
        if slot == "code":
            return self._config.models.code
        raise ValidationError(f"Slot interno inválido: {slot}")

    async def _describe_slot(
        self,
        slot: str,
        snapshot: ResourceSnapshot,
    ) -> ModelAvailability:
        slot_config = self._slot_config(slot)
        display_name = SLOT_DISPLAY_NAMES[slot]
        reasons: list[str] = []
        configured = True
        provider_available = False
        installed = False
        loaded = False
        compatible, compat_reason = check_model_compatibility(
            slot_config,
            snapshot,
            enforce_memory_budget=self._config.resources.enforce_memory_budget,
            memory_budget_fraction=self._config.resources.memory_budget_fraction,
        )
        if not compatible:
            reasons.append(compat_reason or "Modelo incompatível com o orçamento de memória.")
        if not self._providers.has(slot_config.provider):
            configured = False
            reasons.append(
                f"Provedor '{slot_config.provider}' não está habilitado ou configurado."
            )
        else:
            provider = self._providers.get(slot_config.provider)
            try:
                installed_models = await provider.list_models()
                provider_available = True
                installed = self._model_installed(installed_models, slot_config.provider_model)
                if not installed:
                    reasons.append(
                        f"Modelo '{slot_config.provider_model}' não instalado no provedor "
                        f"'{slot_config.provider}'. Instale-o explicitamente (ex.: ollama pull "
                        f"{slot_config.provider_model})."
                    )
                else:
                    try:
                        running = await provider.running_models()
                        loaded = self._model_installed(running, slot_config.provider_model)
                    except SovranoError:
                        loaded = False
            except SovranoError as exc:
                reasons.append(f"Provedor '{slot_config.provider}' indisponível: {exc.message}")
            except Exception as exc:
                logger.warning("Falha ao consultar provedor %s: %s", slot_config.provider, exc)
                reasons.append(f"Provedor '{slot_config.provider}' indisponível: {exc}")
        available = configured and provider_available and installed and compatible
        return ModelAvailability(
            slot=slot,  # type: ignore[arg-type]
            display_name=display_name,
            provider=slot_config.provider,
            provider_model=slot_config.provider_model,
            configured=configured,
            provider_available=provider_available,
            installed=installed,
            loaded=loaded,
            compatible=compatible,
            available=available,
            estimated_memory_gb=slot_config.estimated_memory_gb,
            context_window=slot_config.context_window,
            reason=None if available else " ".join(reasons) or "Modelo indisponível.",
            fallback_configured=slot_config.fallback is not None,
        )

    async def get_availability(self, *, force: bool = False) -> dict[str, ModelAvailability]:
        now = time.monotonic()
        if (
            not force
            and self._availability_cache is not None
            and now - self._availability_cache[0] < AVAILABILITY_CACHE_SECONDS
        ):
            return self._availability_cache[1]
        snapshot = self._monitor.snapshot()
        described = await asyncio.gather(
            *(self._describe_slot(slot, snapshot) for slot in SLOT_NAMES)
        )
        availability = dict(zip(SLOT_NAMES, described, strict=True))
        self._availability_cache = (now, availability)
        return availability

    async def _fallback_status(
        self,
        fallback: FallbackConfig,
        snapshot: ResourceSnapshot,
    ) -> tuple[bool, str | None]:
        if not self._providers.has(fallback.provider):
            return False, f"provedor '{fallback.provider}' não está habilitado"
        if (
            self._config.resources.enforce_memory_budget
            and fallback.estimated_memory_gb > 0
        ):
            budget_gb = (
                snapshot.memory_total_gb * self._config.resources.memory_budget_fraction
            )
            if fallback.estimated_memory_gb > budget_gb:
                return (
                    False,
                    f"requer aproximadamente {fallback.estimated_memory_gb:.1f} GB, acima do "
                    f"orçamento de {budget_gb:.1f} GB",
                )
        provider = self._providers.get(fallback.provider)
        try:
            models = await provider.list_models()
        except SovranoError as exc:
            return False, f"provedor indisponível: {exc.message}"
        if not self._model_installed(models, fallback.model):
            return False, f"modelo '{fallback.model}' não instalado no provedor '{fallback.provider}'"
        return True, None

    async def _resolve_slot(
        self,
        slot: str,
        availability: dict[str, ModelAvailability],
    ) -> ResolvedModel:
        slot_config = self._slot_config(slot)
        primary = availability[slot]
        if primary.available:
            provider = self._providers.get(slot_config.provider)
            return ResolvedModel(
                slot=slot,
                display_name=SLOT_DISPLAY_NAMES[slot],
                provider_name=slot_config.provider,
                provider=provider,
                model=slot_config.provider_model,
                context_window=slot_config.context_window,
            )
        parts = [primary.reason or "Modelo indisponível."]
        if slot == "code" and not primary.compatible:
            parts.append(CODE_ALTERNATIVE_SUGGESTION)
        fallback = slot_config.fallback
        if fallback is not None:
            snapshot = self._monitor.snapshot()
            fallback_ok, fallback_reason = await self._fallback_status(fallback, snapshot)
            if fallback_ok:
                logger.warning(
                    "Fallback explícito usado no slot %s: provider=%s model=%s",
                    slot,
                    fallback.provider,
                    fallback.model,
                )
                return ResolvedModel(
                    slot=slot,
                    display_name=SLOT_DISPLAY_NAMES[slot],
                    provider_name=fallback.provider,
                    provider=self._providers.get(fallback.provider),
                    model=fallback.model,
                    context_window=fallback.context_window,
                    fallback_used=True,
                )
            parts.append(
                f"Fallback explícito '{fallback.provider}/{fallback.model}' também indisponível: "
                f"{fallback_reason}."
            )
        raise ModelUnavailableError(" ".join(parts))

    def _mark_used(self, resolved: ResolvedModel) -> None:
        self._last_used[f"{resolved.provider_name}:{resolved.model}"] = time.monotonic()

    # ------------------------------------------------------------------ preparation

    def _validate_request(self, request: EngineRequest) -> None:
        if not request.messages:
            raise ValidationError("A lista de mensagens não pode ficar vazia.")
        if not any(message.role != "system" for message in request.messages):
            raise ValidationError("É necessário ao menos uma mensagem de usuário ou assistente.")
        if len(request.messages) > self._config.limits.max_messages:
            raise ValidationError(
                f"A requisição excede o limite de {self._config.limits.max_messages} mensagens."
            )
        total_chars = 0
        for message in request.messages:
            if len(message.content) > self._config.limits.max_message_chars:
                raise ValidationError(
                    "Uma mensagem excede o limite de "
                    f"{self._config.limits.max_message_chars} caracteres."
                )
            total_chars += len(message.content)
        if request.options.max_tokens > self._config.limits.max_tokens_limit:
            raise ValidationError(
                f"max_tokens excede o limite configurado de {self._config.limits.max_tokens_limit}."
            )
        for tool in request.tools or []:
            function = tool.get("function") if isinstance(tool, dict) else None
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                raise ValidationError(
                    "Cada ferramenta deve seguir o formato OpenAI com function.name."
                )

    def _build_tools(self, request: EngineRequest) -> tuple[list[dict[str, Any]] | None, Any | None]:
        client_tools = list(request.tools or [])
        client_names = {
            tool["function"]["name"] for tool in client_tools if isinstance(tool.get("function"), dict)
        }
        builtin_definitions: list[dict[str, Any]] = []
        if self._config.tools.auto_builtin_tools and self._tools.names():
            builtin_definitions = [
                definition
                for definition in self._tools.definitions()
                if definition["function"]["name"] not in client_names
            ]
        merged = [*client_tools, *builtin_definitions]
        if not merged:
            return None, None
        tool_choice = request.tool_choice if request.tool_choice is not None else None
        return merged, tool_choice

    async def _prepare(
        self,
        request: EngineRequest,
        request_id: str,
        started_perf: float,
        started_loop: float,
    ) -> PreparedRequest:
        self._validate_request(request)
        routing_started = time.perf_counter()
        decision = self._router.decide(request.messages, strategy=request.route_strategy)
        if decision.route == "collaboration" and not self._config.collaboration.enabled:
            fallback_route = (
                "code"
                if decision.profile.code_score >= self._config.routing.code_threshold
                else "core"
            )
            decision = decision.model_copy(
                update={
                    "route": fallback_route,
                    "engines": ["code"] if fallback_route == "code" else ["core"],
                    "reason": (
                        decision.reason
                        + " Colaboração desabilitada na configuração; usando "
                        + ("SOVRANO Code." if fallback_route == "code" else "SOVRANO Core.")
                    ),
                }
            )
        routing_ms = (time.perf_counter() - routing_started) * 1000
        memory_started = time.perf_counter()
        memory_context = ""
        memory_mode = "disabled"
        memory_hits_count = 0
        if request.use_memory:
            query = self._router.extract_user_text(request.messages).strip()[:2000]
            if query:
                try:
                    hits, memory_mode = await self._memory.search(
                        query,
                        top_k=self._config.memory.top_k,
                        conversation_id=request.conversation_id,
                    )
                    memory_hits_count = len(hits)
                    memory_context = self._memory.format_context(hits)
                except Exception as exc:
                    logger.warning("Falha ao recuperar memória para a requisição: %s", exc)
                    memory_mode = "error_fallback"
            else:
                memory_mode = "empty"
        memory_ms = (time.perf_counter() - memory_started) * 1000
        system_prompt = self._prompts.load("system")
        system_parts = [system_prompt.content]
        if memory_context:
            system_parts.append(memory_context)
        base_system_prompt = "\n\n".join(system_parts)
        conversation_messages = [
            message.to_provider_message()
            for message in request.messages
            if message.role != "system"
        ]
        tools_for_model, tool_choice = self._build_tools(request)
        if decision.route == "collaboration":
            overall = min(
                self._config.limits.request_timeout_seconds,
                self._config.collaboration.total_timeout_seconds,
            )
        else:
            overall = self._config.limits.request_timeout_seconds
        deadline = started_loop + overall
        return PreparedRequest(
            request=request,
            request_id=request_id,
            decision=decision,
            base_system_prompt=base_system_prompt,
            system_prompt=system_prompt,
            conversation_messages=conversation_messages,
            memory_hits_count=memory_hits_count,
            memory_mode=memory_mode,
            routing_ms=routing_ms,
            memory_ms=memory_ms,
            tools_for_model=tools_for_model,
            tool_choice=tool_choice,
            deadline=deadline,
            started_perf=started_perf,
            user_text=self._router.extract_user_text(request.messages),
        )

    # ------------------------------------------------------------------ streaming primitives

    async def _next_chunk(
        self,
        iterator: AsyncIterator[ProviderChunk],
        token,
        deadline: float,
    ) -> ProviderChunk:
        if token.is_cancelled():
            raise GenerationCancelledError()
        loop = asyncio.get_running_loop()
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise RequestTimeoutError()
        next_task = asyncio.ensure_future(anext(iterator))
        cancel_task = asyncio.ensure_future(token.wait())
        try:
            done, pending = await asyncio.wait(
                {next_task, cancel_task},
                timeout=remaining,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                raise RequestTimeoutError()
            if cancel_task in done and token.is_cancelled():
                if next_task in pending:
                    next_task.cancel()
                    await asyncio.gather(next_task, return_exceptions=True)
                raise GenerationCancelledError()
            if cancel_task in pending:
                cancel_task.cancel()
                await asyncio.gather(cancel_task, return_exceptions=True)
            return next_task.result()
        except BaseException:
            for task in (next_task, cancel_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(next_task, cancel_task, return_exceptions=True)
            raise

    async def _iter_provider_stream(
        self,
        provider: InferenceProvider,
        *,
        model: str,
        messages: list[dict[str, Any]],
        options,
        tools: list[dict[str, Any]] | None,
        tool_choice: Any | None,
        token,
        deadline: float,
    ) -> AsyncIterator[ProviderChunk]:
        iterator = provider.chat_stream(
            model=model,
            messages=messages,
            options=options,
            tools=tools,
            tool_choice=tool_choice,
        )
        try:
            while True:
                try:
                    chunk = await self._next_chunk(iterator, token, deadline)
                except StopAsyncIteration:
                    break
                yield chunk
        finally:
            with suppress(Exception):
                await iterator.aclose()

    async def _collect_provider(
        self,
        resolved: ResolvedModel,
        *,
        messages: list[dict[str, Any]],
        options,
        tools: list[dict[str, Any]] | None,
        tool_choice: Any | None,
        token,
        deadline: float,
    ) -> EngineResult:
        content_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        finish_reason: str | None = None
        usage: TokenUsage | None = None
        async for chunk in self._iter_provider_stream(
            resolved.provider,
            model=resolved.model,
            messages=messages,
            options=options,
            tools=tools,
            tool_choice=tool_choice,
            token=token,
            deadline=deadline,
        ):
            if chunk.content:
                content_parts.append(chunk.content)
            if chunk.tool_calls:
                tool_calls.extend(chunk.tool_calls)
            if chunk.finish_reason:
                finish_reason = chunk.finish_reason
            if chunk.usage is not None:
                usage = chunk.usage
        return EngineResult(
            content="".join(content_parts),
            tool_calls=tool_calls,
            finish_reason=finish_reason or ("tool_calls" if tool_calls else "stop"),
            usage=usage or TokenUsage(),
        )

    def _stage_deadline(self, prepared: PreparedRequest, loop_now: float, timeout_seconds: float) -> float:
        return min(prepared.deadline, loop_now + timeout_seconds)

    @staticmethod
    def _tool_name(call: dict[str, Any]) -> str:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict):
            return ""
        return str(function.get("name") or "")

    async def _run_tool_loop(
        self,
        prepared: PreparedRequest,
        resolved: ResolvedModel,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_choice: Any | None,
        token,
        deadline: float,
    ) -> EngineResult:
        options = prepared.request.options.model_copy(
            update={"num_ctx": prepared.request.options.num_ctx or resolved.context_window}
        )
        working_messages = list(messages)
        accumulated_usage = TokenUsage()
        tool_iterations = self._config.resources.tool_max_iterations
        tool_context = ToolContext(
            approved_tools=frozenset(prepared.request.approved_tools),
            conversation_id=prepared.request.conversation_id,
        )
        for iteration in range(tool_iterations + 1):
            result = await self._collect_provider(
                resolved,
                messages=working_messages,
                options=options,
                tools=tools,
                tool_choice=tool_choice,
                token=token,
                deadline=deadline,
            )
            accumulated_usage = _add_usage(accumulated_usage, result.usage)
            if not result.tool_calls:
                result.usage = accumulated_usage
                return result
            all_registered = all(
                self._tools.has(self._tool_name(call)) for call in result.tool_calls
            )
            if not all_registered:
                result.usage = accumulated_usage
                if not result.finish_reason:
                    result.finish_reason = "tool_calls"
                return result
            if iteration >= tool_iterations:
                raise ToolError(
                    "Limite máximo de iterações de ferramentas atingido.", status_code=502
                )
            working_messages.append(
                {
                    "role": "assistant",
                    "content": result.content or "",
                    "tool_calls": result.tool_calls,
                }
            )
            for index, call in enumerate(result.tool_calls):
                name = self._tool_name(call)
                call_id = str(call.get("id") or f"call_{iteration}_{index}")
                raw_arguments = (call.get("function") or {}).get("arguments")
                try:
                    arguments = parse_tool_arguments(raw_arguments)
                    output = await self._tools.execute(name, arguments, tool_context)
                except ToolError as exc:
                    output = json.dumps({"error": exc.message}, ensure_ascii=False)
                except Exception:
                    logger.exception("Erro inesperado na execução da ferramenta %s", name)
                    output = json.dumps(
                        {"error": "Falha interna ao executar a ferramenta."},
                        ensure_ascii=False,
                    )
                working_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": name,
                        "content": output,
                    }
                )
            tool_choice = None
        raise ToolError("Limite máximo de iterações de ferramentas atingido.", status_code=502)

    # ------------------------------------------------------------------ single completion

    async def _complete_single(
        self,
        prepared: PreparedRequest,
        resolved: ResolvedModel,
        token,
    ) -> EngineResult:
        started = time.perf_counter()
        messages = prepared.build_messages()
        result = await self._run_tool_loop(
            prepared,
            resolved,
            messages=messages,
            tools=prepared.tools_for_model,
            tool_choice=prepared.tool_choice,
            token=token,
            deadline=prepared.deadline,
        )
        provider_ms = (time.perf_counter() - started) * 1000
        route = resolved.slot
        engines = [resolved.display_name]
        result.metadata = prepared.base_metadata(
            route=route,
            engines=engines,
            resolved_models={resolved.slot: resolved},
            timings={
                "routing_ms": prepared.routing_ms,
                "memory_ms": prepared.memory_ms,
                "provider_ms": provider_ms,
            },
        )
        return result

    # ------------------------------------------------------------------ collaboration

    async def _run_collaboration_stages(
        self,
        prepared: PreparedRequest,
        availability: dict[str, ModelAvailability],
        token,
    ) -> CollaborationState:
        core_resolved = await self._resolve_slot("core", availability)
        code_resolved = await self._resolve_slot("code", availability)
        resolved_models = {"core": core_resolved, "code": code_resolved}
        for resolved in resolved_models.values():
            self._mark_used(resolved)
        stage_timeout = self._config.collaboration.stage_timeout_seconds
        options_core = prepared.request.options.model_copy(
            update={"num_ctx": prepared.request.options.num_ctx or core_resolved.context_window}
        )
        options_code = prepared.request.options.model_copy(
            update={"num_ctx": prepared.request.options.num_ctx or code_resolved.context_window}
        )
        usage = TokenUsage()
        timings: dict[str, float] = {}
        loop = asyncio.get_running_loop()

        started = time.perf_counter()
        planner_prompt = self._prompts.role_prompt("planner")
        plan_messages = prepared.build_messages(role_prompt=planner_prompt)
        plan_result = await self._collect_provider(
            core_resolved,
            messages=plan_messages,
            options=options_core,
            tools=None,
            tool_choice=None,
            token=token,
            deadline=self._stage_deadline(prepared, loop.time(), stage_timeout),
        )
        if not plan_result.content.strip():
            raise ProviderError("SOVRANO Core retornou um plano vazio na etapa de colaboração.")
        plan_text = _truncate(plan_result.content.strip(), MAX_STAGE_OUTPUT_CHARS)
        usage = _add_usage(usage, plan_result.usage)
        timings["plan_ms"] = (time.perf_counter() - started) * 1000

        started = time.perf_counter()
        code_prompt = self._prompts.role_prompt("code")
        code_extra = (
            "Plano elaborado pelo SOVRANO Core para o pedido acima:\n\n"
            f"{plan_text}\n\n"
            "Agora produza a implementação completa, correta e objetiva desse plano."
        )
        implementation_messages = prepared.build_messages(
            role_prompt=code_prompt,
            extra_messages=[{"role": "user", "content": code_extra}],
        )
        implementation_result = await self._collect_provider(
            code_resolved,
            messages=implementation_messages,
            options=options_code,
            tools=None,
            tool_choice=None,
            token=token,
            deadline=self._stage_deadline(prepared, loop.time(), stage_timeout),
        )
        if not implementation_result.content.strip():
            raise ProviderError("SOVRANO Code retornou uma implementação vazia na colaboração.")
        implementation_text = _truncate(
            implementation_result.content.strip(), MAX_STAGE_OUTPUT_CHARS
        )
        usage = _add_usage(usage, implementation_result.usage)
        timings["implement_ms"] = (time.perf_counter() - started) * 1000

        started = time.perf_counter()
        verification_report = await self._run_authorized_verification(prepared)
        verification_block = verification_report.format_for_prompt()
        if len(verification_block) > MAX_VERIFICATION_OUTPUT_CHARS:
            verification_block = verification_block[:MAX_VERIFICATION_OUTPUT_CHARS] + "\n...[truncado]"
        review_extra = (
            f"Pedido original do usuário:\n{prepared.user_text}\n\n"
            f"Plano:\n{plan_text}\n\n"
            f"Implementação:\n{implementation_text}\n\n"
            f"Resultado das verificações:\n{verification_block}\n\n"
            "Revise a implementação em relação ao pedido original e ao plano."
        )
        review_messages = prepared.build_messages(
            role_prompt=self._prompts.role_prompt("verifier"),
            extra_messages=[{"role": "user", "content": review_extra}],
        )
        review_result = await self._collect_provider(
            core_resolved,
            messages=review_messages,
            options=options_core,
            tools=None,
            tool_choice=None,
            token=token,
            deadline=self._stage_deadline(prepared, loop.time(), stage_timeout),
        )
        review_text = _truncate(review_result.content.strip(), MAX_STAGE_OUTPUT_CHARS)
        usage = _add_usage(usage, review_result.usage)
        timings["verify_ms"] = (time.perf_counter() - started) * 1000

        consolidator_slot = self._config.collaboration.consolidator
        resolved_final = resolved_models[consolidator_slot]
        consolidation_extra = (
            f"Pedido original do usuário:\n{prepared.user_text}\n\n"
            f"Plano:\n{plan_text}\n\n"
            f"Implementação:\n{implementation_text}\n\n"
            f"Revisão:\n{review_text or 'Nenhum problema adicional apontado.'}\n\n"
            f"Resultado das verificações:\n{verification_block}\n\n"
            "Entregue agora a resposta final consolidada para o usuário."
        )
        final_messages = prepared.build_messages(
            role_prompt=self._prompts.role_prompt("consolidator"),
            extra_messages=[{"role": "user", "content": consolidation_extra}],
        )
        stages = [
            {"name": "plan", "engine": "core", "engine_name": "SOVRANO Core"},
            {"name": "implement", "engine": "code", "engine_name": "SOVRANO Code"},
            {"name": "verify", "engine": "core", "engine_name": "SOVRANO Core"},
            {
                "name": "consolidate",
                "engine": consolidator_slot,
                "engine_name": SLOT_DISPLAY_NAMES[consolidator_slot],
            },
        ]
        metadata_extra: dict[str, Any] = {
            "route": "collaboration",
            "engines": ["SOVRANO Core", "SOVRANO Code"],
            "stages": stages,
            "verification": verification_report.metadata(),
            "stage_timings_ms": {key: round(value, 2) for key, value in timings.items()},
        }
        logger.info(
            "Colaboração concluída etapas=%s fallback=%s",
            len(stages),
            any(model.fallback_used for model in resolved_models.values()),
        )
        return CollaborationState(
            final_messages=final_messages,
            resolved_final=resolved_final,
            resolved_models=resolved_models,
            metadata_extra=metadata_extra,
            usage=usage,
            timings=timings,
        )

    def _resolve_workspace_cwd(self) -> Path | None:
        for root in self._config.resources.allowed_workspace_roots:
            if not root.strip():
                continue
            candidate = Path(root).expanduser().resolve()
            if candidate.exists() and candidate.is_dir():
                return candidate
        return None

    async def _run_authorized_verification(self, prepared: PreparedRequest):
        from sovrano.application.orchestration.verification import VerificationReport

        verification_config = self._config.collaboration.verification
        if not prepared.request.authorize_checks:
            return VerificationReport(
                executed=False,
                reason="execução não autorizada pelo usuário nesta requisição",
            )
        if not verification_config.enabled:
            return VerificationReport(executed=False, reason="verificação desabilitada na configuração")
        if not verification_config.commands:
            return VerificationReport(executed=False, reason="nenhum comando de verificação configurado")
        cwd = await asyncio.to_thread(self._resolve_workspace_cwd)
        if cwd is None:
            return VerificationReport(
                executed=False,
                reason=(
                    "configure resources.allowed_workspace_roots com ao menos uma raiz "
                    "de trabalho existente para executar verificações"
                ),
            )
        return await self._verification().run(
            verification_config.commands,
            cwd=cwd,
            timeout_seconds=verification_config.timeout_seconds,
        )

    async def _complete_collaboration(
        self,
        prepared: PreparedRequest,
        state: CollaborationState,
        token,
    ) -> EngineResult:
        started = time.perf_counter()
        final_options = prepared.request.options.model_copy(
            update={
                "num_ctx": prepared.request.options.num_ctx
                or state.resolved_final.context_window
            }
        )
        final_result = await self._collect_provider(
            state.resolved_final,
            messages=state.final_messages,
            options=final_options,
            tools=None,
            tool_choice=None,
            token=token,
            deadline=prepared.deadline,
        )
        consolidate_ms = (time.perf_counter() - started) * 1000
        total_usage = _add_usage(state.usage, final_result.usage)
        final_result.usage = total_usage
        timings = {
            **state.timings,
            "consolidate_ms": consolidate_ms,
        }
        metadata_extra = {
            **state.metadata_extra,
            "stage_timings_ms": {**state.metadata_extra.get("stage_timings_ms", {}), "consolidate_ms": round(consolidate_ms, 2)},
        }
        final_result.metadata = prepared.base_metadata(
            route="collaboration",
            engines=["SOVRANO Core", "SOVRANO Code"],
            resolved_models=state.resolved_models,
            timings={
                "routing_ms": prepared.routing_ms,
                "memory_ms": prepared.memory_ms,
                **timings,
            },
            extra=metadata_extra,
        )
        return final_result

    # ------------------------------------------------------------------ public operations

    async def complete(self, request: EngineRequest, token=None) -> EngineResult:
        from sovrano.application.orchestration.generation import CancellationToken

        cancellation_token = token or CancellationToken()
        request_id = request.request_id or uuid.uuid4().hex
        if request.request_id is None:
            request = request.model_copy(update={"request_id": request_id})
        started_perf = time.perf_counter()
        started_loop = asyncio.get_running_loop().time()
        self._stats["requests_total"] += 1
        try:
            async with self._semaphore:
                prepared = await self._prepare(request, request_id, started_perf, started_loop)
                availability = await self.get_availability()
                if prepared.decision.route == "collaboration":
                    state = await self._run_collaboration_stages(
                        prepared, availability, cancellation_token
                    )
                    result = await self._complete_collaboration(
                        prepared, state, cancellation_token
                    )
                else:
                    resolved = await self._resolve_slot(prepared.decision.route, availability)
                    self._mark_used(resolved)
                    result = await self._complete_single(prepared, resolved, cancellation_token)
                total_ms = (time.perf_counter() - started_perf) * 1000
                result.metadata["timings_ms"]["total_ms"] = round(total_ms, 2)
                await self._store_conversation(prepared, result)
                self._stats["prompt_tokens"] += result.usage.prompt_tokens
                self._stats["completion_tokens"] += result.usage.completion_tokens
                return result
        except GenerationCancelledError:
            self._stats["requests_cancelled"] += 1
            raise
        except Exception:
            self._stats["requests_failed"] += 1
            raise

    async def open_stream(self, request: EngineRequest, token=None) -> AsyncIterator[StreamEvent]:
        from sovrano.application.orchestration.generation import CancellationToken

        cancellation_token = token or CancellationToken()
        request_id = request.request_id or uuid.uuid4().hex
        if request.request_id is None:
            request = request.model_copy(update={"request_id": request_id})
        started_perf = time.perf_counter()
        started_loop = asyncio.get_running_loop().time()
        self._stats["requests_total"] += 1
        await self._semaphore.acquire()
        released = False

        def release() -> None:
            nonlocal released
            if not released:
                released = True
                self._semaphore.release()

        provider_iterator: AsyncIterator[ProviderChunk] | None = None
        try:
            prepared = await self._prepare(request, request_id, started_perf, started_loop)
            availability = await self.get_availability()
            if prepared.decision.route == "collaboration":
                state = await self._run_collaboration_stages(
                    prepared, availability, cancellation_token
                )
                final_options = prepared.request.options.model_copy(
                    update={
                        "num_ctx": prepared.request.options.num_ctx
                        or state.resolved_final.context_window
                    }
                )
                provider_iterator = self._iter_provider_stream(
                    state.resolved_final.provider,
                    model=state.resolved_final.model,
                    messages=state.final_messages,
                    options=final_options,
                    tools=None,
                    tool_choice=None,
                    token=cancellation_token,
                    deadline=prepared.deadline,
                )
                try:
                    first_chunk = await self._prime(provider_iterator, cancellation_token, prepared.deadline)
                except BaseException:
                    with suppress(Exception):
                        await provider_iterator.aclose()
                    raise
                return self._stream_final_generator(
                    prepared=prepared,
                    resolved_models=state.resolved_models,
                    resolved_final=state.resolved_final,
                    provider_iterator=provider_iterator,
                    first_chunk=first_chunk,
                    token=cancellation_token,
                    started_perf=started_perf,
                    release=release,
                    route="collaboration",
                    engines=["SOVRANO Core", "SOVRANO Code"],
                    prior_usage=state.usage,
                    timings={**state.timings},
                    metadata_extra=state.metadata_extra,
                )
            resolved = await self._resolve_slot(prepared.decision.route, availability)
            self._mark_used(resolved)
            if prepared.tools_for_model:
                result = await self._complete_single(prepared, resolved, cancellation_token)
                total_ms = (time.perf_counter() - started_perf) * 1000
                result.metadata["timings_ms"]["total_ms"] = round(total_ms, 2)
                await self._store_conversation(prepared, result)
                self._stats["prompt_tokens"] += result.usage.prompt_tokens
                self._stats["completion_tokens"] += result.usage.completion_tokens

                async def buffered_generator() -> AsyncIterator[StreamEvent]:
                    try:
                        if result.content:
                            yield StreamEvent(type="delta", content=result.content)
                        yield StreamEvent(
                            type="final",
                            content="",
                            finish_reason=result.finish_reason,
                            usage=result.usage,
                            tool_calls=result.tool_calls,
                            metadata=result.metadata,
                        )
                    finally:
                        release()

                return buffered_generator()
            messages = prepared.build_messages()
            options = prepared.request.options.model_copy(
                update={
                    "num_ctx": prepared.request.options.num_ctx or resolved.context_window
                }
            )
            provider_iterator = self._iter_provider_stream(
                resolved.provider,
                model=resolved.model,
                messages=messages,
                options=options,
                tools=None,
                tool_choice=None,
                token=cancellation_token,
                deadline=prepared.deadline,
            )
            try:
                first_chunk = await self._prime(provider_iterator, cancellation_token, prepared.deadline)
            except BaseException:
                with suppress(Exception):
                    await provider_iterator.aclose()
                raise
            return self._stream_final_generator(
                prepared=prepared,
                resolved_models={resolved.slot: resolved},
                resolved_final=resolved,
                provider_iterator=provider_iterator,
                first_chunk=first_chunk,
                token=cancellation_token,
                started_perf=started_perf,
                release=release,
                route=resolved.slot,
                engines=[resolved.display_name],
                prior_usage=TokenUsage(),
                timings={},
                metadata_extra=None,
            )
        except BaseException:
            release()
            raise

    async def _prime(
        self,
        iterator: AsyncIterator[ProviderChunk],
        token,
        deadline: float,
    ) -> ProviderChunk | None:
        try:
            return await self._next_chunk(iterator, token, deadline)
        except StopAsyncIteration:
            return None

    def _stream_final_generator(
        self,
        *,
        prepared: PreparedRequest,
        resolved_models: dict[str, ResolvedModel],
        resolved_final: ResolvedModel,
        provider_iterator: AsyncIterator[ProviderChunk],
        first_chunk: ProviderChunk | None,
        token,
        started_perf: float,
        release,
        route: str,
        engines: list[str],
        prior_usage: TokenUsage,
        timings: dict[str, float],
        metadata_extra: dict[str, Any] | None,
    ) -> AsyncIterator[StreamEvent]:
        async def generator() -> AsyncIterator[StreamEvent]:
            content_parts: list[str] = []
            tool_calls: list[dict[str, Any]] = []
            finish_reason: str | None = None
            usage = prior_usage
            total_usage_added = False
            first_token_ms: float | None = None

            def handle_chunk(chunk: ProviderChunk) -> StreamEvent | None:
                nonlocal first_token_ms, finish_reason, usage, total_usage_added
                delta = ""
                if chunk.content:
                    delta = chunk.content
                    content_parts.append(delta)
                    if first_token_ms is None:
                        first_token_ms = (time.perf_counter() - started_perf) * 1000
                if chunk.tool_calls:
                    tool_calls.extend(chunk.tool_calls)
                if chunk.finish_reason:
                    finish_reason = chunk.finish_reason
                if chunk.usage is not None:
                    usage = _add_usage(prior_usage, chunk.usage)
                    total_usage_added = True
                if delta:
                    return StreamEvent(type="delta", content=delta)
                return None

            try:
                if first_chunk is not None:
                    event = handle_chunk(first_chunk)
                    if event is not None:
                        yield event
                while True:
                    try:
                        chunk = await self._next_chunk(provider_iterator, token, prepared.deadline)
                    except StopAsyncIteration:
                        break
                    event = handle_chunk(chunk)
                    if event is not None:
                        yield event
                content = "".join(content_parts)
                result = EngineResult(
                    content=content,
                    tool_calls=tool_calls,
                    finish_reason=finish_reason or ("tool_calls" if tool_calls else "stop"),
                    usage=usage if total_usage_added else prior_usage,
                )
                consolidate_ms = None
                combined_timings = dict(timings)
                if route == "collaboration":
                    consolidate_ms = (time.perf_counter() - started_perf) * 1000
                    combined_timings["consolidate_ms"] = consolidate_ms
                total_ms = (time.perf_counter() - started_perf) * 1000
                combined_timings = {
                    "routing_ms": prepared.routing_ms,
                    "memory_ms": prepared.memory_ms,
                    "provider_ms": total_ms - prepared.routing_ms - prepared.memory_ms,
                    **combined_timings,
                    "total_ms": total_ms,
                }
                if first_token_ms is not None:
                    combined_timings["first_token_ms"] = first_token_ms
                extra = dict(metadata_extra or {})
                if route == "collaboration":
                    extra["stage_timings_ms"] = {
                        **extra.get("stage_timings_ms", {}),
                        "consolidate_ms": round(consolidate_ms or 0.0, 2),
                    }
                result.metadata = prepared.base_metadata(
                    route=route,
                    engines=engines,
                    resolved_models=resolved_models,
                    timings=combined_timings,
                    extra=extra or None,
                )
                await self._store_conversation(prepared, result)
                self._stats["prompt_tokens"] += result.usage.prompt_tokens
                self._stats["completion_tokens"] += result.usage.completion_tokens
                yield StreamEvent(
                    type="final",
                    content="",
                    finish_reason=result.finish_reason,
                    usage=result.usage,
                    tool_calls=result.tool_calls,
                    metadata=result.metadata,
                )
            except GenerationCancelledError:
                self._stats["requests_cancelled"] += 1
                raise
            except Exception:
                self._stats["requests_failed"] += 1
                raise
            finally:
                with suppress(Exception):
                    await provider_iterator.aclose()
                release()

        return generator()

    async def _store_conversation(self, prepared: PreparedRequest, result: EngineResult) -> None:
        if not self._config.memory.store_conversations:
            return
        conversation_id = prepared.request.conversation_id or prepared.request.user
        if not conversation_id:
            return
        try:
            user_text = prepared.user_text.strip()
            if user_text:
                await self._memory.add(
                    content=user_text,
                    kind="conversation",
                    source="user",
                    conversation_id=conversation_id,
                    metadata={"role": "user", "request_id": prepared.request_id},
                )
            if result.content.strip():
                await self._memory.add(
                    content=result.content.strip(),
                    kind="conversation",
                    source="assistant",
                    conversation_id=conversation_id,
                    metadata={
                        "role": "assistant",
                        "request_id": prepared.request_id,
                        "route": result.metadata.get("route"),
                    },
                )
        except Exception as exc:
            logger.warning("Falha ao armazenar conversa na memória compartilhada: %s", exc)

    # ------------------------------------------------------------------ admin/status

    async def load_model(self, slot: str, keep_alive_seconds: int | None = None) -> dict[str, Any]:
        normalized = self._normalize_slot(slot)
        availability = await self.get_availability(force=True)
        status = availability[normalized]
        if not status.compatible:
            raise ModelUnavailableError(status.reason or "Modelo incompatível com o hardware.")
        if not status.configured or not status.provider_available:
            raise ModelUnavailableError(status.reason or "Provedor indisponível.")
        if not status.installed:
            raise ModelUnavailableError(status.reason or "Modelo não instalado.")
        slot_config = self._slot_config(normalized)
        provider = self._providers.get(slot_config.provider)
        ttl = keep_alive_seconds if keep_alive_seconds is not None else self._config.resources.idle_unload_seconds
        await provider.load_model(slot_config.provider_model, max(0, ttl))
        self._mark_used(
            ResolvedModel(
                slot=normalized,
                display_name=SLOT_DISPLAY_NAMES[normalized],
                provider_name=slot_config.provider,
                provider=provider,
                model=slot_config.provider_model,
                context_window=slot_config.context_window,
            )
        )
        self.invalidate_availability_cache()
        refreshed = await self.get_availability(force=True)
        return {
            "ok": True,
            "slot": normalized,
            "display_name": SLOT_DISPLAY_NAMES[normalized],
            "status": refreshed[normalized].model_dump(),
        }

    async def unload_model(self, slot: str) -> dict[str, Any]:
        normalized = self._normalize_slot(slot)
        slot_config = self._slot_config(normalized)
        if not self._providers.has(slot_config.provider):
            raise ModelUnavailableError(f"Provedor '{slot_config.provider}' não está habilitado.")
        provider = self._providers.get(slot_config.provider)
        await provider.unload_model(slot_config.provider_model)
        self._last_used.pop(f"{slot_config.provider}:{slot_config.provider_model}", None)
        self.invalidate_availability_cache()
        refreshed = await self.get_availability(force=True)
        return {
            "ok": True,
            "slot": normalized,
            "display_name": SLOT_DISPLAY_NAMES[normalized],
            "status": refreshed[normalized].model_dump(),
        }

    @staticmethod
    def _normalize_slot(value: str) -> str:
        normalized = value.strip().lower()
        mapping = {
            "core": "core",
            "sovrano-core": "core",
            "sovrano_core": "core",
            "code": "code",
            "sovrano-code": "code",
            "sovrano_code": "code",
        }
        if normalized not in mapping:
            raise ValidationError("Slot inválido. Use 'core' (ou 'sovrano-core') ou 'code' (ou 'sovrano-code').")
        return mapping[normalized]

    async def _idle_unload_loop(self) -> None:
        interval = self._config.resources.idle_check_interval_seconds
        idle_seconds = self._config.resources.idle_unload_seconds
        while not self._shutdown_event.is_set():
            try:
                await asyncio.wait_for(self._shutdown_event.wait(), timeout=interval)
                break
            except TimeoutError:
                pass
            await self._unload_idle_models(idle_seconds)

    async def _unload_idle_models(self, idle_seconds: int | None = None) -> int:
        threshold = idle_seconds if idle_seconds is not None else self._config.resources.idle_unload_seconds
        if threshold <= 0:
            return 0
        now = time.monotonic()
        idle_keys = [
            key for key, last_used in list(self._last_used.items()) if now - last_used >= threshold
        ]
        unloaded = 0
        for key in idle_keys:
            provider_name, _, model = key.partition(":")
            if not self._providers.has(provider_name):
                self._last_used.pop(key, None)
                continue
            provider = self._providers.get(provider_name)
            try:
                await provider.unload_model(model)
                unloaded += 1
                self._last_used.pop(key, None)
                logger.info("Modelo ocioso descarregado provider=%s model=%s", provider_name, model)
            except SovranoError as exc:
                logger.warning(
                    "Não foi possível descarregar modelo ocioso provider=%s model=%s: %s",
                    provider_name,
                    model,
                    exc.message,
                )
                self._last_used.pop(key, None)
        if unloaded:
            self.invalidate_availability_cache()
        return unloaded

    def uptime_seconds(self) -> float:
        return max(0.0, time.time() - self._started_at)

    def stats(self) -> dict[str, Any]:
        return dict(self._stats)

    def public_identity(self) -> dict[str, Any]:
        identity = self._config.identity
        prompt = self._prompts.load("system")
        return {
            "name": identity.name,
            "organization": identity.organization,
            "developer": identity.developer,
            "year": identity.year,
            "category": identity.category,
            "slogan": identity.slogan,
            "language": identity.language,
            "public_model_id": identity.public_model_id,
            "copyright": identity.copyright_notice,
            "engine": ENGINE_NAME,
            "version": VERSION,
            "prompt_version": prompt.version,
        }

    async def health_summary(self) -> dict[str, Any]:
        availability = await self.get_availability()
        any_available = any(item.available for item in availability.values())
        return {
            "status": "ok" if any_available else "degraded",
            **self.public_identity(),
            "models_available": any_available,
            "engines": {
                slot: {
                    "display_name": availability[slot].display_name,
                    "available": availability[slot].available,
                }
                for slot in SLOT_NAMES
            },
        }

    async def model_status(self) -> dict[str, Any]:
        availability = await self.get_availability()
        return {
            slot: availability[slot].model_dump() for slot in SLOT_NAMES
        }

    def config_summary(self) -> dict[str, Any]:
        return {
            "routing_strategy": self._config.routing.strategy,
            "collaboration_enabled": self._config.collaboration.enabled,
            "max_concurrent_requests": self._config.resources.max_concurrent_requests,
            "idle_unload_seconds": self._config.resources.idle_unload_seconds,
            "enforce_memory_budget": self._config.resources.enforce_memory_budget,
            "memory_store_conversations": self._config.memory.store_conversations,
            "embedding_provider": self._config.memory.embedding_provider,
            "providers_enabled": self._providers.names(),
            "auth_configured": bool(
                self._config.security.api_key or self._config.security.admin_api_key
            ),
        }

    async def system_status(self) -> dict[str, Any]:
        availability = await self.get_availability()
        return {
            "status": "ok",
            **self.public_identity(),
            "uptime_seconds": round(self.uptime_seconds(), 2),
            "stats": self.stats(),
            "models": {
                slot: {
                    "display_name": availability[slot].display_name,
                    "available": availability[slot].available,
                    "loaded": availability[slot].loaded,
                    "compatible": availability[slot].compatible,
                    "reason": availability[slot].reason,
                    "fallback_configured": availability[slot].fallback_configured,
                }
                for slot in SLOT_NAMES
            },
            "config": self.config_summary(),
        }
