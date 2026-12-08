from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import conflict, not_found
from app.core.redis_client import enforce_rate_limit
from app.core.security import mask_name, mask_student_id
from app.db.base import utcnow
from app.db.models import EventConfig, Ticket, Transfer, User
from app.modules.events.schemas import TemplatePreviewRenderRequest
from app.modules.events.service import (
    ensure_event_config,
    format_iso_shanghai,
    is_ticket_qr_available,
    serialize_public_event,
)
from app.modules.tickets.renderer import (
    get_or_render_ticket_png,
    render_standalone_qr_png_bytes,
    render_ticket_png_bytes,
)


def settle_expired_transfers_for_event(db: Session, event: EventConfig) -> int:
    """即时结清已超时或已过全局转票截止时间的待处理转票请求，恢复原持票人正常状态。"""
    now = utcnow()
    if now >= event.transfer_deadline:
        exp_cond = Transfer.state == "PENDING"
        reason_text = "已到达全局转票截止时间，系统自动结清未完成转让"
    else:
        exp_cond = (Transfer.state == "PENDING") & (Transfer.expires_at <= now)
        reason_text = "转票邀请超过24小时未确认，已自动过期"

    expired_transfers = list(
        db.execute(select(Transfer).where(exp_cond).with_for_update(skip_locked=True))
        .scalars()
        .all()
    )
    if not expired_transfers:
        return 0

    ticket_ids = [t.ticket_id for t in expired_transfers]
    tickets = {
        tk.id: tk
        for tk in db.execute(
            select(Ticket).where(Ticket.id.in_(ticket_ids)).with_for_update()
        )
        .scalars()
        .all()
    }

    for tr in expired_transfers:
        tr.state = "EXPIRED"
        tr.finished_at = now
        tr.reason = reason_text
        tk = tickets.get(tr.ticket_id)
        if tk and tk.status == "PENDING_TRANSFER":
            tk.status = "ACTIVE"

    db.commit()
    return len(expired_transfers)


def list_user_tickets(db: Session, *, user: User) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    tickets = list(
        db.execute(
            select(Ticket)
            .where(Ticket.owner_id == user.id)
            .order_by(Ticket.ticket_no.asc())
        )
        .scalars()
        .all()
    )

    pending_ticket_ids = [t.id for t in tickets if t.status == "PENDING_TRANSFER"]
    pending_map: dict[uuid.UUID, Transfer] = {}
    if pending_ticket_ids:
        pending_rows = (
            db.execute(
                select(Transfer).where(
                    Transfer.ticket_id.in_(pending_ticket_ids),
                    Transfer.state == "PENDING",
                )
            )
            .scalars()
            .all()
        )
        pending_map = {tr.ticket_id: tr for tr in pending_rows}

    now = utcnow()
    items: list[dict[str, Any]] = []
    for t in tickets:
        pending_tr = pending_map.get(t.id)
        items.append(
            {
                "id": str(t.id),
                "ticket_no": t.ticket_no,
                "status": t.status,
                "checked_in": t.checked_in,
                "checked_in_at": format_iso_shanghai(t.checked_in_at),
                "revision": t.revision,
                "can_transfer": (
                    t.status == "ACTIVE" and not t.checked_in and now < event.transfer_deadline
                ),
                "revoke_reason": t.revoke_reason if t.status == "REVOKED" else None,
                "pending_transfer": (
                    {
                        "id": str(pending_tr.id),
                        "target_name": pending_tr.target_name,
                        "target_student_id": pending_tr.target_student_id,
                        "expires_at": format_iso_shanghai(pending_tr.expires_at),
                        "created_at": format_iso_shanghai(pending_tr.created_at),
                    }
                    if pending_tr
                    else None
                ),
            }
        )

    return {
        "event": serialize_public_event(event),
        "items": items,
        "total": len(items),
    }


