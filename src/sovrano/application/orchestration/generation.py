# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field


@dataclass
class CancellationToken:
    _event: asyncio.Event = field(default_factory=asyncio.Event)

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    async def wait(self) -> None:
        await self._event.wait()


@dataclass
class GenerationRecord:
    request_id: str
    token: CancellationToken
    created_at: float
    cancelled: bool = False


class GenerationManager:
    def __init__(self) -> None:
        self._records: dict[str, GenerationRecord] = {}

    def register(self, request_id: str | None = None) -> tuple[str, CancellationToken]:
        identifier = request_id or uuid.uuid4().hex
        token = CancellationToken()
        self._records[identifier] = GenerationRecord(
            request_id=identifier,
            token=token,
            created_at=time.time(),
        )
        return identifier, token

    def unregister(self, request_id: str) -> None:
        self._records.pop(request_id, None)

    def cancel(self, request_id: str) -> bool:
        record = self._records.get(request_id)
        if record is None or record.cancelled:
            return False
        record.cancelled = True
        record.token.cancel()
        return True

    def active_count(self) -> int:
        return len(self._records)

    def active_ids(self) -> list[str]:
        return sorted(self._records)
