from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from fastapi import Request, Response
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.exceptions import (
    bad_input,
    forbidden,
    service_unavailable,
    unauthorized,
)
from app.core.redis_client import enforce_rate_limit, get_redis
from app.core.security import (
    constant_time_equals,
    generate_csrf_token,
    generate_session_id,
    sanitize_invisible_text,
    validate_safe_person_field,
    validate_student_id,
    verify_secret,
)
from app.db.base import utcnow
from app.db.models import EventConfig, Ticket, Transfer, User
from app.modules.auth.dependencies import verify_same_origin
from app.modules.auth.service import resolve_admin_session
from app.modules.events.service import ensure_event_config, format_iso_shanghai

CHECKIN_SESSION_COOKIE = "checkin_session_id"
CHECKIN_CSRF_COOKIE = "checkin_csrf_token"
CHECKIN_SESSION_TTL = 12 * 3600

_REQUEST_ID_RE = re.compile(r"^[0-9A-Za-z_-]{8,64}$")
_TICKET_PREFIX_RE = re.compile(r"^(?:no\.?|#)\s*", re.IGNORECASE)
_DIGITS_ONLY_RE = re.compile(r"^[0-9]{1,12}$")

RESULT_SUCCESS = "success"
RESULT_NOT_FOUND = "not_found"
RESULT_INVALID_PAYLOAD = "invalid_payload"
RESULT_REVOKED = "revoked"
RESULT_PENDING_TRANSFER = "pending_transfer"
RESULT_ALREADY_CHECKED_IN = "already_checked_in"
RESULT_ALREADY_PROCESSED = "already_processed"
RESULT_REQUEST_MISMATCH = "request_mismatch"
RESULT_CHECKIN_DISABLED = "checkin_disabled"


def _passcode_fingerprint(passcode_hash: str | None) -> str:
    return (passcode_hash or "")[:32]


def _set_checkin_cookies(response: Response, sid: str, csrf: str) -> None:
    settings = get_settings()
    secure = settings.cookie_secure
    response.set_cookie(
        key=CHECKIN_SESSION_COOKIE,
        value=sid,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=CHECKIN_SESSION_TTL,
    )
    response.set_cookie(
        key=CHECKIN_CSRF_COOKIE,
        value=csrf,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=CHECKIN_SESSION_TTL,
    )


def _clear_checkin_cookies(response: Response) -> None:
    response.delete_cookie(key=CHECKIN_SESSION_COOKIE, path="/")
    response.delete_cookie(key=CHECKIN_CSRF_COOKIE, path="/")


def login_checkin_staff(
    db: Session,
    *,
    passcode: str,
    operator_name: str,
    client_ip: str,
    response: Response,
) -> dict[str, Any]:
    enforce_rate_limit(
        "checkin_login",
        client_ip,
        limit=20,
        window_seconds=300,
        message="检票口令尝试次数过多，请 5 分钟后再试",
    )
    try:
        clean_operator = validate_safe_person_field(operator_name, "检票员/入口名称", max_len=32)
    except ValueError as exc:
        raise bad_input(str(exc)) from exc

    event = ensure_event_config(db)
    if not event.checkin_enabled:
        raise forbidden("管理员尚未开启现场在线检票，请先在后台开启后再登录", code="CHECKIN_DISABLED")
    if not event.checkin_passcode_hash:
        raise forbidden("管理员尚未设置现场检票口令，请先在后台配置", code="CHECKIN_PASSCODE_NOT_SET")

    if not verify_secret(passcode.strip(), event.checkin_passcode_hash):
        raise unauthorized("检票口令不正确，请核对后重试", code="INVALID_CHECKIN_PASSCODE")

    sid = generate_session_id()
    csrf = generate_csrf_token()
    payload = {
        "operator_name": clean_operator,
        "csrf_token": csrf,
        "passcode_fp": _passcode_fingerprint(event.checkin_passcode_hash),
        "created_at": int(utcnow().timestamp()),
    }
    try:
        get_redis().setex(f"session:checkin:{sid}", CHECKIN_SESSION_TTL, json.dumps(payload))
    except RedisError as exc:
        raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc

    _set_checkin_cookies(response, sid, csrf)
    record_audit(
        db,
        actor_type="STAFF",
        actor_id=clean_operator,
        action="CHECKIN_STAFF_LOGIN",
        entity_type="event_config",
        entity_id=str(event.id),
        metadata={"operator_name": clean_operator},
    )
    db.commit()

    return {
        "authenticated": True,
        "role": "STAFF",
        "operator_name": clean_operator,
        "csrf_token": csrf,
        "event_title": event.title,
        "checkin_enabled": event.checkin_enabled,
        "stats": get_checkin_stats(db, event),
        "recent_logs": get_recent_checkin_logs(db, event),
    }