def get_user_ticket_detail(
    db: Session,
    *,
    user: User,
    ticket_id: uuid.UUID,
) -> dict[str, Any]:
    event = ensure_event_config(db)
    settle_expired_transfers_for_event(db, event)

    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.owner_id != user.id:
        raise not_found("未找到该电子票或该票已不在您的名下")

    pending_tr = None
    if ticket.status == "PENDING_TRANSFER":
        pending_tr = db.execute(
            select(Transfer).where(
                Transfer.ticket_id == ticket.id,
                Transfer.state == "PENDING",
            )
        ).scalar_one_or_none()

    now = utcnow()
    qr_available = is_ticket_qr_available(event, now)
    qr_flag = 1 if qr_available else 0
    chk_flag = 1 if ticket.checked_in else 0
    return {
        "id": str(ticket.id),
        "ticket_no": ticket.ticket_no,
        "status": ticket.status,
        "checked_in": ticket.checked_in,
        "checked_in_at": format_iso_shanghai(ticket.checked_in_at),
        "revision": ticket.revision,
        "owner_name_masked": mask_name(user.name),
        "owner_student_id_masked": mask_student_id(user.student_id),
        "can_transfer": (
            ticket.status == "ACTIVE" and not ticket.checked_in and now < event.transfer_deadline
        ),
        "can_render_image": ticket.status != "REVOKED",
        "is_qr_available": qr_available,
        "image_url": (
            f"/api/v1/tickets/{ticket.id}/image?rev={ticket.revision}&tpl={event.template_version}&qr={qr_flag}&chk={chk_flag}"
            if ticket.status != "REVOKED"
            else None
        ),
        "qr_url": (
            f"/api/v1/tickets/{ticket.id}/qr?rev={ticket.revision}&chk={chk_flag}"
            if ticket.status != "REVOKED" and qr_available
            else None
        ),
        "revoke_reason": ticket.revoke_reason if ticket.status == "REVOKED" else None,
        "pending_transfer": (
            {
                "id": str(pending_tr.id),
                "target_name": pending_tr.target_name,
                "target_student_id": pending_tr.target_student_id,
                "expires_at": format_iso_shanghai(pending_tr.expires_at),
                "created_at": format_iso_shanghai(pending_tr.created_at),
            }
            if pending_tr
            else None
        ),
        "event": serialize_public_event(event),
    }


def get_user_ticket_image_bytes(
    db: Session,
    *,
    user: User,
    ticket_id: uuid.UUID,
    client_ip: str,
) -> tuple[bytes, str]:
    enforce_rate_limit(
        "ticket_image",
        f"{user.id}:{client_ip}",
        limit=60,
        window_seconds=60,
        message="票面图片请求过于频繁，请稍后再试",
    )
    event = ensure_event_config(db)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.owner_id != user.id:
        raise not_found("未找到该电子票或该票已转让给他人")
    if ticket.status == "REVOKED":
        raise conflict("该电子票已被撤销，无法继续查看或使用二维码", code="TICKET_REVOKED")

    show_qr = is_ticket_qr_available(event)
    png_bytes = get_or_render_ticket_png(
        event=event,
        ticket=ticket,
        owner=user,
        show_qr_code=show_qr,
    )
    filename = f"ticket_{ticket.ticket_no}.png"
    return png_bytes, filename


def get_user_ticket_qr_bytes(
    db: Session,
    *,
    user: User,
    ticket_id: uuid.UUID,
    client_ip: str,
) -> bytes:
    enforce_rate_limit(
        "ticket_image",
        f"{user.id}:{client_ip}",
        limit=60,
        window_seconds=60,
        message="二维码请求过于频繁，请稍后再试",
    )
    event = ensure_event_config(db)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.owner_id != user.id:
        raise not_found("未找到该电子票或该票已转让给他人")
    if ticket.status == "REVOKED":
        raise conflict("该电子票已被撤销，无法继续查看或使用二维码", code="TICKET_REVOKED")
    if not is_ticket_qr_available(event):
        raise conflict("入场检票二维码当前暂未开放", code="QR_NOT_AVAILABLE")

    return render_standalone_qr_png_bytes(
        holder_name=user.name,
        holder_student_id=user.student_id,
        ticket_no=ticket.ticket_no,
        size=720,
    )


def get_admin_template_preview_bytes(db: Session) -> bytes:
    event = ensure_event_config(db)
    sample_no = f"{86:0{event.ticket_width}d}"
    return render_ticket_png_bytes(
        event=event,
        holder_name="张三",
        holder_student_id="20230001",
        ticket_no=sample_no,
    )


def render_admin_draft_preview_bytes(
    db: Session,
    req: TemplatePreviewRenderRequest,
) -> bytes:
    event = ensure_event_config(db)
    return render_ticket_png_bytes(
        event=event,
        holder_name=req.sample_name.strip(),
        holder_student_id=req.sample_student_id.strip(),
        ticket_no=req.sample_ticket_no.strip(),
        override_cfg=req.template_config,
    )
