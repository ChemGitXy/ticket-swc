from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.modules.auth.dependencies import verify_same_origin
from app.modules.auth.service import get_client_ip
from app.modules.checkin import service
from app.modules.checkin.schemas import CheckinLoginRequest, CheckinVerifyRequest
from app.modules.events.service import ensure_event_config

router = APIRouter()


@router.get("/me")
def checkin_me(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    event = ensure_event_config(db)
    actor = service.resolve_checkin_actor(request, db)
    if actor is None:
        return ok(
            {
                "authenticated": False,
                "event_title": event.title,
                "checkin_enabled": event.checkin_enabled,
                "passcode_configured": bool(event.checkin_passcode_hash),
            }
        )
    return ok(
        {
            "authenticated": True,
            "role": actor["role"],
            "operator_name": actor["operator_name"],
            "csrf_token": actor["csrf_token"],
            "event_title": event.title,
            "checkin_enabled": event.checkin_enabled,
            "stats": service.get_checkin_stats(db, event),
            "recent_logs": service.get_recent_checkin_logs(db, event),
        }
    )


@router.post("/login")
def checkin_login(
    body: CheckinLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    verify_same_origin(request)
    data = service.login_checkin_staff(
        db,
        passcode=body.passcode,
        operator_name=body.operator_name,
        client_ip=get_client_ip(request),
        response=response,
    )
    return ok(data)


@router.post("/logout")
def checkin_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    service.require_checkin_actor_with_csrf(request, db)
    service.logout_checkin_staff(request, response)
    return ok({"logged_out": True})


@router.post("/verify")
def checkin_verify(
    body: CheckinVerifyRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    actor = service.require_checkin_actor_with_csrf(request, db)
    return ok(
        service.verify_ticket_checkin(
            db,
            operator_name=actor["operator_name"],
            actor_type=actor["actor_type"],
            actor_id=actor["actor_id"],
            payload=body.payload,
            student_id=body.student_id,
            ticket_no=body.ticket_no,
            request_id=body.request_id,
        )
    )
