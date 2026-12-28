# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import hmac
import ipaddress
import logging
from collections.abc import Awaitable, Callable

from starlette.requests import Request

from sovrano.application.config import SecurityConfig
from sovrano.domain.errors import AuthenticationError, AuthorizationError

logger = logging.getLogger(__name__)


def _extract_token(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if header:
        scheme, _, credentials = header.partition(" ")
        if scheme.lower() == "bearer" and credentials.strip():
            return credentials.strip()
    api_key_header = request.headers.get("x-api-key")
    if api_key_header and api_key_header.strip():
        return api_key_header.strip()
    return None


def _token_matches(expected: str, provided: str | None) -> bool:
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def _is_loopback_request(request: Request) -> bool:
    client = request.client
    if client is None or not client.host:
        return False
    host = client.host.strip().lower()
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped.is_loopback
    return False


class AuthGuard:
    def __init__(self, security: SecurityConfig) -> None:
        self._security = security

    def _allow_local_without_keys(self, request: Request) -> bool:
        return self._security.allow_loopback_without_auth and _is_loopback_request(request)

    async def require_api(self, request: Request) -> None:
        token = _extract_token(request)
        configured_api = self._security.api_key
        configured_admin = self._security.admin_api_key
        if configured_api or configured_admin:
            if _token_matches(configured_api, token) or _token_matches(configured_admin, token):
                return
            if token:
                raise AuthenticationError("Chave de API inválida.")
            raise AuthenticationError("Chave de API ausente. Envie Authorization: Bearer <chave>.")
        if self._allow_local_without_keys(request):
            return
        if self._security.allow_loopback_without_auth:
            raise AuthorizationError(
                "Acesso remoto sem autenticação bloqueado. Configure SOVRANO_API_KEY no servidor "
                "e envie a chave nas requisições."
            )
        raise AuthorizationError(
            "Autenticação obrigatória, mas nenhuma chave foi configurada no servidor. "
            "Configure SOVRANO_API_KEY."
        )

    async def require_admin(self, request: Request) -> None:
        token = _extract_token(request)
        configured_admin = self._security.admin_api_key
        configured_api = self._security.api_key
        if configured_admin:
            if _token_matches(configured_admin, token):
                return
            if token:
                raise AuthorizationError("A chave administrativa é obrigatória para esta operação.")
            raise AuthenticationError(
                "Chave administrativa ausente. Envie Authorization: Bearer <chave administrativa>."
            )
        if configured_api:
            if _token_matches(configured_api, token):
                return
            if token:
                raise AuthenticationError("Chave de API inválida.")
            raise AuthenticationError("Chave de API ausente. Envie Authorization: Bearer <chave>.")
        if self._allow_local_without_keys(request):
            return
        if self._security.allow_loopback_without_auth:
            raise AuthorizationError(
                "Operação administrativa remota bloqueada sem autenticação. Configure "
                "SOVRANO_ADMIN_API_KEY no servidor."
            )
        raise AuthorizationError(
            "Operação administrativa exige autenticação, mas nenhuma chave foi configurada."
        )

    def public_api_dependency(self) -> Callable[[Request], Awaitable[None]]:
        return self.require_api

    def admin_dependency(self) -> Callable[[Request], Awaitable[None]]:
        return self.require_admin
