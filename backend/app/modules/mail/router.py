from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.models import Admin
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_admin, get_current_admin_with_csrf
from app.modules.mail import service
from app.modules.mail.schemas import MailRetryRequest, MailSendConfirmRequest

admin_mail_router = APIRouter()


@admin_mail_router.get("/jobs")
def admin_list_mail_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    state: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.list_mail_jobs(
            db,
            page=page,
            page_size=page_size,
            state=state,
            kind=kind,
            keyword=keyword,
        )
    )


@admin_mail_router.post("/send")
def admin_confirm_send_mail(
    body: MailSendConfirmRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.queue_draft_mail_jobs(db, admin=admin, confirm=body.confirm))


@admin_mail_router.post("/retry")
def admin_retry_mail(
    body: MailRetryRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.retry_failed_mail_jobs(
            db,
            admin=admin,
            job_ids=body.job_ids,
            retry_all_failed=body.retry_all_failed,
        )
    )
