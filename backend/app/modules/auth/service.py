from __future__ import annotations

import json
import time
from typing import Any

from fastapi import Request, Response
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.exceptions import bad_input, forbidden, service_unavailable, unauthorized
from app.core.redis_client import enforce_rate_limit, get_redis
from app.core.security import (
    constant_time_equals,
    generate_csrf_token,
    generate_session_id,
    hash_secret,
    mask_email,
    sanitize_invisible_text,
    validate_person_name,
    validate_student_id,
    verify_secret,
)
from app.db.models import Admin, User
from app.modules.auth import repository

USER_COOKIE_NAME = "ticket_user_sid"
ADMIN_COOKIE_NAME = "ticket_admin_sid"
INVITE_VERIFY_COOKIE_NAME = "ticket_invite_vid"

# 固定预哈希常量，用于在用户不存在时平衡 Argon2 校验耗时，防止计时枚举学号
_DUMMY_HASH = hash_secret("dummy_constant_credential_for_timing_balance_2027")


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return request.client.host if request.client else "unknown"


def create_user_session(user: User, response: Response) -> dict[str, Any]:
    settings = get_settings()
    redis = get_redis()
    sid = generate_session_id()
    csrf_token = generate_csrf_token()
    now_ts = int(time.time())
    session_data = {
        "user_id": str(user.id),
        "role": "USER",
        "credential_version": user.credential_version,
        "csrf_token": csrf_token,
        "created_at": now_ts,
        "last_seen_at": now_ts,
    }
    active_key = f"user:active_sid:{user.id}"
    session_key = f"session:user:{sid}"
    try:
        old_sid = redis.get(active_key)
        pipe = redis.pipeline()
        if old_sid:
            pipe.delete(f"session:user:{old_sid}")
        pipe.setex(
            session_key,
            settings.user_session_abs_seconds,
            json.dumps(session_data),
        )
        pipe.setex(active_key, settings.user_session_abs_seconds, sid)
        pipe.execute()
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=sid,
        max_age=settings.user_session_abs_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {
        "id": str(user.id),
        "name": user.name,
        "student_id": user.student_id,
        "email_masked": mask_email(user.email),
        "role": "USER",
        "csrf_token": csrf_token,
    }


def revoke_user_sessions(user_id: str) -> None:
    redis = get_redis()
    active_key = f"user:active_sid:{user_id}"
    try:
        old_sid = redis.get(active_key)
        pipe = redis.pipeline()
        if old_sid:
            pipe.delete(f"session:user:{old_sid}")
        pipe.delete(active_key)
        pipe.execute()
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc


def login_student(
    db: Session,
    *,
    name: str,
    student_id: str,
    credential: str,
    client_ip: str,
    response: Response,
) -> dict[str, Any]:
    raw_sid = sanitize_invisible_text(student_id)
    clean_cred = sanitize_invisible_text(credential)

    # 按来源与学号组合限流，同时对单 IP 设宽松总阈值，避免校园共享出口被单人误伤
    enforce_rate_limit(
        "user_login_acct",
        f"{client_ip}:{raw_sid[:32]}",
        limit=8,
        window_seconds=300,
        message="登录尝试次数过多，请 5 分钟后再试",
    )
    enforce_rate_limit(
        "user_login_ip",
        client_ip,
        limit=120,
        window_seconds=60,
        message="当前网络登录请求过于密集，请稍后再试",
    )

    try:
        clean_name = validate_person_name(name, "学生姓名")
        clean_sid = validate_student_id(raw_sid, "学号")
    except ValueError as exc:
        raise bad_input(str(exc)) from exc

    user = repository.get_user_by_student_id(db, clean_sid)
    if user is None:
        verify_secret(clean_cred, _DUMMY_HASH)
        raise unauthorized("姓名、学号或登录凭证有误，请核对后重试", code="INVALID_CREDENTIALS")

    valid_cred = verify_secret(clean_cred, user.credential_hash)
    if not valid_cred or user.name != clean_name or user.status != "ACTIVE":
        raise unauthorized("姓名、学号或登录凭证有误，请核对后重试", code="INVALID_CREDENTIALS")

    result = create_user_session(user, response)
    record_audit(
        db,
        actor_type="USER",
        actor_id=str(user.id),
        action="USER_LOGIN",
        entity_type="user",
        entity_id=str(user.id),
        metadata={"client_ip": client_ip},
    )
    db.commit()
    return result


