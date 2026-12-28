# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

MAX_OUTPUT_CHARS = 4000


@dataclass
class VerificationCommandResult:
    command: list[str]
    exit_code: int | None
    timed_out: bool
    output: str

    def metadata(self) -> dict[str, object]:
        return {
            "command": self.command,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
        }


@dataclass
class VerificationReport:
    executed: bool
    reason: str | None = None
    results: list[VerificationCommandResult] = field(default_factory=list)

    def metadata(self) -> dict[str, object]:
        return {
            "executed": self.executed,
            "reason": self.reason,
            "commands": [result.metadata() for result in self.results],
        }

    def format_for_prompt(self) -> str:
        if not self.executed:
            return f"Verificações autorizadas não executadas: {self.reason or 'não configuradas'}."
        lines: list[str] = []
        for result in self.results:
            command_text = " ".join(result.command)
            status = "timeout" if result.timed_out else f"exit_code={result.exit_code}"
            lines.append(f"$ {command_text}\n[{status}]\n{result.output}".strip())
        return "\n\n".join(lines)


class VerificationRunner:
    async def run(
        self,
        commands: list[list[str]],
        *,
        cwd: Path,
        timeout_seconds: float,
    ) -> VerificationReport:
        results: list[VerificationCommandResult] = []
        for command in commands:
            if not command:
                continue
            try:
                process = await asyncio.create_subprocess_exec(
                    *command,
                    cwd=str(cwd),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except OSError as exc:
                results.append(
                    VerificationCommandResult(
                        command=command,
                        exit_code=None,
                        timed_out=False,
                        output=f"Falha ao iniciar o comando: {exc}",
                    )
                )
                continue
            timed_out = False
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout_seconds)
                exit_code = process.returncode
            except TimeoutError:
                timed_out = True
                process.kill()
                stdout, _ = await process.communicate()
                exit_code = None
            output = (stdout or b"").decode("utf-8", errors="replace").strip()
            if len(output) > MAX_OUTPUT_CHARS:
                output = output[:MAX_OUTPUT_CHARS] + "\n...[saída truncada]"
            results.append(
                VerificationCommandResult(
                    command=command,
                    exit_code=exit_code,
                    timed_out=timed_out,
                    output=output,
                )
            )
            logger.info(
                "Verificação autorizada executada command=%s exit_code=%s timed_out=%s",
                command[0],
                exit_code,
                timed_out,
            )
        return VerificationReport(executed=True, results=results)
