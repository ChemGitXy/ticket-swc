from __future__ import annotations

import io
import secrets
import uuid
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.audit import record_audit
from app.core.exceptions import bad_input, conflict, not_found
from app.core.security import (
    generate_student_credential,
    hash_secret,
    sanitize_invisible_text,
    validate_person_name,
    validate_student_id,
)
from app.db.base import utcnow
from app.db.models import Admin, AuditLog, EventConfig, Ticket, Transfer, User
from app.modules.auth.service import revoke_user_sessions
from app.modules.events.service import (
    ensure_event_config,
    format_iso_shanghai,
    serialize_admin_event,
)
from app.modules.mail.service import create_credential_mail_job, get_mail_summary
from app.modules.tickets.service import settle_expired_transfers_for_event

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_SYS_RANDOM = secrets.SystemRandom()


def _build_pool_summary(db: Session, event: EventConfig) -> dict[str, Any]:
    total_capacity = max(0, event.ticket_max - event.ticket_min + 1)
    issued_ticket_count = int(
        db.execute(
            select(func.count()).select_from(Ticket).where(Ticket.event_id == event.id)
        ).scalar_one()
        or 0
    )
    valid_tickets_count = int(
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
    revoked_tickets_count = int(
        db.execute(
            select(func.count())
            .select_from(Ticket)
            .where(Ticket.event_id == event.id, Ticket.status == "REVOKED")
        ).scalar_one()
        or 0
    )
    checked_in_tickets_count = int(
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
        "ticket_min": event.ticket_min,
        "ticket_max": event.ticket_max,
        "ticket_width": event.ticket_width,
        "total_capacity": total_capacity,
        "issued_ticket_count": issued_ticket_count,
        "available_ticket_count": max(0, total_capacity - issued_ticket_count),
        "valid_tickets_count": valid_tickets_count,
        "revoked_tickets_count": revoked_tickets_count,
        "checked_in_tickets_count": checked_in_tickets_count,
    }


def _safe_excel_text(value: str) -> str:
    s = str(value or "")
    if s.startswith(("=", "+", "-", "@")):
        return f"'{s}"
    return s


def get_dashboard_stats(db: Session) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    imported_users_count = int(
        db.execute(
            select(func.count(func.distinct(Ticket.initial_owner_id))).where(
                Ticket.event_id == event.id
            )
        ).scalar_one()
        or 0
    )
    total_users_count = int(
        db.execute(select(func.count()).select_from(User)).scalar_one() or 0
    )
    valid_tickets_count = int(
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
    revoked_tickets_count = int(
        db.execute(
            select(func.count())
            .select_from(Ticket)
            .where(Ticket.event_id == event.id, Ticket.status == "REVOKED")
        ).scalar_one()
        or 0
    )
    checked_in_tickets_count = int(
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
    pending_transfers_count = int(
        db.execute(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.state == "PENDING")
        ).scalar_one()
        or 0
    )
    completed_transfers_count = int(
        db.execute(
            select(func.count())
            .select_from(Transfer)
            .where(Transfer.state == "ACCEPTED")
        ).scalar_one()
        or 0
    )

    mail_summary = get_mail_summary(db)
    dispatched_target = (
        mail_summary["queued"]
        + mail_summary["sending"]
        + mail_summary["sent"]
        + mail_summary["retry_wait"]
        + mail_summary["failed"]
    )
    mail_completion_rate = (
        round(mail_summary["sent"] * 100.0 / dispatched_target, 1)
        if dispatched_target > 0
        else 0.0
    )

    return {
        "imported_users_count": imported_users_count,
        "total_users_count": total_users_count,
        "valid_tickets_count": valid_tickets_count,
        "revoked_tickets_count": revoked_tickets_count,
        "checked_in_tickets_count": checked_in_tickets_count,
        "unchecked_valid_tickets_count": max(0, valid_tickets_count - checked_in_tickets_count),
        "pending_transfers_count": pending_transfers_count,
        "completed_transfers_count": completed_transfers_count,
        "mail_completion_rate": mail_completion_rate,
        "mail_summary": mail_summary,
        "event": serialize_admin_event(db, event),
    }


def list_users(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    keyword: str | None = None,
) -> dict[str, Any]:
    ticket_cnt_subq = (
        select(Ticket.owner_id, func.count().label("tk_count"))
        .where(Ticket.status.in_(["ACTIVE", "PENDING_TRANSFER"]))
        .group_by(Ticket.owner_id)
        .subquery()
    )

    stmt = select(User, func.coalesce(ticket_cnt_subq.c.tk_count, 0)).outerjoin(
        ticket_cnt_subq, User.id == ticket_cnt_subq.c.owner_id
    )
    cnt_stmt = select(func.count()).select_from(User)

    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        cond = or_(
            User.name.ilike(kw),
            User.student_id.ilike(kw),
            User.email.ilike(kw),
        )
        stmt = stmt.where(cond)
        cnt_stmt = cnt_stmt.where(cond)

    total = int(db.execute(cnt_stmt).scalar_one() or 0)
    rows = db.execute(
        stmt.order_by(User.student_id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": str(u.id),
            "name": u.name,
            "student_id": u.student_id,
            "email": u.email,
            "email_verified_at": format_iso_shanghai(u.email_verified_at),
            "credential_version": u.credential_version,
            "status": u.status,
            "valid_ticket_count": int(tk_cnt),
            "created_at": format_iso_shanghai(u.created_at),
        }
        for u, tk_cnt in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def reset_user_credential(
    db: Session,
    *,
    admin: Admin,
    user_id: uuid.UUID,
    reason: str,
    confirm: bool,
    new_email: str | None = None,
) -> dict[str, Any]:
    if not confirm:
        raise bad_input("请勾选确认后再执行登录凭证重置")
    clean_reason = reason.strip()
    if len(clean_reason) < 2:
        raise bad_input("请填写核实身份后的重置原因")

    event = ensure_event_config(db)
    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if user is None:
        raise not_found("目标学生用户不存在")

    old_email = user.email
    if new_email and new_email.strip():
        user.email = new_email.strip().lower()

    plain_cred = generate_student_credential()
    user.credential_hash = hash_secret(plain_cred)
    user.credential_version += 1

    job = create_credential_mail_job(
        db,
        user=user,
        event=event,
        plain_credential=plain_cred,
        kind="RESET_CREDENTIAL",
        immediate_queue=True,
    )
    db.flush()

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="USER_CREDENTIAL_RESET",
        entity_type="user",
        entity_id=str(user.id),
        metadata={
            "student_id": user.student_id,
            "new_credential_version": user.credential_version,
            "email_updated": old_email != user.email,
            "mail_job_id": str(job.id),
            "reason": clean_reason,
        },
    )
    db.commit()

    # 立即在 Redis 中吊销该学生的旧有效会话
    revoke_user_sessions(str(user.id))

    return {
        "user_id": str(user.id),
        "student_id": user.student_id,
        "credential_version": user.credential_version,
        "mail_job_id": str(job.id),
        "recipient": user.email,
    }


def list_admin_tickets(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    keyword: str | None = None,
    transferred_only: bool = False,
    checked_in: bool | None = None,
    checkin_source: str | None = None,
    valid_only: bool = False,
) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    OwnerUser = aliased(User)
    InitialUser = aliased(User)

    stmt = (
        select(Ticket, OwnerUser, InitialUser)
        .join(OwnerUser, Ticket.owner_id == OwnerUser.id)
        .join(InitialUser, Ticket.initial_owner_id == InitialUser.id)
        .where(Ticket.event_id == event.id)
    )
    cnt_stmt = (
        select(func.count())
        .select_from(Ticket)
        .join(OwnerUser, Ticket.owner_id == OwnerUser.id)
        .join(InitialUser, Ticket.initial_owner_id == InitialUser.id)
        .where(Ticket.event_id == event.id)
    )

    filters = []
    if valid_only:
        filters.append(Ticket.status.in_(["ACTIVE", "PENDING_TRANSFER"]))
    if status and status.strip():
        filters.append(Ticket.status == status.strip().upper())
    if transferred_only:
        filters.append(Ticket.owner_id != Ticket.initial_owner_id)
    if checked_in is not None:
        filters.append(Ticket.checked_in.is_(checked_in))
    if checkin_source and checkin_source.strip():
        filters.append(Ticket.checkin_source == checkin_source.strip().upper())
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        filters.append(
            or_(
                Ticket.ticket_no.ilike(kw),
                OwnerUser.name.ilike(kw),
                OwnerUser.student_id.ilike(kw),
                InitialUser.name.ilike(kw),
                InitialUser.student_id.ilike(kw),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        cnt_stmt = cnt_stmt.where(*filters)

    total = int(db.execute(cnt_stmt).scalar_one() or 0)
    rows = db.execute(
        stmt.order_by(Ticket.ticket_no.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": str(t.id),
            "ticket_no": t.ticket_no,
            "status": t.status,
            "checked_in": t.checked_in,
            "checked_in_at": format_iso_shanghai(t.checked_in_at),
            "checked_in_by": t.checked_in_by,
            "checkin_source": t.checkin_source,
            "revision": t.revision,
            "is_transferred": t.owner_id != t.initial_owner_id,
            "owner": {
                "id": str(owner.id),
                "name": owner.name,
                "student_id": owner.student_id,
                "email": owner.email,
            },
            "initial_owner": {
                "id": str(init_owner.id),
                "name": init_owner.name,
                "student_id": init_owner.student_id,
            },
            "revoke_reason": t.revoke_reason,
            "revoked_at": format_iso_shanghai(t.revoked_at),
            "updated_at": format_iso_shanghai(t.updated_at),
        }
        for t, owner, init_owner in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pool_summary": _build_pool_summary(db, event),
    }


def manual_issue_tickets(
    db: Session,
    *,
    admin: Admin,
    name: str,
    student_id: str,
    email: str,
    count: int,
    send_mail: bool = True,
    reason: str = "管理员手动分配余票",
) -> dict[str, Any]:
    """管理员从剩余票池中为指定姓名+学号+邮箱手动分配可选数量的票号。"""
    try:
        clean_name = validate_person_name(name, "姓名")
        clean_sid = validate_student_id(student_id, "学号")
    except ValueError as exc:
        raise bad_input(str(exc)) from exc

    clean_email = sanitize_invisible_text(email).lower()
    clean_reason = reason.strip()
    if len(clean_reason) < 2:
        raise bad_input("请填写至少 2 个字的分配原因")
    if count < 1 or count > 50:
        raise bad_input("单次手动分配数量需在 1 至 50 张之间")

    # 按固定顺序加锁：先锁 event_config，再锁目标用户（如存在）
    event = ensure_event_config(db, for_update=True)
    used_ticket_nos = set(
        db.execute(select(Ticket.ticket_no).where(Ticket.event_id == event.id)).scalars().all()
    )
    candidate_pool = [
        f"{num:0{event.ticket_width}d}"
        for num in range(event.ticket_min, event.ticket_max + 1)
        if f"{num:0{event.ticket_width}d}" not in used_ticket_nos
    ]
    if len(candidate_pool) < count:
        raise conflict(
            f"当前剩余余票不足（需要 {count} 张，当前仅剩 {len(candidate_pool)} 张）",
            code="INSUFFICIENT_TICKET_POOL",
        )

    user = db.execute(
        select(User).where(User.student_id == clean_sid).with_for_update()
    ).scalar_one_or_none()

    created_new_user = False
    mail_queued = False
    mail_job_id: str | None = None

    if user is not None:
        if user.name != clean_name:
            raise conflict(
                f"该学号在系统中已存在账号且登记姓名不一致（系统记录为 {user.name}）",
                code="USER_NAME_MISMATCH",
            )
    else:
        plain_cred = generate_student_credential()
        user = User(
            name=clean_name,
            student_id=clean_sid,
            email=clean_email,
            credential_hash=hash_secret(plain_cred),
            credential_version=1,
            status="ACTIVE",
        )
        db.add(user)
        db.flush()
        created_new_user = True

        job = create_credential_mail_job(
            db,
            user=user,
            event=event,
            plain_credential=plain_cred,
            kind="INITIAL_CREDENTIAL",
            immediate_queue=send_mail,
        )
        db.flush()
        mail_queued = bool(send_mail)
        mail_job_id = str(job.id)

    assigned_numbers = sorted(_SYS_RANDOM.sample(candidate_pool, count))
    for ticket_no in assigned_numbers:
        db.add(
            Ticket(
                event_id=event.id,
                ticket_no=ticket_no,
                initial_owner_id=user.id,
                owner_id=user.id,
                status="ACTIVE",
                revision=1,
                import_batch_id=None,
            )
        )
    db.flush()

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="ADMIN_MANUAL_TICKETS_ISSUED",
        entity_type="user",
        entity_id=str(user.id),
        metadata={
            "name": user.name,
            "student_id": user.student_id,
            "email": user.email,
            "count": len(assigned_numbers),
            "ticket_nos": assigned_numbers,
            "created_new_user": created_new_user,
            "mail_queued": mail_queued,
            "mail_job_id": mail_job_id,
            "reason": clean_reason,
        },
    )
    db.commit()

    return {
        "user": {
            "id": str(user.id),
            "name": user.name,
            "student_id": user.student_id,
            "email": user.email,
        },
        "created_new_user": created_new_user,
        "mail_queued": mail_queued,
        "count": len(assigned_numbers),
        "ticket_nos": assigned_numbers,
        "pool_summary": _build_pool_summary(db, event),
    }


def revoke_ticket(
    db: Session,
    *,
    admin: Admin,
    ticket_id: uuid.UUID,
    reason: str,
    confirm: bool,
) -> dict[str, Any]:
    if not confirm:
        raise bad_input("撤销异常票属于不可逆高危操作，请二次确认后再提交")
    clean_reason = reason.strip()
    if len(clean_reason) < 2:
        raise bad_input("请填写撤销该电子票的具体原因")

    # 按固定顺序加锁：event_config -> ticket -> transfer
    _event = ensure_event_config(db, for_update=True)
    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if ticket is None:
        raise not_found("未找到该电子票")
    if ticket.status == "REVOKED":
        raise conflict("该电子票已处于撤销状态", code="ALREADY_REVOKED")

    now = utcnow()
    cancelled_transfer_id: str | None = None
    pending_tr = db.execute(
        select(Transfer)
        .where(Transfer.ticket_id == ticket.id, Transfer.state == "PENDING")
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if pending_tr is not None:
        pending_tr.state = "CANCELLED"
        pending_tr.finished_at = now
        pending_tr.reason = f"管理员撤销票据：{clean_reason}"
        cancelled_transfer_id = str(pending_tr.id)

    ticket.status = "REVOKED"
    ticket.revoke_reason = clean_reason
    ticket.revoked_at = now
    ticket.revision += 1

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="TICKET_REVOKED",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={
            "ticket_no": ticket.ticket_no,
            "owner_id": str(ticket.owner_id),
            "cancelled_transfer_id": cancelled_transfer_id,
            "reason": clean_reason,
        },
    )
    db.commit()
    return {
        "ticket_id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "status": "REVOKED",
        "cancelled_transfer_id": cancelled_transfer_id,
    }


def undo_ticket_checkin(
    db: Session,
    *,
    admin: Admin,
    ticket_id: uuid.UUID,
    reason: str,
    confirm: bool,
) -> dict[str, Any]:
    if not confirm:
        raise bad_input("请勾选确认后再执行撤销检票")
    clean_reason = reason.strip()
    if len(clean_reason) < 2:
        raise bad_input("请填写撤销检票的具体原因")

    ticket = db.execute(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if ticket is None:
        raise not_found("未找到该电子票")
    if not ticket.checked_in:
        raise conflict("该电子票尚未检票，无需撤销", code="NOT_CHECKED_IN")

    prev_checked_in_at = format_iso_shanghai(ticket.checked_in_at)
    prev_checked_in_by = ticket.checked_in_by

    ticket.checked_in = False
    ticket.checked_in_at = None
    ticket.checked_in_by = None
    ticket.checkin_source = None
    ticket.checkin_request_id = None

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="TICKET_CHECKIN_UNDONE",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={
            "ticket_no": ticket.ticket_no,
            "prev_checked_in_at": prev_checked_in_at,
            "prev_checked_in_by": prev_checked_in_by,
            "reason": clean_reason,
        },
    )
    db.commit()
    return {
        "ticket_id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "checked_in": False,
    }


def batch_admin_checkin(
    db: Session,
    *,
    admin: Admin,
    ticket_ids: list[uuid.UUID],
) -> dict[str, Any]:
    """管理员在后台按勾选列表单选/多选一键检票（标记来源为 ADMIN）。"""
    unique_ids = sorted(set(ticket_ids))
    if not unique_ids:
        raise bad_input("请至少选择一张电子票")

    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    tickets = list(
        db.execute(
            select(Ticket)
            .where(Ticket.event_id == event.id, Ticket.id.in_(unique_ids))
            .order_by(Ticket.id.asc())
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalars()
        .all()
    )

    now = utcnow()
    operator_label = f"管理员({admin.username})"
    checked_nos: list[str] = []
    skipped_count = 0

    for tk in tickets:
        if tk.status == "REVOKED" or tk.checked_in:
            skipped_count += 1
            continue
        if tk.status == "PENDING_TRANSFER":
            pending_tr = db.execute(
                select(Transfer)
                .where(Transfer.ticket_id == tk.id, Transfer.state == "PENDING")
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if pending_tr is not None:
                pending_tr.state = "CANCELLED"
                pending_tr.finished_at = now
                pending_tr.reason = "管理员现场一键检票，自动取消未完成转票"
            tk.status = "ACTIVE"

        tk.checked_in = True
        tk.checked_in_at = now
        tk.checked_in_by = operator_label
        tk.checkin_source = "ADMIN"
        tk.checkin_request_id = None
        checked_nos.append(tk.ticket_no)

    skipped_count += max(0, len(unique_ids) - len(tickets))

    if checked_nos:
        db.flush()
        record_audit(
            db,
            actor_type="ADMIN",
            actor_id=str(admin.id),
            action="ADMIN_BATCH_CHECKIN",
            entity_type="event_config",
            entity_id=str(event.id),
            metadata={
                "checked_in_count": len(checked_nos),
                "skipped_count": skipped_count,
                "ticket_nos": sorted(checked_nos)[:50],
                "checked_in_by": operator_label,
            },
        )
        db.commit()

    return {
        "checked_in_count": len(checked_nos),
        "skipped_count": skipped_count,
        "ticket_nos": sorted(checked_nos),
        "pool_summary": _build_pool_summary(db, event),
    }


def list_admin_transfers(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    state: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    SenderUser = aliased(User)
    ReceiverUser = aliased(User)

    stmt = (
        select(Transfer, SenderUser, ReceiverUser)
        .join(SenderUser, Transfer.sender_id == SenderUser.id)
        .outerjoin(ReceiverUser, Transfer.receiver_id == ReceiverUser.id)
    )
    cnt_stmt = (
        select(func.count())
        .select_from(Transfer)
        .join(SenderUser, Transfer.sender_id == SenderUser.id)
        .outerjoin(ReceiverUser, Transfer.receiver_id == ReceiverUser.id)
    )

    filters = []
    if state and state.strip():
        filters.append(Transfer.state == state.strip().upper())
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        filters.append(
            or_(
                Transfer.ticket_no_snapshot.ilike(kw),
                SenderUser.name.ilike(kw),
                SenderUser.student_id.ilike(kw),
                Transfer.target_name.ilike(kw),
                Transfer.target_student_id.ilike(kw),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        cnt_stmt = cnt_stmt.where(*filters)

    total = int(db.execute(cnt_stmt).scalar_one() or 0)
    rows = db.execute(
        stmt.order_by(Transfer.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": str(tr.id),
            "ticket_id": str(tr.ticket_id),
            "ticket_no": tr.ticket_no_snapshot,
            "sender": {
                "id": str(sender.id),
                "name": sender.name,
                "student_id": sender.student_id,
            },
            "target_name": tr.target_name,
            "target_student_id": tr.target_student_id,
            "receiver": (
                {
                    "id": str(receiver.id),
                    "name": receiver.name,
                    "student_id": receiver.student_id,
                }
                if receiver
                else None
            ),
            "state": tr.state,
            "reason": tr.reason,
            "expires_at": format_iso_shanghai(tr.expires_at),
            "finished_at": format_iso_shanghai(tr.finished_at),
            "created_at": format_iso_shanghai(tr.created_at),
        }
        for tr, sender, receiver in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def export_valid_tickets_excel(
    db: Session,
    *,
    admin: Admin,
    checked_in_only: bool = False,
    include_checkin: bool = False,
) -> tuple[bytes, str, dict[str, str], str]:
    """导出有效持票名单：截止前标记临时快照，截止后在一致性事务内结清未决转让并导出最终名单。"""
    event = ensure_event_config(db, for_update=True)
    now = utcnow()
    is_final = now >= event.transfer_deadline

    # 结清超时或到达全局截止时间的未决转票
    if is_final:
        pending_list = list(
            db.execute(select(Transfer).where(Transfer.state == "PENDING").with_for_update())
            .scalars()
            .all()
        )
        if pending_list:
            tk_ids = [tr.ticket_id for tr in pending_list]
            tk_map = {
                tk.id: tk
                for tk in db.execute(select(Ticket).where(Ticket.id.in_(tk_ids)).with_for_update())
                .scalars()
                .all()
            }
            for tr in pending_list:
                tr.state = "EXPIRED"
                tr.finished_at = now
                tr.reason = "已到达转票截止时间，导出最终名单前自动结清"
                tk = tk_map.get(tr.ticket_id)
                if tk and tk.status == "PENDING_TRANSFER":
                    tk.status = "ACTIVE"
            db.flush()
    else:
        expired_list = list(
            db.execute(
                select(Transfer)
                .where(Transfer.state == "PENDING", Transfer.expires_at <= now)
                .with_for_update()
            )
            .scalars()
            .all()
        )
        for tr in expired_list:
            tr.state = "EXPIRED"
            tr.finished_at = now
            tr.reason = "转票邀请超过24小时未确认，已自动过期"
            tk = db.execute(select(Ticket).where(Ticket.id == tr.ticket_id).with_for_update()).scalar_one()
            if tk.status == "PENDING_TRANSFER":
                tk.status = "ACTIVE"
        if expired_list:
            db.flush()

    show_checkin_cols = checked_in_only or include_checkin
    valid_stmt = (
        select(
            User.name,
            User.student_id,
            Ticket.ticket_no,
            Ticket.checked_in,
            Ticket.checked_in_at,
            Ticket.checked_in_by,
            Ticket.checkin_source,
        )
        .join(Ticket, Ticket.owner_id == User.id)
        .where(
            Ticket.event_id == event.id,
            Ticket.status.in_(["ACTIVE", "PENDING_TRANSFER"]),
        )
    )
    if checked_in_only:
        valid_stmt = valid_stmt.where(Ticket.checked_in.is_(True))
    valid_rows = db.execute(valid_stmt.order_by(Ticket.ticket_no.asc())).all()

    ts_compact = now.astimezone(SHANGHAI_TZ).strftime("%Y%m%d_%H%M%S")
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if checked_in_only:
        wb = Workbook()
        ws_data = wb.active
        assert ws_data is not None
        ws_data.title = "门票名单"
        ws_data.freeze_panes = "A2"

        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(fill_type="solid", start_color="C00000", end_color="C00000")
        for col_idx, title in enumerate(["学号", "票号"], start=1):
            cell = ws_data.cell(row=1, column=col_idx, value=title)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = "@"

        for row_idx, (_u_name, u_sid, t_no, *_rest) in enumerate(valid_rows, start=2):
            for col_idx, raw_val in enumerate((u_sid, t_no), start=1):
                c = ws_data.cell(row=row_idx, column=col_idx)
                c.value = _safe_excel_text(raw_val)
                c.data_type = "s"
                c.number_format = "@"

        ws_data.column_dimensions["A"].width = 20
        ws_data.column_dimensions["B"].width = 18

        buf = io.BytesIO()
        wb.save(buf)
        file_bytes = buf.getvalue()
        cn_filename = f"已检票名单_{len(valid_rows)}张_{ts_compact}.xlsx"
    else:
        wb = Workbook()
        ws_data = wb.active
        assert ws_data is not None
        ws_data.title = "有效持票名单"

        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(fill_type="solid", start_color="C82814", end_color="C82814")
        headers = (
            ["姓名", "学号", "票号", "检票状态", "检票时间", "检票员"]
            if show_checkin_cols
            else ["姓名", "学号", "票号"]
        )
        for col_idx, title in enumerate(headers, start=1):
            cell = ws_data.cell(row=1, column=col_idx, value=title)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = "@"

        for row_idx, (u_name, u_sid, t_no, t_chk, t_chk_at, t_chk_by, t_chk_src) in enumerate(
            valid_rows, start=2
        ):
            chk_time_str = (
                t_chk_at.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")
                if t_chk_at
                else ""
            )
            if not t_chk:
                chk_label = "未检票"
            elif t_chk_src == "ADMIN":
                chk_label = "管理员检票"
            else:
                chk_label = "检票台检票"
            row_vals = (
                (u_name, u_sid, t_no, chk_label, chk_time_str, t_chk_by or "")
                if show_checkin_cols
                else (u_name, u_sid, t_no)
            )
            for col_idx, raw_val in enumerate(row_vals, start=1):
                c = ws_data.cell(row=row_idx, column=col_idx)
                c.value = _safe_excel_text(raw_val)
                c.data_type = "s"
                c.number_format = "@"

        ws_data.column_dimensions["A"].width = 20
        ws_data.column_dimensions["B"].width = 22
        ws_data.column_dimensions["C"].width = 16
        if show_checkin_cols:
            ws_data.column_dimensions["D"].width = 14
            ws_data.column_dimensions["E"].width = 22
            ws_data.column_dimensions["F"].width = 20

        # 第二工作表记录醒目的版本标记、导出时间与有效票数量，保持第一工作表严格三列供检票/抽奖系统直接读取
        ws_meta = wb.create_sheet(title="导出说明与版本标识")
        export_time_str = now.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S (Asia/Shanghai)")
        deadline_str = event.transfer_deadline.astimezone(SHANGHAI_TZ).strftime(
            "%Y-%m-%d %H:%M:%S (Asia/Shanghai)"
        )
        snapshot_label = (
            "【最终有效持票名单】转票已截止且未完成转让已全部结清，可用于现场检票与抽奖"
            if is_final
            else "【临时快照 - 转票尚未截止】当前持票归属仍可能变动，请勿作为最终检票名单"
        )
        meta_rows = [
            ("名单版本性质", snapshot_label),
            ("晚会名称", event.title),
            ("导出时间", export_time_str),
            ("全局转票截止时间", deadline_str),
            ("有效持票总张数", str(len(valid_rows))),
        ]
        for r_i, (k, v) in enumerate(meta_rows, start=1):
            ck = ws_meta.cell(row=r_i, column=1, value=k)
            cv = ws_meta.cell(row=r_i, column=2, value=_safe_excel_text(v))
            ck.font = Font(bold=True)
            ck.number_format = "@"
            cv.data_type = "s"
            cv.number_format = "@"
            if r_i == 1 and not is_final:
                cv.font = Font(bold=True, color="C82814")
        ws_meta.column_dimensions["A"].width = 22
        ws_meta.column_dimensions["B"].width = 72

        buf = io.BytesIO()
        wb.save(buf)
        file_bytes = buf.getvalue()
        if is_final:
            cn_filename = f"最终有效持票名单_{len(valid_rows)}张_{ts_compact}.xlsx"
        else:
            cn_filename = f"临时快照_转票未截止_{len(valid_rows)}张_{ts_compact}.xlsx"

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="TICKETS_EXPORTED",
        entity_type="event_config",
        entity_id=str(event.id),
        metadata={
            "is_final": is_final,
            "checked_in_only": checked_in_only,
            "format": "xlsx",
            "exported_ticket_count": len(valid_rows),
            "exported_at": format_iso_shanghai(now),
        },
    )
    db.commit()

    extra_headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(cn_filename)}",
        "Cache-Control": "no-store",
        "X-Export-Snapshot-Type": "FINAL" if is_final else "TEMPORARY_SNAPSHOT",
        "X-Export-Count": str(len(valid_rows)),
        "X-Export-Time": format_iso_shanghai(now) or "",
    }
    return file_bytes, cn_filename, extra_headers, media_type


def list_audit_logs(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    action: str | None = None,
    actor_type: str | None = None,
) -> dict[str, Any]:
    stmt = select(AuditLog)
    cnt_stmt = select(func.count()).select_from(AuditLog)

    filters = []
    if action and action.strip():
        filters.append(AuditLog.action == action.strip().upper())
    if actor_type and actor_type.strip():
        filters.append(AuditLog.actor_type == actor_type.strip().upper())

    if filters:
        stmt = stmt.where(*filters)
        cnt_stmt = cnt_stmt.where(*filters)

    total = int(db.execute(cnt_stmt).scalar_one() or 0)
    rows = list(
        db.execute(
            stmt.order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )

    items = [
        {
            "id": str(log.id),
            "actor_type": log.actor_type,
            "actor_id": log.actor_id,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "request_id": log.request_id,
            "metadata": log.metadata_json,
            "created_at": format_iso_shanghai(log.created_at),
        }
        for log in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }
