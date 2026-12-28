from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from sovrano.application.config import MemoryConfig, RoutingConfig  # noqa: E402
from sovrano.application.memory.service import SharedMemoryService  # noqa: E402
from sovrano.application.routing.router import ModelRouter  # noqa: E402
from sovrano.domain.entities import ChatMessage  # noqa: E402
from sovrano.infrastructure.persistence.sqlite_memory import (  # noqa: E402
    SqliteMemoryRepository,
)
from sovrano.version import VERSION  # noqa: E402

ROUTER_SAMPLES = {
    "core": "Olá, tudo bem? Me ajude a organizar minhas prioridades da semana.",
    "code": "Crie uma consulta SQL que liste os clientes ativos dos últimos 30 dias.",
    "collaboration": (
        "Projete a arquitetura de um sistema de cadastro e implemente o backend em FastAPI "
        "com testes automatizados."
    ),
}

MEMORY_SAMPLES = [
    ("fact", "O usuário prefere respostas curtas em português brasileiro."),
    ("preference", "O projeto principal usa Python, FastAPI e SQLite para memória local."),
    ("project", "A migração do banco de dados está planejada para o próximo trimestre."),
    ("note", "Reunião de acompanhamento toda segunda-feira às nove da manhã."),
    ("document", "Checklist de segurança: autenticação, validação e logs sem dados sensíveis."),
    ("fact", "O usuário utiliza Windows 11 com 8 GB de memória RAM."),
    ("preference", "Evitar dependências pagas e serviços externos desnecessários."),
    ("project", "Integração com a interface WebUI via plugin OpenAI-compatible."),
]


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


def _summary(samples_ms: list[float]) -> dict[str, float]:
    return {
        "count": len(samples_ms),
        "avg_ms": round(statistics.fmean(samples_ms), 3),
        "p50_ms": round(_percentile(samples_ms, 0.50), 3),
        "p95_ms": round(_percentile(samples_ms, 0.95), 3),
        "max_ms": round(max(samples_ms), 3),
    }


def benchmark_router(iterations: int) -> dict[str, object]:
    router = ModelRouter(RoutingConfig())
    per_category: dict[str, list[float]] = {category: [] for category in ROUTER_SAMPLES}
    routes: dict[str, str] = {}
    for category, text in ROUTER_SAMPLES.items():
        decision = router.decide([ChatMessage(role="user", content=text)])
        routes[category] = decision.route
    all_samples: list[float] = []
    categories = list(ROUTER_SAMPLES)
    for index in range(iterations):
        category = categories[index % len(categories)]
        text = ROUTER_SAMPLES[category]
        started = time.perf_counter()
        router.decide([ChatMessage(role="user", content=text)])
        elapsed = (time.perf_counter() - started) * 1000
        per_category[category].append(elapsed)
        all_samples.append(elapsed)
    return {
        "iterations": iterations,
        "overall": _summary(all_samples),
        "per_category": {
            category: _summary(samples) for category, samples in per_category.items()
        },
        "sample_routes": routes,
    }


async def _benchmark_memory_async(iterations: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="sovrano-bench-") as directory:
        config = MemoryConfig(
            database_path=str(Path(directory) / "memory.sqlite3"),
            embedding_provider="none",
            store_conversations=False,
        )
        service = SharedMemoryService(SqliteMemoryRepository(config.database_path), config)
        try:
            add_samples: list[float] = []
            record_ids: list[str] = []
            started = time.perf_counter()
            for index in range(iterations):
                for kind, content in MEMORY_SAMPLES:
                    item_started = time.perf_counter()
                    record = await service.add(
                        content=f"{content} Registro {index}.",
                        kind=kind,
                        tags=["benchmark"],
                        source="benchmark",
                    )
                    add_samples.append((time.perf_counter() - item_started) * 1000)
                    record_ids.append(record.id)
            bulk_add_ms = (time.perf_counter() - started) * 1000

            search_samples: list[float] = []
            hit_counts: list[int] = []
            queries = [
                "respostas curtas em português",
                "Python FastAPI SQLite memória local",
                "segurança autenticação validação logs",
                "reunião segunda-feira nove horas",
            ]
            for index in range(iterations):
                query = queries[index % len(queries)]
                query_started = time.perf_counter()
                hits, mode = await service.search(query, top_k=5)
                search_samples.append((time.perf_counter() - query_started) * 1000)
                hit_counts.append(len(hits))
                if mode != "lexical":
                    raise RuntimeError(f"Modo de busca inesperado no benchmark: {mode}")

            get_samples: list[float] = []
            for index in range(iterations):
                record_id = record_ids[(index * 7) % len(record_ids)]
                get_started = time.perf_counter()
                await service.get(record_id)
                get_samples.append((time.perf_counter() - get_started) * 1000)

            total_records = await service.count()
        finally:
            service.close()
    return {
        "records_indexed": total_records,
        "bulk_add_total_ms": round(bulk_add_ms, 3),
        "add": _summary(add_samples),
        "search": _summary(search_samples),
        "get": _summary(get_samples),
        "search_top_k": 5,
        "average_hits": round(statistics.fmean(hit_counts), 2) if hit_counts else 0.0,
        "search_mode": "lexical",
    }


