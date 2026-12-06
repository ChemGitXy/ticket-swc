from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        field_errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.field_errors = field_errors or []


def unauthorized(message: str = "请先登录后再继续操作", code: str = "UNAUTHORIZED") -> AppError:
    return AppError(401, code, message)


def forbidden(message: str = "当前账号无权执行该操作", code: str = "FORBIDDEN") -> AppError:
    return AppError(403, code, message)


def not_found(message: str = "请求的资源不存在或无权访问", code: str = "NOT_FOUND") -> AppError:
    return AppError(404, code, message)


def conflict(message: str, code: str = "CONFLICT") -> AppError:
    return AppError(409, code, message)


def bad_input(
    message: str,
    code: str = "VALIDATION_ERROR",
    field_errors: list[dict[str, Any]] | None = None,
) -> AppError:
    return AppError(422, code, message, field_errors=field_errors)


def rate_limited(
    message: str = "操作过于频繁，请稍后再试", code: str = "RATE_LIMITED"
) -> AppError:
    return AppError(429, code, message)


def service_unavailable(
    message: str = "系统服务暂时不可用，请稍后重试", code: str = "SERVICE_UNAVAILABLE"
) -> AppError:
    return AppError(503, code, message)
