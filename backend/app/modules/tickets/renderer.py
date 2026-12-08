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


def build_qr_payload(_name: str, student_id: str, ticket_no: str) -> str:
    """严格生成纯 ASCII 英文逗号分隔的二元组「学号,票号」，最小 QR 规格便于扫码枪秒扫。"""
    return f"{student_id},{ticket_no}"


def _render_qr_image(qr_text: str, target_size: int) -> Image.Image:
    """生成至少 Version 2 (25×25 含右下角定位校正点) 且中纠错 (M/15%) 的整数像素二维码，兼容各类扫码枪与扫码盒。"""
    probe = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=0,
    )
    probe.add_data(qr_text)
    probe.make(fit=True)
    # 强制至少使用 Version 2 (25×25)，确保包含右下角定位校正点（与微信付款码规格一致，避免扫码盒拒识 Version 1）
    target_version = max(2, int(probe.version or 2))

    qr_check = qrcode.QRCode(
        version=target_version,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=0,
    )
    qr_check.add_data(qr_text)
    qr_check.make(fit=False)
    modules_count = len(qr_check.get_matrix())

    total_modules = modules_count + 8
    box_size = max(1, target_size // total_modules)

    qr = qrcode.QRCode(
        version=target_version,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=4,
    )
    qr.add_data(qr_text)
    qr.make(fit=False)
    raw_img = qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")
    canvas = Image.new("RGB", (target_size, target_size), "#FFFFFF")
    offset_x = (target_size - raw_img.width) // 2
    offset_y = (target_size - raw_img.height) // 2
    canvas.paste(raw_img, (offset_x, offset_y))
    return canvas


def render_standalone_qr_png_bytes(
    *,
    holder_name: str,
    holder_student_id: str,
    ticket_no: str,
    size: int = 720,
) -> bytes:
    """渲染独立大号纯白底高清检票二维码，专供入场亮码秒扫。"""
    qr_payload = build_qr_payload(holder_name, holder_student_id, ticket_no)
    img = _render_qr_image(qr_payload, size)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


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
    show_qr_code: bool = True,
    checked_in: bool = False,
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
            badge_label = "已完成检票" if checked_in else cfg.badge_text.strip()
            badge_bg = "#047857" if checked_in else cfg.badge_bg_color
            badge_fg = "#FFFFFF" if checked_in else cfg.badge_text_color
            badge_font = _load_font(cfg.badge_font_size, bold=True)
            b_box = draw.textbbox((0, 0), badge_label, font=badge_font)
            bw = (b_box[2] - b_box[0]) + 36
            bh = (b_box[3] - b_box[1]) + 18
            draw.rounded_rectangle(
                [(info_x, cur_y), (info_x + bw, cur_y + bh)],
                radius=8,
                fill=badge_bg,
            )
            draw.text((info_x + 18, cur_y + 7), badge_label, font=badge_font, fill=badge_fg)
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

    # 绘制白色衬底框与高清检票二维码（或转票期间暂未开放占位提示）
    pad = cfg.qr_pad
    box_left = max(0, cfg.qr_x - pad)
    box_top = max(0, cfg.qr_y - pad)
    box_right = min(cw, cfg.qr_x + cfg.qr_size + pad)
    box_bottom = min(ch, cfg.qr_y + cfg.qr_size + pad)
    draw.rounded_rectangle(
        [(box_left, box_top), (box_right, box_bottom)],
        radius=14,
        fill="#FFFFFF" if show_qr_code else "#FFF9F0",
        outline="#E2CCA8",
        width=2,
    )

    if show_qr_code:
        qr_payload = build_qr_payload(holder_name, holder_student_id, ticket_no)
        qr_img = _render_qr_image(qr_payload, cfg.qr_size)
        canvas.paste(qr_img, (cfg.qr_x, cfg.qr_y))
        caption_default = cfg.qr_caption_text.strip()
    else:
        inner_pad = max(10, cfg.qr_size // 18)
        draw.rounded_rectangle(
            [
                (cfg.qr_x + inner_pad, cfg.qr_y + inner_pad),
                (cfg.qr_x + cfg.qr_size - inner_pad, cfg.qr_y + cfg.qr_size - inner_pad),
            ],
            radius=10,
            outline="#DEC398",
            width=2,
        )
        f_title = _load_font(max(16, int(cfg.qr_size * 0.088)), bold=True)
        f_sub = _load_font(max(14, int(cfg.qr_size * 0.076)), bold=False)
        f_time = _load_font(max(12, int(cfg.qr_size * 0.066)), bold=False)

        mode = cfg.qr_display_mode
        if mode == "after_transfer_deadline":
            deadline_txt = event.transfer_deadline.astimezone(SHANGHAI_TZ).strftime("%m月%d日 %H:%M 解锁")
            lines_spec = [
                ("检票码暂未开放", f_title, "#C82814"),
                ("转票截止后解锁", f_sub, "#3B2822"),
                (deadline_txt, f_time, "#7A5E52"),
            ]
        else:
            lines_spec = [
                ("检票码暂未开放", f_title, "#C82814"),
                ("请等待统一开放", f_sub, "#5C463C"),
            ]

        line_heights = []
        line_widths = []
        for txt, fnt, _ in lines_spec:
            bb = draw.textbbox((0, 0), txt, font=fnt)
            line_widths.append(bb[2] - bb[0])
            line_heights.append(bb[3] - bb[1])

        gap = max(10, int(cfg.qr_size * 0.055))
        total_h = sum(line_heights) + gap * (len(lines_spec) - 1)
        cur_ty = cfg.qr_y + (cfg.qr_size - total_h) // 2
        for idx, (txt, fnt, col) in enumerate(lines_spec):
            tx = cfg.qr_x + (cfg.qr_size - line_widths[idx]) // 2
            draw.text((tx, cur_ty), txt, font=fnt, fill=col)
            cur_ty += line_heights[idx] + gap
        caption_default = "转票截止后开放检票码"

    if cfg.show_qr_caption and caption_default and cfg.qr_y + cfg.qr_size + 40 < ch:
        final_caption = "已完成检票 · 保留抽奖票号" if checked_in else caption_default
        final_caption_color = "#047857" if checked_in else cfg.qr_caption_color
        qr_caption_font = _load_font(cfg.qr_caption_font_size, bold=checked_in)
        c_box = draw.textbbox((0, 0), final_caption, font=qr_caption_font)
        cap_x = cfg.qr_x + (cfg.qr_size - (c_box[2] - c_box[0])) // 2
        draw.text(
            (cap_x, cfg.qr_y + cfg.qr_size + pad + 8),
            final_caption,
            font=qr_caption_font,
            fill=final_caption_color,
        )

    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    return out.getvalue()


def get_or_render_ticket_png(
    *,
    event: EventConfig,
    ticket: Ticket,
    owner: User,
    show_qr_code: bool = True,
) -> bytes:
    """按票据ID、revision、模板版本、二维码开放状态及当前持票人计算私有缓存键，无明文个人信息落盘文件名。"""
    settings = get_settings()
    qr_flag = 1 if show_qr_code else 0
    chk_flag = 1 if ticket.checked_in else 0
    raw_key = f"{ticket.id}:rev={ticket.revision}:tpl={event.template_version}:owner={owner.id}:qr={qr_flag}:chk={chk_flag}:v4"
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
        show_qr_code=show_qr_code,
        checked_in=bool(ticket.checked_in),
    )
    cache_file.write_bytes(png_bytes)
    return png_bytes
