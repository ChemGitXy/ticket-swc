from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.exceptions import bad_input, conflict
from app.core.logging import sanitize_log_text
from app.core.security import decrypt_mail_payload, encrypt_mail_payload, mask_email
from app.db.base import utcnow
from app.db.models import Admin, EventConfig, MailJob, User
from app.modules.events.service import format_iso_shanghai
from app.modules.mail.sender import MailDeliveryError, MailSender, build_mail_sender
from app.modules.mail.templates import render_mail_content


def create_credential_mail_job(
    db: Session,
    *,
    user: User,
    event: EventConfig,
    plain_credential: str,
    kind: str,
    immediate_queue: bool,
) -> MailJob:
    """创建凭证邮件任务（初始导入为 DRAFT，新用户接收与重置为立即 QUEUED）。"""
    settings = get_settings()
    dedupe_key = f"{kind.lower()}:{user.id}:v{user.credential_version}"
    existing = db.execute(select(MailJob).where(MailJob.dedupe_key == dedupe_key)).scalar_one_or_none()
    if existing is not None:
        return existing

    subject_map = {
        "INITIAL_CREDENTIAL": f"【{event.title}】电子票领取与登录凭证通知",
        "NEW_RECEIVER_CREDENTIAL": f"【{event.title}】转票接收成功与账号凭证通知",
        "RESET_CREDENTIAL": f"【{event.title}】登录凭证重置通知",
    }
    payload = {
        "name": user.name,
        "student_id": user.student_id,
        "credential": plain_credential,
        "event_title": event.title,
        "event_theme": event.theme,
        "venue": event.venue,
        "starts_at": format_iso_shanghai(event.starts_at),
        "public_url": settings.public_base_url,
        "contact_info": event.contact_info,
    }
    now = utcnow()
    job = MailJob(
        user_id=user.id,
        recipient=user.email,
        kind=kind,
        credential_version=user.credential_version,
        dedupe_key=dedupe_key,
        subject=subject_map[kind],
        encrypted_payload=encrypt_mail_payload(payload),
        state="QUEUED" if immediate_queue else "DRAFT",
        attempts=0,
        max_attempts=3,
        next_run_at=now if immediate_queue else None,
    )
    db.add(job)
    return job


def create_invite_code_mail_job(
    db: Session,
    *,
    recipient: str,
    code: str,
    ticket_no: str,
    event: EventConfig,
    nonce: str,
) -> MailJob:
    settings = get_settings()
    payload = {
        "code": code,
        "ticket_no": ticket_no,
        "ttl_minutes": settings.email_code_ttl_seconds // 60,
        "event_title": event.title,
    }
    now = utcnow()
    job = MailJob(
        user_id=None,
        recipient=recipient,
        kind="INVITE_EMAIL_CODE",
        credential_version=None,
        dedupe_key=f"invite_code:{nonce}",
        subject=f"【{event.title}】接收转票邮箱验证码",
        encrypted_payload=encrypt_mail_payload(payload),
        state="QUEUED",
        attempts=0,
        max_attempts=2,
        next_run_at=now,
    )
    db.add(job)
    return job


def queue_draft_mail_jobs(db: Session, *, admin: Admin, confirm: bool) -> dict[str, Any]:
    if not confirm:
        raise bad_input("请勾选确认后再启动批量凭证邮件发送")

    now = utcnow()
    stmt = (
        update(MailJob)
        .where(MailJob.state == "DRAFT")
        .values(state="QUEUED", next_run_at=now, updated_at=now)
        .returning(MailJob.id)
    )
    queued_ids = list(db.execute(stmt).scalars().all())
    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="MAIL_BATCH_QUEUED",
        entity_type="mail_job",
        metadata={"queued_count": len(queued_ids)},
    )
    db.commit()
    return {"queued_count": len(queued_ids)}


