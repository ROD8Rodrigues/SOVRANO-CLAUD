# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations


class SovranoError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "sovrano_error",
        error_type: str = "server_error",
        status_code: int = 500,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.error_type = error_type
        self.status_code = status_code

    def to_payload(self) -> dict[str, object]:
        return {
            "error": {
                "message": self.message,
                "type": self.error_type,
                "code": self.code,
                "param": None,
            }
        }


class ConfigurationError(SovranoError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message, code="configuration_error", error_type="server_error", status_code=500
        )


class ValidationError(SovranoError):
    def __init__(self, message: str, *, code: str = "invalid_request_error") -> None:
        super().__init__(message, code=code, error_type="invalid_request_error", status_code=400)


class AuthenticationError(SovranoError):
    def __init__(self, message: str = "Chave de API ausente ou inválida.") -> None:
        super().__init__(
            message, code="invalid_api_key", error_type="authentication_error", status_code=401
        )


class AuthorizationError(SovranoError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message, code="permission_denied", error_type="authorization_error", status_code=403
        )


class ModelUnavailableError(SovranoError):
    def __init__(self, message: str, *, code: str = "model_unavailable") -> None:
        super().__init__(message, code=code, error_type="model_error", status_code=503)


class ProviderError(SovranoError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_error",
        status_code: int = 502,
    ) -> None:
        super().__init__(message, code=code, error_type="provider_error", status_code=status_code)


class UnsupportedOperationError(SovranoError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="unsupported_operation",
            error_type="invalid_request_error",
            status_code=501,
        )


class ToolError(SovranoError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(
            message, code="tool_error", error_type="tool_error", status_code=status_code
        )


class GenerationCancelledError(SovranoError):
    def __init__(self, message: str = "Geração cancelada.") -> None:
        super().__init__(
            message, code="generation_cancelled", error_type="cancelled", status_code=499
        )


class RequestTimeoutError(SovranoError):
    def __init__(self, message: str = "Tempo limite da requisição excedido.") -> None:
        super().__init__(message, code="request_timeout", error_type="timeout", status_code=504)
