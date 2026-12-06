from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class ResetCredentialRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    confirm: bool = Field(...)
    email: EmailStr | None = Field(default=None)


class RevokeTicketRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    confirm: bool = Field(...)