def retry_failed_mail_jobs(
    db: Session,
    *,
    admin: Admin,
    job_ids: list[uuid.UUID],
    retry_all_failed: bool,
) -> dict[str, Any]:
    if not job_ids and not retry_all_failed:
        raise bad_input("请指定要重试的失败邮件任务或选择全部失败任务重试")

    now = utcnow()
    conditions = [MailJob.state.in_(["FAILED", "RETRY_WAIT"])]
    if not retry_all_failed:
        conditions.append(MailJob.id.in_(job_ids))

    candidates = list(db.execute(select(MailJob).where(*conditions).with_for_update()).scalars().all())
    retried = 0
    skipped_scrubbed = 0
    for job in candidates:
        if not job.encrypted_payload:
            skipped_scrubbed += 1
            continue
        # 若该用户的凭证版本已经更新，不允许重发旧版本凭证邮件
        if job.user_id and job.credential_version is not None:
            user = db.get(User, job.user_id)
            if user and user.credential_version != job.credential_version:
                skipped_scrubbed += 1
                continue
        job.state = "QUEUED"
        job.attempts = 0
        job.next_run_at = now
        job.lease_until = None
        retried += 1

    if retried == 0 and skipped_scrubbed > 0:
        raise conflict(
            "所选任务原凭证已失效或密文已清理，请前往用户管理显式重置凭证后重新发送",
            code="MAIL_PAYLOAD_EXPIRED",
        )

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="MAIL_JOBS_RETRIED",
        entity_type="mail_job",
        metadata={"retried_count": retried, "skipped_count": skipped_scrubbed},
    )
    db.commit()
    return {"retried_count": retried, "skipped_count": skipped_scrubbed}


def get_mail_summary(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(MailJob.state, func.count()).group_by(MailJob.state)
    ).all()
    counts = {state: int(cnt) for state, cnt in rows}
    total = sum(counts.values())
    return {
        "total": total,
        "draft": counts.get("DRAFT", 0),
        "queued": counts.get("QUEUED", 0),
        "sending": counts.get("SENDING", 0),
        "sent": counts.get("SENT", 0),
        "retry_wait": counts.get("RETRY_WAIT", 0),
        "failed": counts.get("FAILED", 0),
    }


