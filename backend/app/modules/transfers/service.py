from __future__ import annotations

import json
import secrets
import uuid
from datetime import timedelta
from typing import Any

from fastapi import Request, Response
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.exceptions import (
    bad_input,
    conflict,
    forbidden,
    not_found,
    rate_limited,
    service_unavailable,
    unauthorized,
)
from app.core.redis_client import enforce_rate_limit, get_redis
from app.core.security import (
    constant_time_equals,
    generate_email_code,
    generate_invite_token,
    generate_session_id,
    generate_student_credential,
    hash_secret,
    hash_token,
    mask_email,
    mask_name,
    mask_student_id,
    validate_safe_person_field,
)
from app.db.base import utcnow
from app.db.models import Ticket, Transfer, User
from app.modules.auth.service import (
    INVITE_VERIFY_COOKIE_NAME,
    create_user_session,
    resolve_user_session,
)
from app.modules.events.service import (
    ensure_event_config,
    format_iso_shanghai,
    serialize_public_event,
)
from app.modules.mail.service import create_credential_mail_job, create_invite_code_mail_job
from app.modules.tickets.service import settle_expired_transfers_for_event


def _read_invite_verification(request: Request, expected_token_hash: str) -> dict[str, Any] | None:
    vid = request.cookies.get(INVITE_VERIFY_COOKIE_NAME)
    if not vid:
        return None
    try:
        raw = get_redis().get(f"invite:verified:{vid}")
    except RedisError as exc:
        raise service_unavailable("验证会话服务暂时不可用，请稍后重试") from exc
    if not raw:
        return None
    data = json.loads(raw)
    if data.get("token_hash") != expected_token_hash:
        return None
    return data


def _clear_invite_verification(request: Request, response: Response) -> None:
    vid = request.cookies.get(INVITE_VERIFY_COOKIE_NAME)
    if vid:
        try:
            get_redis().delete(f"invite:verified:{vid}")
        except RedisError:
            pass
    response.delete_cookie(key=INVITE_VERIFY_COOKIE_NAME, path="/")


