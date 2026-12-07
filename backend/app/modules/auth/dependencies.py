from __future__ import annotations

from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import forbidden
from app.db.models import Admin, User
from app.db.session import get_db
from app.modules.auth import service


def verify_same_origin(request: Request) -> None:
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        raise forbidden("跨站请求来源校验未通过", code="ORIGIN_FORBIDDEN")

    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    source_url = origin or referer
    if not source_url:
        return
    parsed_source = urlparse(source_url)
    origin_host = parsed_source.netloc.lower()
    req_host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
    ).lower()
    public_host = urlparse(get_settings().public_base_url).netloc.lower()

    allowed = {req_host, public_host}
    for h in list(allowed):
        if h.startswith("localhost"):
            allowed.add(h.replace("localhost", "127.0.0.1", 1))
        elif h.startswith("127.0.0.1"):
            allowed.add(h.replace("127.0.0.1", "localhost", 1))
    if get_settings().app_env != "production":
        allowed.update({"localhost:5173", "127.0.0.1:5173", "localhost:8080", "127.0.0.1:8080"})

    if origin_host not in allowed:
        raise forbidden("跨站请求来源校验未通过", code="ORIGIN_FORBIDDEN")


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    user, _ = service.resolve_user_session(db, request, require_csrf=False)
    return user


def get_current_user_with_csrf(
    request: Request,
    _: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
) -> User:
    is_mutating = request.method in {"POST", "PUT", "PATCH", "DELETE"}
    user, _ = service.resolve_user_session(db, request, require_csrf=is_mutating)
    return user


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    try:
        user, _ = service.resolve_user_session(db, request, require_csrf=False)
        return user
    except Exception:
        return None


def get_current_admin(
    request: Request,
    db: Session = Depends(get_db),
) -> Admin:
    admin, _ = service.resolve_admin_session(db, request, require_csrf=False)
    return admin


def get_current_admin_with_csrf(
    request: Request,
    _: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
) -> Admin:
    is_mutating = request.method in {"POST", "PUT", "PATCH", "DELETE"}
    admin, _ = service.resolve_admin_session(db, request, require_csrf=is_mutating)
    return admin
