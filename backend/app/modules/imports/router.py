from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.models import Admin
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_admin, get_current_admin_with_csrf
from app.modules.imports import service

admin_imports_router = APIRouter()


@admin_imports_router.get("/template")
def download_import_template(_admin: Admin = Depends(get_current_admin)) -> Response:
    content = service.build_import_template_bytes()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''%E6%8A%A2%E7%A5%A8%E5%90%8D%E5%8D%95%E5%AF%BC%E5%85%A5%E6%A8%A1%E6%9D%BF.xlsx",
            "Cache-Control": "no-store",
        },
    )


@admin_imports_router.get("")
def list_batches(
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok({"items": service.list_import_batches(db)})


@admin_imports_router.post("")
async def upload_excel_batch(
    file: UploadFile = File(...),
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    data = await service.upload_and_validate_excel(db, admin=admin, file=file)
    return ok(data)


@admin_imports_router.get("/{batch_id}")
def get_batch_preview(
    batch_id: uuid.UUID,
    only_errors: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
    _admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.get_import_batch_detail(
            db,
            batch_id,
            only_errors=only_errors,
            page=page,
            page_size=page_size,
        )
    )


@admin_imports_router.post("/{batch_id}/commit")
def commit_batch(
    batch_id: uuid.UUID,
    admin: Admin = Depends(get_current_admin_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.commit_import_batch(db, admin=admin, batch_id=batch_id))
