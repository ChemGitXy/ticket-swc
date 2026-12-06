from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.exceptions import not_found
from app.core.response import ok
from app.db.models import Admin
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_admin, get_current_admin_with_csrf
from app.modules.events import service
from app.modules.events.schemas import EventUpdateRequest

public_router = APIRouter()
admin_event_router = APIRouter()


@public_router.get("/event")
def get_public_event(db: Session = Depends(get_db)) -> dict:
    event = service.ensure_event_config(db)
    return ok(service.serialize_public_event(event))


@public_router.get("/event/banner")
def get_event_banner(db: Session = Depends(get_db)) -> FileResponse:
    event = service.ensure_event_config(db)
    bg_file = service.resolve_background_file(event)
    if bg_file is None or not bg_file.is_file():
        raise not_found("当前尚未配置主视觉图片")
    media_type = "image/png" if bg_file.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(
        path=bg_file,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=3600"},
    )


@admin_event_router.get("/event")
def admin_get_event(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    event = service.ensure_event_config(db)
    return ok(service.serialize_admin_event(db, event))


@admin_event_router.patch("/event")
def admin_patch_event(
    req: EventUpdateRequest,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    data = service.update_event_config(db, admin=admin, req=req)
    return ok(data)


@admin_event_router.post("/template")
async def admin_update_template(
    template_config: str | None = Form(default=None),
    background: UploadFile | None = File(default=None),
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    data = await service.update_template_and_background(
        db,
        admin=admin,
        template_config_raw=template_config,
        background_file=background,
    )
    return ok(data)
