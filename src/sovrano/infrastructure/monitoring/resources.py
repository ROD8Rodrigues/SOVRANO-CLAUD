# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import logging
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

from sovrano.application.config import ModelSlotConfig
from sovrano.domain.entities import ResourceSnapshot
from sovrano.domain.interfaces import ResourceMonitor

logger = logging.getLogger(__name__)

GPU_CACHE_TTL_SECONDS = 60.0


class SystemResourceMonitor(ResourceMonitor):
    def __init__(self) -> None:
        self._gpu_cache: list[dict[str, object]] = []
        self._gpu_cache_time = 0.0
        self._cpu_model = self._detect_cpu_model()

    @staticmethod
    def _detect_cpu_model() -> str:
        processor = platform.processor().strip()
        if processor:
            return processor
        return platform.machine() or "CPU desconhecida"

    def _detect_gpus(self) -> list[dict[str, object]]:
        now = time.monotonic()
        if self._gpu_cache and now - self._gpu_cache_time < GPU_CACHE_TTL_SECONDS:
            return list(self._gpu_cache)
        gpus: list[dict[str, object]] = []
        nvidia_smi = shutil.which("nvidia-smi")
        if nvidia_smi:
            try:
                completed = subprocess.run(
                    [
                        nvidia_smi,
                        "--query-gpu=name,memory.total,memory.used,memory.free",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                for line in completed.stdout.splitlines():
                    parts = [part.strip() for part in line.split(",")]
                    if len(parts) >= 4:
                        gpus.append(
                            {
                                "name": parts[0],
                                "backend": "cuda",
                                "memory_total_mb": int(float(parts[1])),
                                "memory_used_mb": int(float(parts[2])),
                                "memory_free_mb": int(float(parts[3])),
                            }
                        )
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                logger.debug("Falha ao consultar nvidia-smi: %s", exc)
        if not gpus and sys.platform.startswith("win"):
            try:
                completed = subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    check=False,
                )
                for line in completed.stdout.splitlines():
                    name = line.strip()
                    if name:
                        gpus.append({"name": name, "backend": "detected"})
            except (OSError, subprocess.SubprocessError) as exc:
                logger.debug("Falha ao detectar GPU no Windows: %s", exc)
        self._gpu_cache = gpus
        self._gpu_cache_time = now
        return list(gpus)

    def snapshot(self) -> ResourceSnapshot:
        memory = psutil.virtual_memory()
        disk_path = Path.cwd().anchor or "/"
        disk = shutil.disk_usage(disk_path)
        gb = 1024**3
        uname = platform.uname()
        return ResourceSnapshot(
            os=uname.system,
            os_version=uname.version,
            architecture=uname.machine,
            cpu_model=self._cpu_model,
            cpu_cores=psutil.cpu_count(logical=False) or 0,
            cpu_threads=psutil.cpu_count(logical=True) or 0,
            cpu_percent=float(psutil.cpu_percent(interval=None)),
            memory_total_gb=round(memory.total / gb, 2),
            memory_available_gb=round(memory.available / gb, 2),
            memory_used_gb=round(memory.used / gb, 2),
            disk_path=str(disk_path),
            disk_free_gb=round(disk.free / gb, 2),
            disk_total_gb=round(disk.total / gb, 2),
            gpus=self._detect_gpus(),
            python_version=platform.python_version(),
        )


def check_model_compatibility(
    slot: ModelSlotConfig,
    snapshot: ResourceSnapshot,
    *,
    enforce_memory_budget: bool,
    memory_budget_fraction: float,
) -> tuple[bool, str | None]:
    if not enforce_memory_budget or slot.estimated_memory_gb <= 0:
        return True, None
    budget_gb = snapshot.memory_total_gb * memory_budget_fraction
    if slot.estimated_memory_gb <= budget_gb:
        return True, None
    reason = (
        f"O modelo '{slot.provider_model}' requer aproximadamente {slot.estimated_memory_gb:.1f} GB "
        f"de memória, acima do orçamento de {budget_gb:.1f} GB deste computador "
        f"(RAM total {snapshot.memory_total_gb:.1f} GB × {memory_budget_fraction:.0%}). "
        "Nenhum modelo alternativo será substituído silenciosamente; configure explicitamente "
        "um modelo menor aprovado no slot correspondente."
    )
    return False, reason