def logout_checkin_staff(request: Request, response: Response) -> None:
    sid = request.cookies.get(CHECKIN_SESSION_COOKIE)
    if sid:
        try:
            get_redis().delete(f"session:checkin:{sid}")
        except RedisError:
            pass
    _clear_checkin_cookies(response)


def resolve_checkin_actor(request: Request, db: Session) -> dict[str, Any] | None:
    event = ensure_event_config(db)
    sid = request.cookies.get(CHECKIN_SESSION_COOKIE)
    if sid:
        try:
            raw = get_redis().get(f"session:checkin:{sid}")
        except RedisError as exc:
            raise service_unavailable("会话服务暂时不可用，请稍后重试") from exc
        if raw:
            data = json.loads(raw)
            expected_fp = _passcode_fingerprint(event.checkin_passcode_hash)
            if expected_fp and constant_time_equals(str(data.get("passcode_fp", "")), expected_fp):
                return {
                    "role": "STAFF",
                    "actor_type": "STAFF",
                    "actor_id": str(data["operator_name"]),
                    "operator_name": str(data["operator_name"]),
                    "csrf_token": str(data.get("csrf_token", "")),
                    "csrf_cookie_name": CHECKIN_CSRF_COOKIE,
                }
            # 管理员已重置口令，旧检票会话自动失效
            try:
                get_redis().delete(f"session:checkin:{sid}")
            except RedisError:
                pass

    # 若当前浏览器已登录管理员后台，也允许直接进入检票台
    try:
        admin, session_data = resolve_admin_session(db, request, require_csrf=False)
        return {
            "role": "ADMIN",
            "actor_type": "ADMIN",
            "actor_id": str(admin.id),
            "operator_name": f"管理员({admin.username})",
            "csrf_token": str(session_data.get("csrf_token", "")),
        }
    except Exception:
        return None


def require_checkin_actor_with_csrf(request: Request, db: Session) -> dict[str, Any]:
    verify_same_origin(request)
    actor = resolve_checkin_actor(request, db)
    if actor is None:
        raise unauthorized("请先输入现场检票口令登录检票台", code="CHECKIN_NOT_LOGGED_IN")

    header_csrf = request.headers.get("x-csrf-token", "").strip()
    session_csrf = actor["csrf_token"]
    if not header_csrf or not constant_time_equals(header_csrf, session_csrf):
        raise forbidden("CSRF 校验失败，请刷新页面后重试", code="CSRF_INVALID")
    return actor


def get_checkin_stats(db: Session, event: EventConfig) -> dict[str, Any]:
    valid_count = int(
        db.execute(
            select(func.count())
            .select_from(Ticket)
            .where(
                Ticket.event_id == event.id,
                Ticket.status.in_(["ACTIVE", "PENDING_TRANSFER"]),
            )
        ).scalar_one()
        or 0
    )
    checked_in_count = int(
        db.execute(
            select(func.count())
            .select_from(Ticket)
            .where(
                Ticket.event_id == event.id,
                Ticket.status.in_(["ACTIVE", "PENDING_TRANSFER"]),
                Ticket.checked_in.is_(True),
            )
        ).scalar_one()
        or 0
    )
    return {
        "valid_tickets_count": valid_count,
        "checked_in_count": checked_in_count,
        "unchecked_count": max(0, valid_count - checked_in_count),
    }


