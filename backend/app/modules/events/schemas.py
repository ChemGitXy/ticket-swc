from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class TemplateConfigSchema(BaseModel):
    # 0. 二维码开放策略
    qr_display_mode: Literal["after_transfer_deadline", "always", "hidden"] = (
        "after_transfer_deadline"
    )

    # 1. 画布、主视觉与外框
    layout_mode: Literal["poster_with_stub", "full_overlay"] = "poster_with_stub"
    canvas_width: int = Field(default=1080, ge=600, le=3000)
    canvas_height: int = Field(default=1620, ge=600, le=4000)
    poster_height: int = Field(default=604, ge=200, le=2400)
    paper_bg_color: str = Field(default="#FAF3E6", pattern=HEX_COLOR_PATTERN)
    show_outer_frame: bool = True
    frame_margin: int = Field(default=28, ge=0, le=160)
    frame_color: str = Field(default="#DEC398", pattern=HEX_COLOR_PATTERN)

    # 2. 上半区：徽标、标题、主题、时间与地点文案及间距
    info_x: int = Field(default=76, ge=16, le=1200)
    info_y_offset: int = Field(default=56, ge=12, le=800)

    show_badge: bool = True
    badge_text: str = Field(default="晚会电子入场券", max_length=32)
    badge_bg_color: str = Field(default="#C82814", pattern=HEX_COLOR_PATTERN)
    badge_text_color: str = Field(default="#FFF8EE", pattern=HEX_COLOR_PATTERN)
    badge_font_size: int = Field(default=22, ge=14, le=60)
    badge_bottom_gap: int = Field(default=60, ge=24, le=200)

    title_override: str = Field(default="", max_length=128)
    title_font_size: int = Field(default=40, ge=20, le=96)
    title_color: str = Field(default="#261714", pattern=HEX_COLOR_PATTERN)
    title_line_gap: int = Field(default=10, ge=2, le=60)

    show_theme_line: bool = True
    theme_prefix: str = Field(default="主题｜", max_length=24)
    theme_override: str = Field(default="", max_length=128)
    theme_font_size: int = Field(default=28, ge=16, le=72)
    theme_color: str = Field(default="#B53218", pattern=HEX_COLOR_PATTERN)
    theme_bottom_gap: int = Field(default=52, ge=20, le=180)

    show_starts_at: bool = True
    starts_prefix: str = Field(default="时间｜", max_length=24)
    starts_override: str = Field(default="", max_length=128)
    show_venue: bool = True
    venue_prefix: str = Field(default="地点｜", max_length=24)
    venue_override: str = Field(default="", max_length=200)
    meta_font_size: int = Field(default=25, ge=14, le=64)
    meta_color: str = Field(default="#5C463C", pattern=HEX_COLOR_PATTERN)
    meta_line_gap: int = Field(default=40, ge=18, le=140)

    # 3. 撕票虚线与齿孔
    show_perforation: bool = True
    perforation_y: int = Field(default=988, ge=260, le=3600)
    perforation_color: str = Field(default="#D5B88B", pattern=HEX_COLOR_PATTERN)

    # 4. 下半区：抽奖票号及上方标签
    show_ticket_label: bool = True
    ticket_label_text: str = Field(default="票号 / 现场抽奖号码", max_length=48)
    ticket_label_font_size: int = Field(default=24, ge=14, le=64)
    ticket_label_color: str = Field(default="#8A6552", pattern=HEX_COLOR_PATTERN)
    ticket_label_offset_y: int = Field(default=44, ge=16, le=160)

    ticket_no_prefix: str = Field(default="NO.", max_length=16)
    ticket_no_x: int = Field(default=84, ge=0, le=2800)
    ticket_no_y: int = Field(default=1150, ge=0, le=3800)
    ticket_no_font_size: int = Field(default=84, ge=20, le=200)
    ticket_no_color: str = Field(default="#C82814", pattern=HEX_COLOR_PATTERN)

    # 5. 持票人脱敏信息与底部提示语
    show_holder_info: bool = True
    holder_prefix: str = Field(default="持票人：", max_length=24)
    holder_x: int = Field(default=84, ge=0, le=2800)
    holder_y: int = Field(default=1308, ge=0, le=3800)
    holder_font_size: int = Field(default=30, ge=14, le=96)
    holder_color: str = Field(default="#4A352D", pattern=HEX_COLOR_PATTERN)

    show_security_tip: bool = True
    security_tip_text: str = Field(
        default="凭此二维码核验入场 · 含个人信息请勿公开传播",
        max_length=80,
    )
    security_tip_font_size: int = Field(default=22, ge=12, le=60)
    security_tip_color: str = Field(default="#8C7265", pattern=HEX_COLOR_PATTERN)
    security_tip_gap: int = Field(default=18, ge=4, le=120)

    # 6. 检票二维码及说明文字
    qr_x: int = Field(default=676, ge=0, le=2800)
    qr_y: int = Field(default=1044, ge=0, le=3800)
    qr_size: int = Field(default=320, ge=140, le=900)
    qr_pad: int = Field(default=12, ge=4, le=60)
    show_qr_caption: bool = True
    qr_caption_text: str = Field(default="检票扫码区", max_length=32)
    qr_caption_font_size: int = Field(default=22, ge=12, le=56)
    qr_caption_color: str = Field(default="#6E564C", pattern=HEX_COLOR_PATTERN)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TemplateConfigSchema":
        if self.qr_x + self.qr_size > self.canvas_width:
            raise ValueError("二维码横坐标加尺寸超出画布宽度")
        if self.qr_y + self.qr_size > self.canvas_height:
            raise ValueError("二维码纵坐标加尺寸超出画布高度")
        if self.ticket_no_x >= self.canvas_width or self.ticket_no_y >= self.canvas_height:
            raise ValueError("票号坐标超出画布范围")
        return self


class TemplatePreviewRenderRequest(BaseModel):
    template_config: TemplateConfigSchema
    sample_name: str = Field(default="张三", min_length=1, max_length=32)
    sample_student_id: str = Field(default="20230001", min_length=1, max_length=32)
    sample_ticket_no: str = Field(default="0086", min_length=1, max_length=16)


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
    qr_display_mode: Literal["after_transfer_deadline", "always", "hidden"] | None = None
    checkin_enabled: bool | None = None
    checkin_passcode: str | None = Field(default=None, min_length=4, max_length=64)
    reason: str | None = Field(default=None, max_length=255)
