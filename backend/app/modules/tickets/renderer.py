from __future__ import annotations

import hashlib
import hmac
import io
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import qrcode
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.core.security import mask_name, mask_student_id
from app.db.models import EventConfig, Ticket, User
from app.modules.events.schemas import TemplateConfigSchema
from app.modules.events.service import resolve_background_file

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

_REGULAR_FONT_CANDIDATES = [
    "/usr/share/fonts/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/wenquanyi/wqy-zenhei/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]

_BOLD_FONT_CANDIDATES = [
    "/usr/share/fonts/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]


@lru_cache(maxsize=128)
def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for path_str in candidates:
        p = Path(path_str)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_qr_payload(name: str, student_id: str, ticket_no: str) -> str:
    """严格生成 UTF-8 编码、英文逗号分隔、无多余字段与换行的检票二维码三元组。"""
    return f"{name},{student_id},{ticket_no}"


def _render_qr_image(qr_text: str, target_size: int) -> Image.Image:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=4,
    )
    qr.add_data(qr_text.encode("utf-8"))
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")
    return qr_img.resize((target_size, target_size), resample=Image.Resampling.NEAREST)


def _draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    x: int,
    y: int,
    max_width: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
    max_lines: int = 2,
    line_gap: int = 10,
) -> int:
    if not text:
        return y
    lines: list[str] = []
    current = ""
    for ch in text:
        trial = current + ch
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = ch
            if len(lines) >= max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)

    cur_y = y
    for line in lines:
        draw.text((x, cur_y), line, font=font, fill=fill)
        bbox = draw.textbbox((0, 0), line, font=font)
        cur_y += (bbox[3] - bbox[1]) + line_gap
    return cur_y


