from __future__ import annotations

import logging
import re
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import request_id_ctx, sanitize_log_text, setup_logging
from app.core.redis_client import get_redis
from app.core.response import error_payload, ok
from app.db.session import get_session_factory
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import admin_auth_router, router as auth_router
from app.modules.checkin.router import router as checkin_router
from app.modules.events.router import admin_event_router, public_router as event_public_router
from app.modules.events.service import ensure_event_config
from app.modules.imports.router import admin_imports_router
from app.modules.mail.router import admin_mail_router
from app.modules.tickets.router import admin_template_preview_router, router as tickets_router
from app.modules.transfers.router import (
    invites_router,
    ticket_transfer_router,
    transfers_router,
)
from app.worker import HEARTBEAT_KEY

logger = logging.getLogger("app.main")
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    setup_logging(settings.log_level)
    try:
        with get_session_factory()() as db:
            ensure_event_config(db)
    except Exception as exc:
        logger.warning("启动阶段检查默认活动配置跳过: %s", type(exc).__name__)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env == "production"

    app = FastAPI(
        title="校园晚会电子票务管理系统 API",
        version="1.0.0",
        docs_url=None if is_prod else "/api/docs",
        redoc_url=None if is_prod else "/api/redoc",
        openapi_url=None if is_prod else "/api/openapi.json",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        incoming_id = request.headers.get("x-request-id", "").strip()
        req_id = incoming_id if _SAFE_REQ_ID_RE.match(incoming_id) else uuid.uuid4().hex
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            return response
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, field_errors=exc.field_errors),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            fields.append({"field": loc or "body", "message": err.get("msg", "参数不合法")})
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "VALIDATION_ERROR",
                "提交的参数格式不正确，请检查输入项后重试",
                field_errors=fields,
            ),
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_db_error(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("数据库访问异常: %s", sanitize_log_text(type(exc).__name__))
        return JSONResponse(
            status_code=503,
            content=error_payload("DATABASE_UNAVAILABLE", "数据服务暂时不可用，请稍后重试"),
        )

    @app.exception_handler(RedisError)
    async def handle_redis_error(_request: Request, exc: RedisError) -> JSONResponse:
        logger.error("Redis 访问异常: %s", sanitize_log_text(type(exc).__name__))
        return JSONResponse(
            status_code=503,
            content=error_payload("REDIS_UNAVAILABLE", "会话与安全服务暂时不可用，请稍后重试"),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未预期服务端异常: %s", sanitize_log_text(type(exc).__name__))
        return JSONResponse(
            status_code=500,
            content=error_payload("INTERNAL_ERROR", "服务器繁忙，请稍后重试"),
        )

    @app.get("/api/v1/health")
    def health_check() -> JSONResponse:
        db_ok = False
        redis_ok = False
        worker_heartbeat = None
        try:
            with get_session_factory()() as db:
                db.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False

        try:
            redis = get_redis()
            redis_ok = bool(redis.ping())
            worker_heartbeat = redis.get(HEARTBEAT_KEY)
        except Exception:
            redis_ok = False

        healthy = db_ok and redis_ok
        status_code = 200 if healthy else 503
        return JSONResponse(
            status_code=status_code,
            content=ok(
                {
                    "status": "ok" if healthy else "degraded",
                    "database": "up" if db_ok else "down",
                    "redis": "up" if redis_ok else "down",
                    "worker_heartbeat": worker_heartbeat,
                }
            ),
        )

    prefix = "/api/v1"
    app.include_router(event_public_router, prefix=prefix, tags=["public"])
    app.include_router(auth_router, prefix=f"{prefix}/auth", tags=["auth"])
    app.include_router(tickets_router, prefix=f"{prefix}/tickets", tags=["tickets"])
    app.include_router(ticket_transfer_router, prefix=f"{prefix}/tickets", tags=["transfers"])
    app.include_router(transfers_router, prefix=f"{prefix}/transfers", tags=["transfers"])
    app.include_router(invites_router, prefix=f"{prefix}/invites", tags=["invites"])
    app.include_router(checkin_router, prefix=f"{prefix}/checkin", tags=["checkin"])

    app.include_router(admin_auth_router, prefix=f"{prefix}/admin/auth", tags=["admin-auth"])
    app.include_router(admin_event_router, prefix=f"{prefix}/admin", tags=["admin-event"])
    app.include_router(admin_template_preview_router, prefix=f"{prefix}/admin", tags=["admin-event"])
    app.include_router(admin_imports_router, prefix=f"{prefix}/admin/imports", tags=["admin-imports"])
    app.include_router(admin_mail_router, prefix=f"{prefix}/admin/mail", tags=["admin-mail"])
    app.include_router(admin_router, prefix=f"{prefix}/admin", tags=["admin"])

    return app


app = create_app()
