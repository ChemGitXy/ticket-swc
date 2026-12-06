from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import request_id_ctx, sanitize_log_text
from app.db.models import AuditLog

_SENSITIVE_META_KEYS = {
    "password",
    "credential",
    "plain_credential",
    "auth_code",
    "smtp_auth_code",
    "token",
    "invite_token",
    "code",
    "email_code",
    "encrypted_payload",
}


def _sanitize_meta(data: dict[str, Any] | None) -> dict[str, Any]:
    if not data:
        return {}
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in _SENSITIVE_META_KEYS:
            continue
        if isinstance(v, str):
            cleaned[k] = sanitize_log_text(v) if len(v) > 120 else v
        elif isinstance(v, dict):
            cleaned[k] = _sanitize_meta(v)
        else:
            cleaned[k] = v
    return cleaned


def record_audit(
    db: Session,
    *,
    actor_type: str,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id else None,
        request_id=request_id_ctx.get("-"),
        metadata_json=_sanitize_meta(metadata),
    )
    db.add(entry)
    return entry
