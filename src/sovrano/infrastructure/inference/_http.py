# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
from typing import Any

import httpx

from sovrano.domain.errors import ProviderError


def extract_error_message(response: httpx.Response, body: bytes | None = None) -> str:
    raw = body if body is not None else response.content
    text = raw.decode("utf-8", errors="replace").strip()
    if text:
        try:
            payload = json.loads(text)
            if isinstance(payload, dict):
                error = payload.get("error")
                if isinstance(error, dict) and error.get("message"):
                    return str(error["message"])[:500]
                if isinstance(error, str):
                    return error[:500]
                if payload.get("detail"):
                    return str(payload["detail"])[:500]
                if payload.get("message"):
                    return str(payload["message"])[:500]
        except json.JSONDecodeError:
            pass
        return " ".join(text.split())[:500]
    return f"HTTP {response.status_code}"


def wrap_transport_error(provider_name: str, exc: Exception) -> ProviderError:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError(
            f"Tempo limite ao comunicar com o provedor {provider_name}.",
            code="provider_timeout",
            status_code=504,
        )
    return ProviderError(
        f"Não foi possível comunicar com o provedor {provider_name}: {exc}",
        code="provider_unreachable",
        status_code=502,
    )


def parse_json_object(text: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None
