# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sovrano.application.config import project_root
from sovrano.domain.errors import ConfigurationError

PROMPT_VERSION_PATTERN = re.compile(r"v(\d+\.\d+\.\d+)")


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    content: str
    sha256: str


class SystemPromptLoader:
    def __init__(self, prompts_dir: Path | None = None) -> None:
        self._prompts_dir = prompts_dir or (project_root() / "prompts")
        self._cache: dict[str, PromptTemplate] = {}

    def load(self, name: str = "system") -> PromptTemplate:
        if name in self._cache:
            return self._cache[name]
        path = self._prompts_dir / f"{name}.md"
        if not path.exists():
            raise ConfigurationError(f"Prompt não encontrado: {path}")
        content = path.read_text(encoding="utf-8").strip()
        match = PROMPT_VERSION_PATTERN.search(content)
        version = match.group(1) if match else "unversioned"
        template = PromptTemplate(
            name=name,
            version=version,
            content=content,
            sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        self._cache[name] = template
        return template

    def role_prompt(self, name: str) -> str:
        return self.load(name).content
