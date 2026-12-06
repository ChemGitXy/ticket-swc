from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class MailSendConfirmRequest(BaseModel):
    confirm: bool = Field(..., description="管理员显式确认批量发送")


class MailRetryRequest(BaseModel):
    job_ids: list[uuid.UUID] = Field(default_factory=list)
    retry_all_failed: bool = False
