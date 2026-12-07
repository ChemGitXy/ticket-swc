from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field


class ResetCredentialRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    confirm: bool = Field(...)
    email: EmailStr | None = Field(default=None)


class RevokeTicketRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    confirm: bool = Field(...)


class UndoCheckinRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    confirm: bool = Field(...)


class BatchCheckinRequest(BaseModel):
    ticket_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)


class ManualIssueTicketsRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    student_id: str = Field(..., min_length=1, max_length=32)
    email: EmailStr = Field(...)
    count: int = Field(..., ge=1, le=50)
    send_mail: bool = Field(default=True)
    reason: str = Field(default="管理员手动分配余票", min_length=2, max_length=255)
