from __future__ import annotations

from pydantic import BaseModel, Field


class StudentLoginRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    student_id: str = Field(..., min_length=1, max_length=32)
    credential: str = Field(..., min_length=4, max_length=128)


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class UserMeResponse(BaseModel):
    id: str
    name: str
    student_id: str
    email_masked: str
    role: str = "USER"
    csrf_token: str


class AdminMeResponse(BaseModel):
    id: str
    username: str
    role: str = "ADMIN"
    csrf_token: str