def render_ticket_png_bytes(
    *,
    event: EventConfig,
    holder_name: str,
    holder_student_id: str,
    ticket_no: str,
    override_cfg: TemplateConfigSchema | None = None,
) -> bytes:
    cfg = override_cfg or TemplateConfigSchema(**(event.template_config or {}))
    cw, ch = cfg.canvas_width, cfg.canvas_height
    bg_path = resolve_background_file(event)

    if cfg.layout_mode == "full_overlay" and bg_path is not None:
        with Image.open(bg_path) as bg_src:
            canvas = bg_src.convert("RGB").resize((cw, ch), resample=Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(canvas)
    else:
        # 海报+票根模式：保留横版主视觉完整无遮挡，下部构建可深度微调的纸质入场券票根
        canvas = Image.new("RGB", (cw, ch), cfg.paper_bg_color)
        draw = ImageDraw.Draw(canvas)

        poster_h = min(cfg.poster_height, max(200, ch - 260))
        if bg_path is not None:
            with Image.open(bg_path) as poster_src:
                poster_rgb = poster_src.convert("RGB")
                src_w, src_h = poster_rgb.size
                scale = max(cw / src_w, poster_h / src_h)
                resized_w = max(cw, int(round(src_w * scale)))
                resized_h = max(poster_h, int(round(src_h * scale)))
                poster_scaled = poster_rgb.resize(
                    (resized_w, resized_h), resample=Image.Resampling.LANCZOS
                )
                crop_x = (resized_w - cw) // 2
                crop_y = (resized_h - poster_h) // 2
                poster_cropped = poster_scaled.crop((crop_x, crop_y, crop_x + cw, crop_y + poster_h))
                canvas.paste(poster_cropped, (0, 0))
        else:
            draw.rectangle([(0, 0), (cw, poster_h)], fill="#C82814")
            fallback_font = _load_font(54, bold=True)
            draw.text((72, poster_h // 2 - 36), event.theme, font=fallback_font, fill="#F6E6C2")

        # 顶部主视觉与票面过渡金线
        draw.rectangle([(0, poster_h - 6), (cw, poster_h)], fill="#D99B43")
        draw.rectangle([(0, poster_h), (cw, poster_h + 4)], fill="#C82814")

        # 票面外框装饰细线
        margin = cfg.frame_margin
        if cfg.show_outer_frame and cw - margin * 2 > 100 and ch - poster_h - margin > 80:
            draw.rounded_rectangle(
                [(margin, poster_h + 26), (cw - margin, ch - margin)],
                radius=22,
                outline=cfg.frame_color,
                width=2,
            )

        # 活动核心信息区
        info_x = cfg.info_x
        max_text_w = max(160, cw - info_x * 2)
        cur_y = poster_h + cfg.info_y_offset

        if cfg.show_badge and cfg.badge_text.strip():
            badge_font = _load_font(cfg.badge_font_size, bold=True)
            b_box = draw.textbbox((0, 0), cfg.badge_text.strip(), font=badge_font)
            bw = (b_box[2] - b_box[0]) + 36
            bh = (b_box[3] - b_box[1]) + 18
            draw.rounded_rectangle(
                [(info_x, cur_y), (info_x + bw, cur_y + bh)],
                radius=8,
                fill=cfg.badge_bg_color,
            )
            draw.text((info_x + 18, cur_y + 7), cfg.badge_text.strip(), font=badge_font, fill=cfg.badge_text_color)
            cur_y += cfg.badge_bottom_gap

        display_title = cfg.title_override.strip() or event.title
        if display_title:
            title_font = _load_font(cfg.title_font_size, bold=True)
            cur_y = _draw_wrapped_text(
                draw,
                display_title,
                x=info_x,
                y=cur_y,
                max_width=max_text_w,
                font=title_font,
                fill=cfg.title_color,
                max_lines=2,
                line_gap=cfg.title_line_gap,
            )

        if cfg.show_theme_line:
            theme_text = (
                cfg.theme_override.strip()
                if cfg.theme_override.strip()
                else f"{cfg.theme_prefix}{event.theme}"
            )
            theme_font = _load_font(cfg.theme_font_size, bold=False)
            draw.text((info_x, cur_y + 4), theme_text, font=theme_font, fill=cfg.theme_color)
            cur_y += cfg.theme_bottom_gap

        meta_font = _load_font(cfg.meta_font_size, bold=False)
        if cfg.show_starts_at:
            starts_local = event.starts_at.astimezone(SHANGHAI_TZ).strftime("%Y年%m月%d日 %H:%M")
            starts_line = (
                cfg.starts_override.strip()
                if cfg.starts_override.strip()
                else f"{cfg.starts_prefix}{starts_local}"
            )
            draw.text((info_x, cur_y), starts_line, font=meta_font, fill=cfg.meta_color)
            cur_y += cfg.meta_line_gap

        if cfg.show_venue:
            venue_line = (
                cfg.venue_override.strip()
                if cfg.venue_override.strip()
                else f"{cfg.venue_prefix}{event.venue}"
            )
            _draw_wrapped_text(
                draw,
                venue_line,
                x=info_x,
                y=cur_y,
                max_width=max_text_w,
                font=meta_font,
                fill=cfg.meta_color,
                max_lines=2,
                line_gap=max(4, cfg.meta_line_gap // 5),
            )

        # 撕票虚线与左右半圆齿孔
        if cfg.show_perforation:
            perf_y = min(ch - 80, max(poster_h + 60, cfg.perforation_y))
            notch_r = 20
            if cfg.show_outer_frame:
                draw.ellipse(
                    [(margin - notch_r, perf_y - notch_r), (margin + notch_r, perf_y + notch_r)],
                    fill="#EADBC5",
                    outline=cfg.frame_color,
                    width=2,
                )
                draw.ellipse(
                    [(cw - margin - notch_r, perf_y - notch_r), (cw - margin + notch_r, perf_y + notch_r)],
                    fill="#EADBC5",
                    outline=cfg.frame_color,
                    width=2,
                )
            dash_x = margin + notch_r + 12
            while dash_x < cw - margin - notch_r - 16:
                draw.line([(dash_x, perf_y), (dash_x + 14, perf_y)], fill=cfg.perforation_color, width=2)
                dash_x += 26

    # 票号上方小标签（两种模式均支持显示）
    if cfg.show_ticket_label and cfg.ticket_label_text.strip():
        label_font = _load_font(cfg.ticket_label_font_size, bold=True)
        draw.text(
            (cfg.ticket_no_x, max(16, cfg.ticket_no_y - cfg.ticket_label_offset_y)),
            cfg.ticket_label_text.strip(),
            font=label_font,
            fill=cfg.ticket_label_color,
        )

    # 绘制票号
    no_font = _load_font(cfg.ticket_no_font_size, bold=True)
    draw.text(
        (cfg.ticket_no_x, cfg.ticket_no_y),
        f"{cfg.ticket_no_prefix}{ticket_no}",
        font=no_font,
        fill=cfg.ticket_no_color,
    )

    # 绘制脱敏持票人信息与安全提示语
    if cfg.show_holder_info:
        holder_font = _load_font(cfg.holder_font_size, bold=False)
        masked_holder = f"{cfg.holder_prefix}{mask_name(holder_name)}（{mask_student_id(holder_student_id)}）"
        draw.text(
            (cfg.holder_x, cfg.holder_y),
            masked_holder,
            font=holder_font,
            fill=cfg.holder_color,
        )

    if cfg.show_security_tip and cfg.security_tip_text.strip():
        tip_font = _load_font(cfg.security_tip_font_size, bold=False)
        tip_y = (
            cfg.holder_y + cfg.holder_font_size + cfg.security_tip_gap
            if cfg.show_holder_info
            else cfg.holder_y
        )
        draw.text(
            (cfg.holder_x, tip_y),
            cfg.security_tip_text.strip(),
            font=tip_font,
            fill=cfg.security_tip_color,
        )

    # 绘制白色衬底框与高清检票二维码
    pad = cfg.qr_pad
    box_left = max(0, cfg.qr_x - pad)
    box_top = max(0, cfg.qr_y - pad)
    box_right = min(cw, cfg.qr_x + cfg.qr_size + pad)
    box_bottom = min(ch, cfg.qr_y + cfg.qr_size + pad)
    draw.rounded_rectangle(
        [(box_left, box_top), (box_right, box_bottom)],
        radius=14,
        fill="#FFFFFF",
        outline="#E2CCA8",
        width=2,
    )

    qr_payload = build_qr_payload(holder_name, holder_student_id, ticket_no)
    qr_img = _render_qr_image(qr_payload, cfg.qr_size)
    canvas.paste(qr_img, (cfg.qr_x, cfg.qr_y))

    if cfg.show_qr_caption and cfg.qr_caption_text.strip() and cfg.qr_y + cfg.qr_size + 40 < ch:
        qr_caption_font = _load_font(cfg.qr_caption_font_size, bold=False)
        caption = cfg.qr_caption_text.strip()
        c_box = draw.textbbox((0, 0), caption, font=qr_caption_font)
        cap_x = cfg.qr_x + (cfg.qr_size - (c_box[2] - c_box[0])) // 2
        draw.text(
            (cap_x, cfg.qr_y + cfg.qr_size + pad + 8),
            caption,
            font=qr_caption_font,
            fill=cfg.qr_caption_color,
        )

    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    return out.getvalue()


def get_or_render_ticket_png(
    *,
    event: EventConfig,
    ticket: Ticket,
    owner: User,
) -> bytes:
    """按票据ID、revision、模板版本及当前持票人计算私有缓存键，无明文个人信息落盘文件名。"""
    settings = get_settings()
    raw_key = f"{ticket.id}:rev={ticket.revision}:tpl={event.template_version}:owner={owner.id}"
    digest = hmac.new(
        settings.session_secret.encode("utf-8"),
        raw_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    cache_dir = settings.storage_dir / "rendered_tickets"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{digest}.png"

    if cache_file.is_file():
        return cache_file.read_bytes()

    png_bytes = render_ticket_png_bytes(
        event=event,
        holder_name=owner.name,
        holder_student_id=owner.student_id,
        ticket_no=ticket.ticket_no,
    )
    cache_file.write_bytes(png_bytes)
    return png_bytes
