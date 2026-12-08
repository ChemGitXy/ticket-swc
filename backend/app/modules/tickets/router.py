from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.models import Admin, User
from app.db.session import get_db
from app.modules.auth.dependencies import (
    get_current_admin,
    get_current_admin_with_csrf,
    get_current_user,
)
from app.modules.auth.service import get_client_ip
from app.modules.events.schemas import TemplatePreviewRenderRequest
from app.modules.tickets import service

router = APIRouter()
admin_template_preview_router = APIRouter()


@router.get("")
def get_my_tickets(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.list_user_tickets(db, user=user))


@router.get("/{ticket_id}")
def get_ticket_detail(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.get_user_ticket_detail(db, user=user, ticket_id=ticket_id))


@router.get("/{ticket_id}/image")
def get_ticket_image(
    ticket_id: uuid.UUID,
    request: Request,
    download: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    png_bytes, filename = service.get_user_ticket_image_bytes(
        db,
        user=user,
        ticket_id=ticket_id,
        client_ip=get_client_ip(request),
    )
    disposition = (
        f'attachment; filename="{filename}"' if download else f'inline; filename="{filename}"'
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": disposition,
            "Cache-Control": "no-store, no-cache, must-revalidate, private",
            "Pragma": "no-cache",
        },
    )


@router.get("/{ticket_id}/qr")
def get_ticket_qr(
    ticket_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    png_bytes = service.get_user_ticket_qr_bytes(
        db,
        user=user,
        ticket_id=ticket_id,
        client_ip=get_client_ip(request),
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, private",
            "Pragma": "no-cache",
        },
    )


@admin_template_preview_router.get("/template/preview")
def admin_preview_template(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Response:
    png_bytes = service.get_admin_template_preview_bytes(db)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@admin_template_preview_router.post("/template/preview-render")
def admin_render_draft_preview(
    body: TemplatePreviewRenderRequest,
    _admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> Response:
    png_bytes = service.render_admin_draft_preview_bytes(db, body)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )
