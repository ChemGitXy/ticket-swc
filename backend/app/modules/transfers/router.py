from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.models import User
from app.db.session import get_db
from app.modules.auth.dependencies import (
    get_current_user,
    get_current_user_with_csrf,
    get_optional_user,
    verify_same_origin,
)
from app.modules.auth.service import get_client_ip
from app.modules.transfers import service
from app.modules.transfers.schemas import (
    CreateTransferRequest,
    InviteActionRequest,
    InviteEmailCodeRequest,
    InviteResolveRequest,
    InviteVerifyEmailRequest,
)

ticket_transfer_router = APIRouter()
transfers_router = APIRouter()
invites_router = APIRouter()


@ticket_transfer_router.post("/{ticket_id}/transfers")
def initiate_ticket_transfer(
    ticket_id: uuid.UUID,
    body: CreateTransferRequest,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.create_transfer(
            db,
            sender=user,
            ticket_id=ticket_id,
            target_name=body.target_name,
            target_student_id=body.target_student_id,
        )
    )


@transfers_router.get("")
def get_my_transfers(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.list_user_transfers(db, user=user))


@transfers_router.post("/{transfer_id}/cancel")
def cancel_my_transfer(
    transfer_id: uuid.UUID,
    user: User = Depends(get_current_user_with_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return ok(service.cancel_transfer(db, sender=user, transfer_id=transfer_id))


@invites_router.post("/resolve", dependencies=[Depends(verify_same_origin)])
def resolve_invite_token(
    body: InviteResolveRequest,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.resolve_invite(
            db,
            raw_token=body.token,
            request=request,
            current_user=current_user,
            client_ip=get_client_ip(request),
        )
    )


@invites_router.post("/email-code", dependencies=[Depends(verify_same_origin)])
def send_invite_code(
    body: InviteEmailCodeRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.send_invite_email_code(
            db,
            raw_token=body.token,
            email=str(body.email),
            client_ip=get_client_ip(request),
        )
    )


@invites_router.post("/verify-email", dependencies=[Depends(verify_same_origin)])
def verify_invite_code(
    body: InviteVerifyEmailRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.verify_invite_email_code(
            db,
            raw_token=body.token,
            email=str(body.email),
            code=body.code,
            client_ip=get_client_ip(request),
            response=response,
        )
    )


@invites_router.post("/accept", dependencies=[Depends(verify_same_origin)])
def accept_invite_token(
    body: InviteActionRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.accept_invite(
            db,
            raw_token=body.token,
            request=request,
            response=response,
        )
    )


@invites_router.post("/reject", dependencies=[Depends(verify_same_origin)])
def reject_invite_token(
    body: InviteActionRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        service.reject_invite(
            db,
            raw_token=body.token,
            request=request,
            response=response,
        )
    )
