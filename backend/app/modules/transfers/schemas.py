from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class CreateTransferRequest(BaseModel):
    target_name: str = Field(..., min_length=1, max_length=64)
    target_student_id: str = Field(..., min_length=1, max_length=32)


class InviteResolveRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)


class InviteEmailCodeRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
    email: EmailStr


class InviteVerifyEmailRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class InviteActionRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