def create_transfer(
    db: Session,
    *,
    sender: User,
    ticket_id: uuid.UUID,
    target_name: str,
    target_student_id: str,
) -> dict[str, Any]:
    try:
        clean_name = validate_safe_person_field(target_name, "接收方姓名", max_len=64)
        clean_sid = validate_safe_person_field(target_student_id, "接收方学号", max_len=32)
    except ValueError as exc:
        raise bad_input(str(exc)) from exc

    if clean_sid == sender.student_id:
        raise bad_input("不能将电子票转让给自己", code="CANNOT_TRANSFER_TO_SELF")

    enforce_rate_limit(
        "transfer_create_user",
        str(sender.id),
        limit=20,
        window_seconds=600,
        message="发起转票操作过于频繁，请稍后再试",
    )

    # 若接收学号在系统中已存在账号，前置校验姓名是否一致（不回显库内真实姓名，防止生成无效死链接与信息泄露）
    existing_target = db.execute(
        select(User).where(User.student_id == clean_sid)
    ).scalar_one_or_none()
    if existing_target is not None and existing_target.name != clean_name:
        raise conflict(
            "接收方姓名与该学号在系统中的登记信息不符，请与对方核实后重新填写",
            code="TARGET_NAME_MISMATCH",
        )

    # 严格锁定顺序：event_config -> ticket
    event = ensure_event_config(db, for_update=True)
    now = utcnow()
    if now >= event.transfer_deadline:
        raise conflict("已超过晚会全局转票截止时间，无法发起新的转票", code="TRANSFER_DEADLINE_PASSED")

    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if ticket is None or ticket.owner_id != sender.id:
        raise not_found("未找到该电子票或该票不在您的名下")

    if ticket.status == "REVOKED":
        raise conflict("该电子票已被管理员撤销，禁止转让", code="TICKET_REVOKED")
    if ticket.checked_in:
        raise conflict("该电子票已完成检票入场，禁止再发起转票", code="TICKET_ALREADY_CHECKED_IN")

    # 检查是否存在已超时但尚未结清的旧请求，若有则当场结清
    if ticket.status == "PENDING_TRANSFER":
        existing_pending = db.execute(
            select(Transfer)
            .where(Transfer.ticket_id == ticket.id, Transfer.state == "PENDING")
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if existing_pending is not None:
            if existing_pending.expires_at <= now:
                existing_pending.state = "EXPIRED"
                existing_pending.finished_at = now
                existing_pending.reason = "转票邀请超时未确认，已自动过期"
                ticket.status = "ACTIVE"
                db.flush()
            else:
                raise conflict(
                    "该电子票当前已有待处理的转让请求，请等待对方处理或先取消后再重新发起",
                    code="TICKET_ALREADY_PENDING",
                )
        else:
            ticket.status = "ACTIVE"

    raw_token = generate_invite_token()
    token_hash = hash_token(raw_token)
    expires_at = min(now + timedelta(hours=24), event.transfer_deadline)

    transfer = Transfer(
        ticket_id=ticket.id,
        sender_id=sender.id,
        target_name=clean_name,
        target_student_id=clean_sid,
        invite_token_hash=token_hash,
        state="PENDING",
        expires_at=expires_at,
        ticket_no_snapshot=ticket.ticket_no,
    )
    ticket.status = "PENDING_TRANSFER"
    db.add(transfer)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("该电子票已存在待处理的转让请求，请勿重复提交", code="TICKET_ALREADY_PENDING") from exc

    record_audit(
        db,
        actor_type="USER",
        actor_id=str(sender.id),
        action="TRANSFER_CREATED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        metadata={
            "ticket_id": str(ticket.id),
            "ticket_no": ticket.ticket_no,
            "target_student_id": clean_sid,
            "expires_at": format_iso_shanghai(expires_at),
        },
    )
    db.commit()

    base_url = get_settings().public_base_url.rstrip("/")
    invite_url = f"{base_url}/invite#{raw_token}"
    return {
        "transfer": {
            "id": str(transfer.id),
            "ticket_id": str(ticket.id),
            "ticket_no": ticket.ticket_no,
            "state": transfer.state,
            "target_name": transfer.target_name,
            "target_student_id": transfer.target_student_id,
            "expires_at": format_iso_shanghai(transfer.expires_at),
            "created_at": format_iso_shanghai(transfer.created_at),
        },
        "invite_url": invite_url,
    }


def list_user_transfers(db: Session, *, user: User) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    outgoing_rows = list(
        db.execute(
            select(Transfer)
            .where(Transfer.sender_id == user.id)
            .order_by(Transfer.created_at.desc())
        )
        .scalars()
        .all()
    )
    incoming_rows = list(
        db.execute(
            select(Transfer, User)
            .join(User, Transfer.sender_id == User.id)
            .where(
                (Transfer.receiver_id == user.id)
                | (
                    (Transfer.target_student_id == user.student_id)
                    & (Transfer.target_name == user.name)
                    & (Transfer.state.in_(["ACCEPTED", "REJECTED"]))
                )
            )
            .order_by(Transfer.created_at.desc())
        ).all()
    )

    outgoing = [
        {
            "id": str(tr.id),
            "direction": "OUTGOING",
            "ticket_id": str(tr.ticket_id) if tr.state != "ACCEPTED" else None,
            "ticket_no": tr.ticket_no_snapshot,
            "target_name": tr.target_name,
            "target_student_id": tr.target_student_id,
            "state": tr.state,
            "reason": tr.reason,
            "can_cancel": tr.state == "PENDING",
            "expires_at": format_iso_shanghai(tr.expires_at),
            "finished_at": format_iso_shanghai(tr.finished_at),
            "created_at": format_iso_shanghai(tr.created_at),
        }
        for tr in outgoing_rows
    ]

    incoming = [
        {
            "id": str(tr.id),
            "direction": "INCOMING",
            "ticket_id": str(tr.ticket_id) if tr.state == "ACCEPTED" else None,
            "ticket_no": tr.ticket_no_snapshot,
            "sender_name_masked": mask_name(sender_user.name),
            "sender_student_id_masked": mask_student_id(sender_user.student_id),
            "state": tr.state,
            "reason": tr.reason,
            "expires_at": format_iso_shanghai(tr.expires_at),
            "finished_at": format_iso_shanghai(tr.finished_at),
            "created_at": format_iso_shanghai(tr.created_at),
        }
        for tr, sender_user in incoming_rows
    ]

    return {
        "outgoing": outgoing,
        "incoming": incoming,
    }