def logout_student(request: Request, response: Response) -> None:
    sid = request.cookies.get(USER_COOKIE_NAME)
    if sid:
        redis = get_redis()
        try:
            raw = redis.get(f"session:user:{sid}")
            if raw:
                data = json.loads(raw)
                uid = data.get("user_id")
                active_sid = redis.get(f"user:active_sid:{uid}") if uid else None
                pipe = redis.pipeline()
                pipe.delete(f"session:user:{sid}")
                if uid and active_sid == sid:
                    pipe.delete(f"user:active_sid:{uid}")
                pipe.execute()
        except RedisError:
            pass
    response.delete_cookie(key=USER_COOKIE_NAME, path="/")


def login_admin(
    db: Session,
    *,
    username: str,
    password: str,
    client_ip: str,
    response: Response,
) -> dict[str, Any]:
    settings = get_settings()
    clean_user = username.strip()

    enforce_rate_limit(
        "admin_login",
        f"{client_ip}:{clean_user}",
        limit=8,
        window_seconds=300,
        message="管理员登录尝试次数过多，请 5 分钟后再试",
    )

    admin = repository.get_admin_by_username(db, clean_user)
    if admin is None:
        verify_secret(password, _DUMMY_HASH)
        raise unauthorized("管理员账号或密码错误", code="INVALID_CREDENTIALS")

    if not verify_secret(password, admin.password_hash) or admin.status != "ACTIVE":
        raise unauthorized("管理员账号或密码错误", code="INVALID_CREDENTIALS")

    redis = get_redis()
    sid = generate_session_id()
    csrf_token = generate_csrf_token()
    now_ts = int(time.time())
    session_data = {
        "admin_id": str(admin.id),
        "username": admin.username,
        "role": "ADMIN",
        "csrf_token": csrf_token,
        "created_at": now_ts,
        "last_seen_at": now_ts,
    }
    try:
        redis.setex(
            f"session:admin:{sid}",
            settings.admin_session_abs_seconds,
            json.dumps(session_data),
        )
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=sid,
        max_age=settings.admin_session_abs_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="ADMIN_LOGIN",
        entity_type="admin",
        entity_id=str(admin.id),
        metadata={"client_ip": client_ip},
    )
    db.commit()
    return {
        "id": str(admin.id),
        "username": admin.username,
        "role": "ADMIN",
        "csrf_token": csrf_token,
    }


def logout_admin(request: Request, response: Response) -> None:
    sid = request.cookies.get(ADMIN_COOKIE_NAME)
    if sid:
        redis = get_redis()
        try:
            redis.delete(f"session:admin:{sid}")
        except RedisError:
            pass
    response.delete_cookie(key=ADMIN_COOKIE_NAME, path="/")


