from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.response import ok
from app.core.security import mask_email
from app.db.models import Admin, User
from app.db.session import get_db
from app.modules.auth import service
from app.modules.auth.dependencies import (
    get_current_admin_with_csrf,
    get_current_user_with_csrf,
    verify_same_origin,
)
from app.modules.auth.schemas import AdminLoginRequest, StudentLoginRequest

router = APIRouter()
admin_auth_router = APIRouter()


@router.post("/login", dependencies=[Depends(verify_same_origin)])
def student_login(
    body: StudentLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    data = service.login_student(
        db,
        name=body.name,
        student_id=body.student_id,
        credential=body.credential,
        client_ip=service.get_client_ip(request),
        response=response,
    )
    return ok(data)


@router.get("/me")
def student_me(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    user, session_data = service.resolve_user_session(db, request, require_csrf=False)
    return ok(
        {
            "id": str(user.id),
            "name": user.name,
            "student_id": user.student_id,
            "email_masked": mask_email(user.email),
            "role": "USER",
            "csrf_token": session_data["csrf_token"],
        }
    )


@router.post("/logout")
def student_logout(
    request: Request,
    response: Response,
    _user: User = Depends(get_current_user_with_csrf),
) -> dict:
    service.logout_student(request, response)
    return ok({"logged_out": True})


@admin_auth_router.post("/login", dependencies=[Depends(verify_same_origin)])
def admin_login(
    body: AdminLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    data = service.login_admin(
        db,
        username=body.username,
        password=body.password,
        client_ip=service.get_client_ip(request),
        response=response,
    )
    return ok(data)


@admin_auth_router.get("/me")
def admin_me(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    admin, session_data = service.resolve_admin_session(db, request, require_csrf=False)
    return ok(
        {
            "id": str(admin.id),
            "username": admin.username,
            "role": "ADMIN",
            "csrf_token": session_data["csrf_token"],
        }
    )


@admin_auth_router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
    _admin: Admin = Depends(get_current_admin_with_csrf),
) -> dict:
    service.logout_admin(request, response)
    return ok({"logged_out": True})