def get_recent_checkin_logs(
    db: Session, event: EventConfig, *, limit: int = 15
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Ticket, User)
        .join(User, Ticket.owner_id == User.id)
        .where(Ticket.event_id == event.id, Ticket.checked_in.is_(True))
        .order_by(Ticket.checked_in_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "ticket_no": t.ticket_no,
            "name": u.name,
            "student_id": u.student_id,
            "checked_in_at": format_iso_shanghai(t.checked_in_at),
            "checked_in_by": t.checked_in_by or "",
        }
        for t, u in rows
    ]


def parse_checkin_input(
    *,
    payload: str | None,
    student_id: str | None,
    ticket_no: str | None,
    ticket_width: int = 4,
) -> tuple[tuple[str, str] | None, str | None]:
    """解析扫码二维码原文（学号,票号）或手动输入的学号与票号（手动输入支持自动补前导零）。"""
    qr_err = "无该学生信息（二维码格式不正确或受中文输入法干扰）"
    if payload is not None and payload.strip():
        if "\n" in payload or "\r" in payload:
            return None, qr_err
        raw = sanitize_invisible_text(payload)
        # 兼容中文输入法下扫码枪误输出的全角逗号
        normalized = raw.replace("，", ",")
        try:
            rows = list(csv.reader(io.StringIO(normalized)))
        except csv.Error:
            return None, qr_err
        if len(rows) != 1 or len(rows[0]) != 2:
            return None, qr_err
        raw_sid, raw_tno = rows[0]
        try:
            sid = validate_student_id(raw_sid, "学号")
        except ValueError:
            return None, qr_err
        tno = sanitize_invisible_text(raw_tno)
        if not _DIGITS_ONLY_RE.fullmatch(tno) or int(tno) <= 0:
            return None, qr_err
        if len(tno) < ticket_width:
            tno = tno.zfill(ticket_width)
        return (sid, tno), None

    try:
        sid = validate_student_id(student_id or "", "学号")
    except ValueError as exc:
        return None, str(exc)

    raw_tno = sanitize_invisible_text(ticket_no or "")
    clean_tno = _TICKET_PREFIX_RE.sub("", raw_tno).strip()
    if not clean_tno or not _DIGITS_ONLY_RE.fullmatch(clean_tno) or int(clean_tno) <= 0:
        return None, "票号必须为纯数字（如 86 或 0086）"
    if len(clean_tno) < ticket_width:
        clean_tno = clean_tno.zfill(ticket_width)
    return (sid, clean_tno), None


def _ticket_info(ticket: Ticket, owner: User | None) -> dict[str, Any]:
    return {
        "ticket_id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "name": owner.name if owner else "",
        "student_id": owner.student_id if owner else "",
        "checked_in_at": format_iso_shanghai(ticket.checked_in_at),
        "checked_in_by": ticket.checked_in_by or "",
    }