def resolve_user_session(
    db: Session,
    request: Request,
    *,
    require_csrf: bool = False,
) -> tuple[User, dict[str, Any]]:
    settings = get_settings()
    sid = request.cookies.get(USER_COOKIE_NAME)
    if not sid:
        raise unauthorized("请先登录学生账号", code="UNAUTHORIZED")

    redis = get_redis()
    session_key = f"session:user:{sid}"
    try:
        raw = redis.get(session_key)
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    if not raw:
        raise unauthorized("登录状态已过期或已在其他设备重新登录，请重新登录", code="SESSION_EXPIRED")

    data = json.loads(raw)
    now_ts = int(time.time())
    created_at = int(data.get("created_at", 0))
    last_seen_at = int(data.get("last_seen_at", 0))
    if (
        now_ts - last_seen_at > settings.user_session_idle_seconds
        or now_ts - created_at > settings.user_session_abs_seconds
    ):
        try:
            redis.delete(session_key)
        except RedisError:
            pass
        raise unauthorized("登录已超时，请重新登录", code="SESSION_EXPIRED")

    user_id = data.get("user_id")
    try:
        active_sid = redis.get(f"user:active_sid:{user_id}")
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    if active_sid != sid:
        try:
            redis.delete(session_key)
        except RedisError:
            pass
        raise unauthorized("账号已在其他窗口登录，当前会话已失效", code="SESSION_REPLACED")

    user = repository.get_user_by_id(db, user_id)
    if user is None or user.status != "ACTIVE":
        raise unauthorized("当前账号不可用，请联系管理员", code="UNAUTHORIZED")

    if int(data.get("credential_version", -1)) != user.credential_version:
        try:
            redis.delete(session_key)
        except RedisError:
            pass
        raise unauthorized("登录凭证已更新，请使用新凭证重新登录", code="CREDENTIAL_RESET")

    if require_csrf:
        header_csrf = request.headers.get("x-csrf-token", "")
        expected_csrf = data.get("csrf_token", "")
        if not header_csrf or not expected_csrf or not constant_time_equals(header_csrf, expected_csrf):
            raise forbidden("安全令牌校验失败，请刷新页面后重试", code="CSRF_INVALID")

    # 刷新最近活跃时间（不超过绝对剩余寿命）
    remaining_abs = max(1, settings.user_session_abs_seconds - (now_ts - created_at))
    if now_ts - last_seen_at >= 30:
        data["last_seen_at"] = now_ts
        try:
            redis.setex(session_key, remaining_abs, json.dumps(data))
        except RedisError:
            pass

    return user, data


def resolve_admin_session(
    db: Session,
    request: Request,
    *,
    require_csrf: bool = False,
) -> tuple[Admin, dict[str, Any]]:
    settings = get_settings()
    sid = request.cookies.get(ADMIN_COOKIE_NAME)
    if not sid:
        # 如果普通学生尝试访问管理员接口，明确返回 403 权限不足
        if request.cookies.get(USER_COOKIE_NAME):
            raise forbidden("普通用户无后台访问权限", code="FORBIDDEN")
        raise unauthorized("请先登录管理员后台", code="ADMIN_UNAUTHORIZED")

    redis = get_redis()
    session_key = f"session:admin:{sid}"
    try:
        raw = redis.get(session_key)
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    if not raw:
        raise unauthorized("管理员会话已过期，请重新登录", code="ADMIN_SESSION_EXPIRED")

    data = json.loads(raw)
    now_ts = int(time.time())
    created_at = int(data.get("created_at", 0))
    last_seen_at = int(data.get("last_seen_at", 0))
    if (
        now_ts - last_seen_at > settings.admin_session_idle_seconds
        or now_ts - created_at > settings.admin_session_abs_seconds
    ):
        try:
            redis.delete(session_key)
        except RedisError:
            pass
        raise unauthorized("管理员闲置超时，请重新登录", code="ADMIN_SESSION_EXPIRED")

    admin = repository.get_admin_by_id(db, data.get("admin_id"))
    if admin is None or admin.status != "ACTIVE":
        raise unauthorized("管理员账号不可用", code="ADMIN_UNAUTHORIZED")

    if require_csrf:
        header_csrf = request.headers.get("x-csrf-token", "")
        expected_csrf = data.get("csrf_token", "")
        if not header_csrf or not expected_csrf or not constant_time_equals(header_csrf, expected_csrf):
            raise forbidden("安全令牌校验失败，请刷新页面后重试", code="CSRF_INVALID")

    remaining_abs = max(1, settings.admin_session_abs_seconds - (now_ts - created_at))
    if now_ts - last_seen_at >= 15:
        data["last_seen_at"] = now_ts
        try:
            redis.setex(session_key, remaining_abs, json.dumps(data))
        except RedisError:
            pass

    return admin, data