def cancel_transfer(
    db: Session,
    *,
    sender: User,
    transfer_id: uuid.UUID,
) -> dict[str, Any]:
    # 先查标量主键关联以遵循固定加锁顺序：event_config -> ticket -> transfer
    tr_row = db.execute(
        select(Transfer.ticket_id, Transfer.sender_id).where(Transfer.id == transfer_id)
    ).one_or_none()
    if tr_row is None or tr_row[1] != sender.id:
        raise not_found("未找到该转让记录或无权操作")

    event = ensure_event_config(db, for_update=True)
    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == tr_row[0])
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    transfer = db.execute(
        select(Transfer)
        .where(Transfer.id == transfer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()

    now = utcnow()
    if transfer.state != "PENDING":
        raise conflict(
            f"当前转让请求已结束（状态：{transfer.state}），无法再次取消",
            code="TRANSFER_NOT_PENDING",
        )

    if now >= transfer.expires_at or now >= event.transfer_deadline:
        transfer.state = "EXPIRED"
        transfer.finished_at = now
        transfer.reason = "转票邀请已超过有效期或截止时间"
        if ticket.status == "PENDING_TRANSFER":
            ticket.status = "ACTIVE"
        db.commit()
        raise conflict("该转票请求已超时失效，票据已自动恢复为您本人持有", code="TRANSFER_ALREADY_EXPIRED")

    transfer.state = "CANCELLED"
    transfer.finished_at = now
    transfer.reason = "原持票人主动取消转让"
    if ticket.status == "PENDING_TRANSFER":
        ticket.status = "ACTIVE"

    record_audit(
        db,
        actor_type="USER",
        actor_id=str(sender.id),
        action="TRANSFER_CANCELLED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        metadata={"ticket_id": str(ticket.id), "ticket_no": ticket.ticket_no},
    )
    db.commit()
    return {
        "transfer_id": str(transfer.id),
        "state": transfer.state,
        "ticket_id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "ticket_status": ticket.status,
    }


def resolve_invite(
    db: Session,
    *,
    raw_token: str,
    request: Request,
    current_user: User | None,
    client_ip: str,
) -> dict[str, Any]:
    enforce_rate_limit(
        "invite_resolve",
        client_ip,
        limit=45,
        window_seconds=60,
        message="邀请查询过于频繁，请稍后再试",
    )
    token_hash = hash_token(raw_token.strip())
    event = ensure_event_config(db)

    transfer = db.execute(
        select(Transfer).where(Transfer.invite_token_hash == token_hash)
    ).scalar_one_or_none()
    if transfer is None:
        raise not_found("该转票链接无效或不存在，请向转出方核对链接是否完整", code="INVITE_NOT_FOUND")

    now = utcnow()
    if transfer.state == "PENDING" and (now >= transfer.expires_at or now >= event.transfer_deadline):
        settle_expired_transfers_for_event(db, event)
        db.refresh(transfer)

    sender_user = db.get(User, transfer.sender_id)
    target_user = db.execute(
        select(User).where(User.student_id == transfer.target_student_id)
    ).scalar_one_or_none()

    recipient_has_account = target_user is not None
    name_conflict = target_user is not None and target_user.name != transfer.target_name

    verified_session = _read_invite_verification(request, token_hash)
    viewer_match_state = "UNAUTHENTICATED"
    if not recipient_has_account and verified_session is not None:
        viewer_match_state = "VERIFIED_NEW_EMAIL"
    elif current_user is not None:
        if (
            current_user.student_id == transfer.target_student_id
            and current_user.name == transfer.target_name
        ):
            viewer_match_state = "MATCHED_USER"
        else:
            viewer_match_state = "MISMATCHED_USER"

    return {
        "transfer_id": str(transfer.id),
        "state": transfer.state,
        "reason": transfer.reason,
        "ticket_no": transfer.ticket_no_snapshot,
        "sender_name_masked": mask_name(sender_user.name) if sender_user else "*",
        "target_name_masked": mask_name(transfer.target_name),
        "target_student_id_masked": mask_student_id(transfer.target_student_id),
        "recipient_has_account": recipient_has_account,
        "target_account_name_conflict": name_conflict,
        "viewer_match_state": viewer_match_state,
        "verified_email_masked": (
            mask_email(verified_session["email"]) if verified_session else None
        ),
        "current_user": (
            {
                "name": current_user.name,
                "student_id": current_user.student_id,
            }
            if current_user
            else None
        ),
        "expires_at": format_iso_shanghai(transfer.expires_at),
        "finished_at": format_iso_shanghai(transfer.finished_at),
        "event": serialize_public_event(event),
    }


def send_invite_email_code(
    db: Session,
    *,
    raw_token: str,
    email: str,
    client_ip: str,
) -> dict[str, Any]:
    token_hash = hash_token(raw_token.strip())
    clean_email = email.strip().lower()

    enforce_rate_limit(
        "invite_code_token",
        token_hash,
        limit=5,
        window_seconds=600,
        message="该转票链接发送验证码次数已达上限，请 10 分钟后再试",
    )
    enforce_rate_limit(
        "invite_code_ip",
        client_ip,
        limit=15,
        window_seconds=600,
        message="当前网络请求验证码过于频繁，请稍后再试",
    )

    event = ensure_event_config(db)
    now = utcnow()
    if now >= event.transfer_deadline:
        raise conflict("晚会转票已截止，无法继续验证接收", code="TRANSFER_DEADLINE_PASSED")

    transfer = db.execute(
        select(Transfer).where(Transfer.invite_token_hash == token_hash)
    ).scalar_one_or_none()
    if transfer is None:
        raise not_found("转票链接无效或不存在", code="INVITE_NOT_FOUND")
    if transfer.state != "PENDING" or now >= transfer.expires_at:
        raise conflict("该转票链接已失效、已取消或已被使用", code="INVITE_NOT_PENDING")

    existing_user = db.execute(
        select(User).where(User.student_id == transfer.target_student_id)
    ).scalar_one_or_none()
    if existing_user is not None:
        raise conflict("目标接收学号已拥有系统账号，请直接使用已有账号登录接收", code="ACCOUNT_ALREADY_EXISTS")

    code = generate_email_code()
    settings = get_settings()
    redis = get_redis()
    code_record = {
        "email": clean_email,
        "code_hash": hash_token(f"{token_hash}:{clean_email}:{code}"),
        "attempts": 0,
    }
    try:
        redis.setex(
            f"invite:code:{token_hash}",
            settings.email_code_ttl_seconds,
            json.dumps(code_record),
        )
    except RedisError as exc:
        raise service_unavailable("验证码服务暂时不可用，请稍后重试") from exc

    create_invite_code_mail_job(
        db,
        recipient=clean_email,
        code=code,
        ticket_no=transfer.ticket_no_snapshot,
        event=event,
        nonce=secrets.token_hex(16),
    )
    db.commit()
    return {
        "sent": True,
        "email_masked": mask_email(clean_email),
        "expires_in_seconds": settings.email_code_ttl_seconds,
    }


def verify_invite_email_code(
    db: Session,
    *,
    raw_token: str,
    email: str,
    code: str,
    client_ip: str,
    response: Response,
) -> dict[str, Any]:
    token_hash = hash_token(raw_token.strip())
    clean_email = email.strip().lower()
    clean_code = code.strip()

    enforce_rate_limit(
        "invite_verify_ip",
        f"{client_ip}:{token_hash[:16]}",
        limit=12,
        window_seconds=600,
        message="验证码校验次数过多，请稍后再试",
    )

    event = ensure_event_config(db)
    now = utcnow()
    transfer = db.execute(
        select(Transfer).where(Transfer.invite_token_hash == token_hash)
    ).scalar_one_or_none()
    if transfer is None:
        raise not_found("转票链接无效或不存在", code="INVITE_NOT_FOUND")
    if transfer.state != "PENDING" or now >= transfer.expires_at or now >= event.transfer_deadline:
        raise conflict("该转票链接已失效或已超过转票截止时间", code="INVITE_NOT_PENDING")

    redis = get_redis()
    code_key = f"invite:code:{token_hash}"
    try:
        raw_rec = redis.get(code_key)
        ttl_left = redis.ttl(code_key)
    except RedisError as exc:
        raise service_unavailable("验证码服务暂时不可用，请稍后重试") from exc

    if not raw_rec:
        raise conflict("邮箱验证码已过期或尚未获取，请重新发送验证码", code="CODE_EXPIRED")

    rec = json.loads(raw_rec)
    if rec.get("email") != clean_email:
        raise bad_input("当前提交的邮箱与获取验证码时填写的邮箱不一致", code="EMAIL_MISMATCH")

    attempts = int(rec.get("attempts", 0)) + 1
    expected_hash = rec.get("code_hash", "")
    candidate_hash = hash_token(f"{token_hash}:{clean_email}:{clean_code}")

    if not constant_time_equals(candidate_hash, expected_hash):
        if attempts >= 5:
            try:
                redis.delete(code_key)
            except RedisError:
                pass
            raise rate_limited("验证码连续输入错误已达 5 次，请重新获取验证码", code="CODE_MAX_ATTEMPTS")
        rec["attempts"] = attempts
        try:
            redis.setex(code_key, max(30, int(ttl_left)), json.dumps(rec))
        except RedisError:
            pass
        raise bad_input("邮箱验证码不正确，请核对后重试", code="INVALID_EMAIL_CODE")

    # 校验成功：删除一次性验证码，签发与邀请哈希及邮箱强绑定的短期验证会话 Cookie
    settings = get_settings()
    vid = generate_session_id()
    verified_payload = {
        "token_hash": token_hash,
        "email": clean_email,
        "verified_at": now.isoformat(),
    }
    try:
        pipe = redis.pipeline()
        pipe.delete(code_key)
        pipe.setex(
            f"invite:verified:{vid}",
            settings.invite_verify_ttl_seconds,
            json.dumps(verified_payload),
        )
        pipe.execute()
    except RedisError as exc:
        raise service_unavailable("验证会话服务暂时不可用，请稍后重试") from exc

    response.set_cookie(
        key=INVITE_VERIFY_COOKIE_NAME,
        value=vid,
        max_age=settings.invite_verify_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {
        "verified": True,
        "email_masked": mask_email(clean_email),
    }


def accept_invite(
    db: Session,
    *,
    raw_token: str,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    token_hash = hash_token(raw_token.strip())

    # 预先定位记录主键以便按固定顺序加行锁：event_config -> ticket -> transfer -> user
    tr_keys = db.execute(
        select(Transfer.id, Transfer.ticket_id).where(Transfer.invite_token_hash == token_hash)
    ).one_or_none()
    if tr_keys is None:
        raise not_found("转票链接无效或不存在", code="INVITE_NOT_FOUND")

    # 先判断当前是否有已登录用户（若有登录态且将以其身份接收，强制校验 CSRF）
    logged_in_user: User | None = None
    has_user_cookie = bool(request.cookies.get("ticket_user_sid"))
    if has_user_cookie:
        try:
            logged_in_user, _ = resolve_user_session(db, request, require_csrf=True)
        except Exception:
            logged_in_user = None

    verified_invite = _read_invite_verification(request, token_hash)

    event = ensure_event_config(db, for_update=True)
    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == tr_keys[1])
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    transfer = db.execute(
        select(Transfer)
        .where(Transfer.id == tr_keys[0])
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()

    now = utcnow()
    if transfer.state != "PENDING":
        raise conflict(
            f"该转票请求已结束（当前状态：{transfer.state}），无法重复接受",
            code="INVITE_NOT_PENDING",
        )

    if now >= event.transfer_deadline or now >= transfer.expires_at:
        transfer.state = "EXPIRED"
        transfer.finished_at = now
        transfer.reason = "转票邀请已超过有效期或晚会全局转票截止时间"
        if ticket.status == "PENDING_TRANSFER":
            ticket.status = "ACTIVE"
        db.commit()
        raise conflict("转票邀请已超时或已过全局转票截止时间，无法接受", code="INVITE_EXPIRED")

    if ticket.status == "REVOKED":
        transfer.state = "CANCELLED"
        transfer.finished_at = now
        transfer.reason = "关联电子票已被撤销"
        db.commit()
        raise conflict("该电子票已被管理员撤销，无法接收", code="TICKET_REVOKED")

    if ticket.status != "PENDING_TRANSFER" or ticket.owner_id != transfer.sender_id:
        raise conflict("票据状态已变更，请刷新页面查看最新结果", code="TICKET_STATE_CONFLICT")

    existing_target_user = db.execute(
        select(User)
        .where(User.student_id == transfer.target_student_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    created_new_account = False
    new_session_info: dict[str, Any] | None = None

    if existing_target_user is not None:
        if existing_target_user.name != transfer.target_name:
            raise conflict(
                "转出方填写的接收方姓名与该学号在系统中已登记的姓名不一致，请联系转出方取消后重新填写",
                code="TARGET_NAME_CONFLICT",
            )
        if existing_target_user.status != "ACTIVE":
            raise forbidden("目标接收账号已被禁用，请联系管理员", code="USER_DISABLED")
        if logged_in_user is None:
            # 再次显式检查是否因为缺少 CSRF 头导致未能通过会话校验
            if has_user_cookie:
                logged_in_user, _ = resolve_user_session(db, request, require_csrf=True)
            else:
                raise unauthorized(
                    "目标学号已有系统账号，请先使用该学生账号登录后再确认接收",
                    code="EXISTING_USER_LOGIN_REQUIRED",
                )
        if (
            logged_in_user.id != existing_target_user.id
            or logged_in_user.student_id != transfer.target_student_id
            or logged_in_user.name != transfer.target_name
        ):
            raise forbidden(
                "当前登录账号并非本次转票指定的接收人，请切换为目标接收人账号后重试",
                code="TARGET_IDENTITY_MISMATCH",
            )
        receiver = existing_target_user
    else:
        if verified_invite is None:
            raise unauthorized(
                "您尚未在系统中建立账号，请先完成邮箱验证后再确认接收",
                code="EMAIL_VERIFICATION_REQUIRED",
            )
        verified_email = verified_invite["email"]
        plain_cred = generate_student_credential()
        cred_hash = hash_secret(plain_cred)
        receiver = User(
            name=transfer.target_name,
            student_id=transfer.target_student_id,
            email=verified_email,
            email_verified_at=now,
            credential_hash=cred_hash,
            credential_version=1,
            status="ACTIVE",
        )
        db.add(receiver)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise conflict(
                "该学号刚刚已建立系统账号，请刷新页面后使用账号密码登录接收",
                code="CONCURRENT_ACCOUNT_CREATED",
            ) from exc

        create_credential_mail_job(
            db,
            user=receiver,
            event=event,
            plain_credential=plain_cred,
            kind="NEW_RECEIVER_CREDENTIAL",
            immediate_queue=True,
        )
        created_new_account = True

    old_owner_id = ticket.owner_id
    ticket.owner_id = receiver.id
    ticket.status = "ACTIVE"
    ticket.revision += 1

    transfer.receiver_id = receiver.id
    transfer.state = "ACCEPTED"
    transfer.finished_at = now
    transfer.reason = None

    record_audit(
        db,
        actor_type="USER",
        actor_id=str(receiver.id),
        action="TRANSFER_ACCEPTED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        metadata={
            "ticket_id": str(ticket.id),
            "ticket_no": ticket.ticket_no,
            "old_owner_id": str(old_owner_id),
            "new_owner_id": str(receiver.id),
            "new_revision": ticket.revision,
            "created_new_account": created_new_account,
        },
    )
    db.commit()

    _clear_invite_verification(request, response)
    if created_new_account:
        new_session_info = create_user_session(receiver, response)

    return {
        "transfer_id": str(transfer.id),
        "state": "ACCEPTED",
        "ticket_id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "revision": ticket.revision,
        "created_new_account": created_new_account,
        "session": new_session_info,
    }


def reject_invite(
    db: Session,
    *,
    raw_token: str,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    token_hash = hash_token(raw_token.strip())

    tr_keys = db.execute(
        select(Transfer.id, Transfer.ticket_id).where(Transfer.invite_token_hash == token_hash)
    ).one_or_none()
    if tr_keys is None:
        raise not_found("转票链接无效或不存在", code="INVITE_NOT_FOUND")

    logged_in_user: User | None = None
    has_user_cookie = bool(request.cookies.get("ticket_user_sid"))
    if has_user_cookie:
        try:
            logged_in_user, _ = resolve_user_session(db, request, require_csrf=True)
        except Exception:
            logged_in_user = None

    verified_invite = _read_invite_verification(request, token_hash)

    event = ensure_event_config(db, for_update=True)
    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == tr_keys[1])
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    transfer = db.execute(
        select(Transfer)
        .where(Transfer.id == tr_keys[0])
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()

    now = utcnow()
    if transfer.state != "PENDING":
        raise conflict(
            f"该转票请求已结束（当前状态：{transfer.state}），无需重复拒绝",
            code="INVITE_NOT_PENDING",
        )

    if now >= event.transfer_deadline or now >= transfer.expires_at:
        transfer.state = "EXPIRED"
        transfer.finished_at = now
        transfer.reason = "转票邀请已超过有效期或截止时间"
        if ticket.status == "PENDING_TRANSFER":
            ticket.status = "ACTIVE"
        db.commit()
        raise conflict("转票邀请已超时过期，票据已恢复原持票人持有", code="INVITE_EXPIRED")

    existing_target_user = db.execute(
        select(User).where(User.student_id == transfer.target_student_id)
    ).scalar_one_or_none()

    if existing_target_user is not None:
        if logged_in_user is None:
            if has_user_cookie:
                logged_in_user, _ = resolve_user_session(db, request, require_csrf=True)
            else:
                raise unauthorized(
                    "目标接收学号已有账号，请先使用目标接收人账号登录后再执行拒绝",
                    code="EXISTING_USER_LOGIN_REQUIRED",
                )
        if (
            logged_in_user.id != existing_target_user.id
            or logged_in_user.student_id != transfer.target_student_id
            or logged_in_user.name != transfer.target_name
        ):
            raise forbidden("当前登录账号并非本次转票的目标接收人，无权拒绝该邀请", code="TARGET_IDENTITY_MISMATCH")
        actor_id = str(logged_in_user.id)
    else:
        if verified_invite is None:
            raise unauthorized("请先完成接收人邮箱验证后再执行拒绝操作", code="EMAIL_VERIFICATION_REQUIRED")
        actor_id = f"verified_email:{mask_email(verified_invite['email'])}"

    transfer.state = "REJECTED"
    transfer.finished_at = now
    transfer.reason = "接收方主动拒绝接收"
    if ticket.status == "PENDING_TRANSFER":
        ticket.status = "ACTIVE"

    record_audit(
        db,
        actor_type="USER",
        actor_id=actor_id,
        action="TRANSFER_REJECTED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        metadata={"ticket_id": str(ticket.id), "ticket_no": ticket.ticket_no},
    )
    db.commit()
    _clear_invite_verification(request, response)
    return {
        "transfer_id": str(transfer.id),
        "state": "REJECTED",
        "ticket_no": ticket.ticket_no,
    }
