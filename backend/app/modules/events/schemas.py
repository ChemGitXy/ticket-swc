from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class TemplateConfigSchema(BaseModel):
    layout_mode: Literal["poster_with_stub", "full_overlay"] = "poster_with_stub"
    canvas_width: int = Field(default=1080, ge=600, le=3000)
    canvas_height: int = Field(default=1620, ge=600, le=4000)
    poster_height: int = Field(default=604, ge=200, le=2400)
    ticket_no_x: int = Field(default=84, ge=0, le=2800)
    ticket_no_y: int = Field(default=1150, ge=0, le=3800)
    ticket_no_font_size: int = Field(default=84, ge=20, le=200)
    ticket_no_color: str = Field(default="#C82814", pattern=r"^#[0-9A-Fa-f]{6}$")
    qr_x: int = Field(default=676, ge=0, le=2800)
    qr_y: int = Field(default=1044, ge=0, le=3800)
    qr_size: int = Field(default=320, ge=140, le=900)
    show_holder_info: bool = True
    holder_x: int = Field(default=84, ge=0, le=2800)
    holder_y: int = Field(default=1308, ge=0, le=3800)
    holder_font_size: int = Field(default=30, ge=14, le=96)
    holder_color: str = Field(default="#4A352D", pattern=r"^#[0-9A-Fa-f]{6}$")

    @model_validator(mode="after")
    def validate_bounds(self) -> "TemplateConfigSchema":
        if self.qr_x + self.qr_size > self.canvas_width:
            raise ValueError("二维码横坐标加尺寸超出画布宽度")
        if self.qr_y + self.qr_size > self.canvas_height:
            raise ValueError("二维码纵坐标加尺寸超出画布高度")
        if self.ticket_no_x >= self.canvas_width or self.ticket_no_y >= self.canvas_height:
            raise ValueError("票号坐标超出画布范围")
        return self


class EventUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=128)
    theme: str | None = Field(default=None, min_length=1, max_length=128)
    venue: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    contact_info: str | None = Field(default=None, max_length=255)
    starts_at: datetime | None = None
    transfer_deadline: datetime | None = None
    ticket_min: int | None = Field(default=None, ge=1, le=999999)
    ticket_max: int | None = Field(default=None, ge=1, le=999999)
    ticket_width: int | None = Field(default=None, ge=1, le=12)
    reason: str | None = Field(default=None, max_length=255)