def _verify_once(
    db: Session,
    *,
    event: EventConfig,
    operator_name: str,
    actor_type: str,
    actor_id: str,
    student_id: str,
    ticket_no: str,
    request_id: str,
) -> tuple[str, str, dict[str, Any]]:
    # 1) 幂等检查：该 request_id 是否已成功核验过
    prev = db.execute(
        select(Ticket).where(Ticket.checkin_request_id == request_id)
    ).scalar_one_or_none()
    if prev is not None:
        prev_owner = db.get(User, prev.owner_id)
        info = _ticket_info(prev, prev_owner)
        if (
            prev.ticket_no == ticket_no
            and prev_owner is not None
            and prev_owner.student_id == student_id
            and prev.checked_in_by == operator_name
        ):
            return RESULT_ALREADY_PROCESSED, "该请求已处理，请勿重复提交", info
        return RESULT_REQUEST_MISMATCH, "核验请求编号与已处理记录不一致，请核对后放行", info

    # 2) 行级锁锁定目标票据，保证多入口并发同时扫同一张票只有一个成功
    ticket = db.execute(
        select(Ticket)
        .where(Ticket.event_id == event.id, Ticket.ticket_no == ticket_no)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if ticket is None:
        return RESULT_NOT_FOUND, "无该学生信息或票号不存在", {}

    owner = db.get(User, ticket.owner_id)
    if owner is None or owner.student_id != student_id:
        return RESULT_NOT_FOUND, "无该学生信息（或为转票前的失效旧截图）", {}

    if ticket.status == "REVOKED":
        return RESULT_REVOKED, "该电子票已被管理员撤销作废，禁止入场", _ticket_info(ticket, owner)

    if ticket.status == "PENDING_TRANSFER":
        now = utcnow()
        pending_tr = db.execute(
            select(Transfer)
            .where(Transfer.ticket_id == ticket.id, Transfer.state == "PENDING")
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if pending_tr is not None and (
            now >= event.transfer_deadline or pending_tr.expires_at <= now
        ):
            pending_tr.state = "EXPIRED"
            pending_tr.finished_at = now
            pending_tr.reason = "现场检票时自动结清已超时转票请求"
            ticket.status = "ACTIVE"
        elif pending_tr is not None:
            return (
                RESULT_PENDING_TRANSFER,
                "该票存在未完成的转票邀请，请持票人先撤回或确认后再入场",
                _ticket_info(ticket, owner),
            )

    if ticket.checked_in:
        info = _ticket_info(ticket, owner)
        if ticket.checkin_request_id == request_id and ticket.checked_in_by == operator_name:
            return RESULT_ALREADY_PROCESSED, "该请求已处理，请勿重复提交", info
        return RESULT_ALREADY_CHECKED_IN, "已签到，请勿重复入场", info

    # 3) 首次有效核验：落库检票状态、时间、检票员、来源和请求号
    now = utcnow()
    ticket.checked_in = True
    ticket.checked_in_at = now
    ticket.checked_in_by = operator_name
    ticket.checkin_source = "STATION"
    ticket.checkin_request_id = request_id
    db.flush()

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="TICKET_CHECKED_IN",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={
            "ticket_no": ticket.ticket_no,
            "student_id": owner.student_id,
            "name": owner.name,
            "checked_in_by": operator_name,
            "request_id": request_id,
        },
    )
    db.commit()
    return RESULT_SUCCESS, "核验成功，准予入场", _ticket_info(ticket, owner)


def verify_ticket_checkin(
    db: Session,
    *,
    operator_name: str,
    actor_type: str,
    actor_id: str,
    payload: str | None,
    student_id: str | None,
    ticket_no: str | None,
    request_id: str,
) -> dict[str, Any]:
    clean_req_id = request_id.strip()
    if not _REQUEST_ID_RE.fullmatch(clean_req_id):
        raise bad_input("核验请求编号格式无效")

    event = ensure_event_config(db)
    if not event.checkin_enabled:
        return {
            "result": RESULT_CHECKIN_DISABLED,
            "message": "现场在线检票当前已关闭，请联系管理员在后台开启",
            "ticket": None,
            "stats": get_checkin_stats(db, event),
        }

    parsed, parse_err = parse_checkin_input(
        payload=payload,
        student_id=student_id,
        ticket_no=ticket_no,
        ticket_width=event.ticket_width,
    )
    if parsed is None:
        return {
            "result": RESULT_INVALID_PAYLOAD,
            "message": parse_err or "无该学生信息（二维码格式不正确或受中文输入法干扰）",
            "ticket": None,
            "stats": get_checkin_stats(db, event),
        }

    clean_sid, clean_tno = parsed
    try:
        result, message, info = _verify_once(
            db,
            event=event,
            operator_name=operator_name,
            actor_type=actor_type,
            actor_id=actor_id,
            student_id=clean_sid,
            ticket_no=clean_tno,
            request_id=clean_req_id,
        )
    except IntegrityError:
        db.rollback()
        prev = db.execute(
            select(Ticket).where(Ticket.checkin_request_id == clean_req_id)
        ).scalar_one_or_none()
        if prev is not None:
            prev_owner = db.get(User, prev.owner_id)
            info = _ticket_info(prev, prev_owner)
            if (
                prev.ticket_no == clean_tno
                and prev_owner is not None
                and prev_owner.student_id == clean_sid
                and prev.checked_in_by == operator_name
            ):
                result, message = RESULT_ALREADY_PROCESSED, "该请求已处理，请勿重复提交"
            else:
                result, message = RESULT_REQUEST_MISMATCH, "核验请求编号与已处理记录不一致，请核对后放行"
        else:
            raise

    return {
        "result": result,
        "message": message,
        "ticket": info or None,
        "stats": get_checkin_stats(db, event),
    }
