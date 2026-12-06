from __future__ import annotations

from typing import Any

from app.core.logging import request_id_ctx


def ok(data: Any = None) -> dict[str, Any]:
    return {
        "data": data,
        "request_id": request_id_ctx.get("-"),
    }


def error_payload(
    code: str,
    message: str,
    field_errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id_ctx.get("-"),
    }
    if field_errors:
        payload["field_errors"] = field_errors
    return payload