def list_mail_jobs(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    state: str | None = None,
    kind: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    stmt = select(MailJob, User).outerjoin(User, MailJob.user_id == User.id)
    count_stmt = select(func.count()).select_from(MailJob).outerjoin(User, MailJob.user_id == User.id)

    filters = []
    if state:
        filters.append(MailJob.state == state.strip().upper())
    if kind:
        filters.append(MailJob.kind == kind.strip().upper())
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        filters.append(
            or_(
                MailJob.recipient.ilike(kw),
                User.name.ilike(kw),
                User.student_id.ilike(kw),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.execute(count_stmt).scalar_one() or 0)
    rows = db.execute(
        stmt.order_by(MailJob.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = []
    for job, user in rows:
        items.append(
            {
                "id": str(job.id),
                "user_id": str(job.user_id) if job.user_id else None,
                "user_name": user.name if user else None,
                "student_id": user.student_id if user else None,
                "recipient": job.recipient,
                "recipient_masked": mask_email(job.recipient),
                "kind": job.kind,
                "credential_version": job.credential_version,
                "state": job.state,
                "attempts": job.attempts,
                "max_attempts": job.max_attempts,
                "last_error": job.last_error,
                "message_id": job.message_id,
                "sent_at": format_iso_shanghai(job.sent_at),
                "next_run_at": format_iso_shanghai(job.next_run_at),
                "created_at": format_iso_shanghai(job.created_at),
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": get_mail_summary(db),
        "provider": get_settings().mail_provider,
    }


def claim_due_mail_jobs(db: Session, *, batch_size: int = 10) -> list[uuid.UUID]:
    """领取待发送或租约超时的邮件任务，支持多实例安全并发跳过锁定行。"""
    now = utcnow()
    lease_deadline = now + timedelta(seconds=90)

    # 先回收崩溃超时的 SENDING 任务，并清理超过 10 分钟确认窗口的已发送密文
    scrub_cutoff = now - timedelta(minutes=10)
    db.execute(
        update(MailJob)
        .where(
            MailJob.state == "SENT",
            MailJob.encrypted_payload.is_not(None),
            MailJob.sent_at <= scrub_cutoff,
        )
        .values(encrypted_payload=None, payload_scrubbed_at=now, updated_at=now)
    )

    stmt = (
        select(MailJob)
        .where(
            or_(
                (
                    MailJob.state.in_(["QUEUED", "RETRY_WAIT"])
                    & (MailJob.next_run_at.is_(None) | (MailJob.next_run_at <= now))
                ),
                (MailJob.state == "SENDING") & (MailJob.lease_until <= now),
            )
        )
        .order_by(
            # 实时交互验证码优先于大批量初始通知
            (MailJob.kind == "INVITE_EMAIL_CODE").desc(),
            MailJob.next_run_at.asc().nullsfirst(),
            MailJob.created_at.asc(),
        )
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )
    jobs = list(db.execute(stmt).scalars().all())
    claimed: list[uuid.UUID] = []
    for job in jobs:
        job.state = "SENDING"
        job.lease_until = lease_deadline
        claimed.append(job.id)
    db.commit()
    return claimed


def process_single_mail_job(
    db: Session,
    job_id: uuid.UUID,
    *,
    sender: MailSender | None = None,
) -> str:
    """处理单条已领取邮件任务，返回最终状态。"""
    mail_sender = sender or build_mail_sender()
    job = db.execute(
        select(MailJob)
        .where(MailJob.id == job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if job is None or job.state == "SENT":
        return "SKIPPED"

    # 若关联学生凭证已升级版本，直接标记过期跳过，防止旧凭证重发混淆
    if job.user_id and job.credential_version is not None:
        user = db.get(User, job.user_id)
        if user and user.credential_version != job.credential_version:
            job.state = "FAILED"
            job.encrypted_payload = None
            job.payload_scrubbed_at = utcnow()
            job.last_error = "该任务关联的旧版本登录凭证已被新凭证替代，自动停止发送"
            job.lease_until = None
            db.commit()
            return "FAILED"

    if not job.encrypted_payload:
        job.state = "FAILED"
        job.last_error = "待发邮件载荷为空或已被清理"
        job.lease_until = None
        db.commit()
        return "FAILED"

    job.attempts += 1
    now = utcnow()
    try:
        payload = decrypt_mail_payload(job.encrypted_payload)
        text_body, html_body = render_mail_content(job.kind, payload)
        result = mail_sender.send(
            job_id=str(job.id),
            recipient=job.recipient,
            subject=job.subject,
            text_body=text_body,
            html_body=html_body,
            kind=job.kind,
        )
        job.state = "SENT"
        job.sent_at = now
        job.message_id = result.message_id
        job.last_error = None
        job.lease_until = None
        # 一次性验证码发送成功后立即擦除密文
        if job.kind == "INVITE_EMAIL_CODE":
            job.encrypted_payload = None
            job.payload_scrubbed_at = now
        db.commit()
        return "SENT"
    except MailDeliveryError as exc:
        safe_err = sanitize_log_text(str(exc))
        job.last_error = safe_err
        job.lease_until = None
        if exc.permanent or job.attempts >= job.max_attempts:
            job.state = "FAILED"
        else:
            backoff_seconds = min(300, 15 * (2 ** (job.attempts - 1)))
            job.state = "RETRY_WAIT"
            job.next_run_at = now + timedelta(seconds=backoff_seconds)
        db.commit()
        return job.state
    except Exception as exc:
        job.last_error = sanitize_log_text(f"发信处理异常: {type(exc).__name__}")
        job.lease_until = None
        if job.attempts >= job.max_attempts:
            job.state = "FAILED"
        else:
            job.state = "RETRY_WAIT"
            job.next_run_at = now + timedelta(seconds=30)
        db.commit()
        return job.state
