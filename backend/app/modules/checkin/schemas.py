from __future__ import annotations

from pydantic import BaseModel, Field


class CheckinLoginRequest(BaseModel):
    passcode: str = Field(..., min_length=4, max_length=64)
    operator_name: str = Field(..., min_length=1, max_length=32)


class CheckinVerifyRequest(BaseModel):
    payload: str | None = Field(default=None, max_length=512)
    student_id: str | None = Field(default=None, max_length=32)
    ticket_no: str | None = Field(default=None, max_length=32)
    request_id: str = Field(..., min_length=8, max_length=64)