def benchmark_memory(iterations: int) -> dict[str, object]:
    return asyncio.run(_benchmark_memory_async(iterations))


def _request_samples(
    client,
    method: str,
    path: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, object] | None,
    iterations: int,
) -> tuple[list[float], int]:
    samples: list[float] = []
    status_code = 0
    for _ in range(iterations):
        started = time.perf_counter()
        response = client.request(method, path, headers=headers, json=json_body)
        samples.append((time.perf_counter() - started) * 1000)
        status_code = response.status_code
    return samples, status_code


def benchmark_http(base_url: str, iterations: int, inference_prompt: str | None) -> dict[str, object]:
    import httpx

    api_key = os.environ.get("SOVRANO_API_KEY", "")
    admin_key = os.environ.get("SOVRANO_ADMIN_API_KEY", "") or api_key
    api_headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    admin_headers = {"Authorization": f"Bearer {admin_key}"} if admin_key else {}
    base = base_url.rstrip("/")
    result: dict[str, object] = {"base_url": base}
    with httpx.Client(base_url=base, timeout=30.0) as client:
        for name, method, path, headers, body in [
            ("health", "GET", "/health", {}, None),
            ("models", "GET", "/v1/models", api_headers, None),
            (
                "resources",
                "GET",
                "/api/system/resources",
                admin_headers,
                None,
            ),
            (
                "memory_search",
                "POST",
                "/api/memory/search",
                api_headers,
                {"query": "benchmark", "top_k": 5},
            ),
        ]:
            samples, status_code = _request_samples(
                client, method, path, headers=headers, json_body=body, iterations=iterations
            )
            result[name] = {
                "status_code": status_code,
                "latency": _summary(samples),
            }
        if inference_prompt:
            payload = {
                "model": "sovrano-claud",
                "messages": [{"role": "user", "content": inference_prompt}],
                "max_tokens": 128,
            }
            started = time.perf_counter()
            response = client.post(
                "/v1/chat/completions", headers=api_headers, json=payload, timeout=600.0
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            entry: dict[str, object] = {
                "status_code": response.status_code,
                "latency_ms": round(elapsed_ms, 2),
            }
            if response.status_code == 200:
                data = response.json()
                usage = data.get("usage", {})
                completion_tokens = usage.get("completion_tokens") or 0
                entry["completion_tokens"] = completion_tokens
                entry["tokens_per_second"] = (
                    round(completion_tokens / (elapsed_ms / 1000), 2)
                    if elapsed_ms > 0
                    else None
                )
                entry["sovrano"] = {
                    "route": data.get("sovrano", {}).get("route"),
                    "internal_models": data.get("sovrano", {}).get("internal_models"),
                }
            else:
                entry["error"] = response.text[:500]
            result["inference"] = entry
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark real de overhead do SOVRANO Claud.")
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--router-iterations", type=int, default=300)
    parser.add_argument("--base-url", default="")
    parser.add_argument("--inference-prompt", default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    report: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "sovrano_version": VERSION,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "router": benchmark_router(args.router_iterations),
        "memory": benchmark_memory(args.iterations),
        "notes": [
            "Latências medidas em processo, sem simular respostas de modelo.",
            "O benchmark de inferência só é incluído com --inference-prompt contra um servidor real.",
        ],
    }
    if args.base_url:
        report["http"] = benchmark_http(args.base_url, args.iterations, args.inference_prompt)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
