from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.models import Admin
from app.db.session import get_db
from app.modules.admin import service
from app.modules.admin.schemas import (
    BatchCheckinRequest,
    ManualIssueTicketsRequest,
    ResetCredentialRequest,
    RevokeTicketRequest,
    UndoCheckinRequest,
)
from app.modules.auth.dependencies import get_current_admin, get_current_admin_with_csrf

router = APIRouter()


@router.get("/dashboard")
def admin_dashboard(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.get_dashboard_stats(db))


@router.get("/users")
def admin_list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.list_users(db, page=page, page_size=page_size, keyword=keyword))


@router.post("/users/{user_id}/reset-credential")
def admin_reset_credential(
    user_id: uuid.UUID,
    body: ResetCredentialRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.reset_user_credential(
            db,
            admin=admin,
            user_id=user_id,
            reason=body.reason,
            confirm=body.confirm,
            new_email=str(body.email) if body.email else None,
        )
    )


@router.get("/tickets")
def admin_list_tickets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    transferred_only: bool = Query(default=False),
    checked_in: bool | None = Query(default=None),
    checkin_source: str | None = Query(default=None),
    valid_only: bool = Query(default=False),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.list_admin_tickets(
            db,
            page=page,
            page_size=page_size,
            status=status,
            keyword=keyword,
            transferred_only=transferred_only,
            checked_in=checked_in,
            checkin_source=checkin_source,
            valid_only=valid_only,
        )
    )


@router.post("/tickets/batch-checkin")
def admin_batch_checkin(
    body: BatchCheckinRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.batch_admin_checkin(
            db,
            admin=admin,
            ticket_ids=body.ticket_ids,
        )
    )


@router.post("/tickets/manual-issue")
def admin_manual_issue_tickets(
    body: ManualIssueTicketsRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.manual_issue_tickets(
            db,
            admin=admin,
            name=body.name,
            student_id=body.student_id,
            email=str(body.email),
            count=body.count,
            send_mail=body.send_mail,
            reason=body.reason,
        )
    )


@router.post("/tickets/{ticket_id}/revoke")
def admin_revoke_ticket(
    ticket_id: uuid.UUID,
    body: RevokeTicketRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.revoke_ticket(
            db,
            admin=admin,
            ticket_id=ticket_id,
            reason=body.reason,
            confirm=body.confirm,
        )
    )


@router.post("/tickets/{ticket_id}/undo-checkin")
def admin_undo_ticket_checkin(
    ticket_id: uuid.UUID,
    body: UndoCheckinRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.undo_ticket_checkin(
            db,
            admin=admin,
            ticket_id=ticket_id,
            reason=body.reason,
            confirm=body.confirm,
        )
    )


@router.get("/transfers")
def admin_list_transfers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    state: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.list_admin_transfers(
            db,
            page=page,
            page_size=page_size,
            state=state,
            keyword=keyword,
        )
    )


@router.get("/export/tickets")
def admin_export_tickets(
    checked_in_only: bool = Query(default=False),
    include_checkin: bool = Query(default=False),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Response:
    xlsx_bytes, _filename, headers = service.export_valid_tickets_excel(
        db,
        admin=admin,
        checked_in_only=checked_in_only,
        include_checkin=include_checkin,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@router.get("/audit")
def admin_list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    action: str | None = Query(default=None),
    actor_type: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.list_audit_logs(
            db,
            page=page,
            page_size=page_size,
            action=action,
            actor_type=actor_type,
        )
    )
