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


@lru_cache(maxsize=64)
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
) -> bytes:
    cfg = TemplateConfigSchema(**(event.template_config or {}))
    cw, ch = cfg.canvas_width, cfg.canvas_height
    bg_path = resolve_background_file(event)

    if cfg.layout_mode == "full_overlay" and bg_path is not None:
        with Image.open(bg_path) as bg_src:
            canvas = bg_src.convert("RGB").resize((cw, ch), resample=Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(canvas)
    else:
        # 海报+票根模式：保留横版主视觉完整无遮挡，下部构建高质感纸质入场券票根
        canvas = Image.new("RGB", (cw, ch), "#FAF3E6")
        draw = ImageDraw.Draw(canvas)

        poster_h = min(cfg.poster_height, ch - 360)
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
        margin = 28
        draw.rounded_rectangle(
            [(margin, poster_h + 26), (cw - margin, ch - margin)],
            radius=22,
            outline="#DEC398",
            width=2,
        )

        # 活动核心信息区
        info_x = 76
        cur_y = poster_h + 56

        badge_font = _load_font(22, bold=True)
        draw.rounded_rectangle(
            [(info_x, cur_y), (info_x + 252, cur_y + 40)],
            radius=8,
            fill="#C82814",
        )
        draw.text((info_x + 18, cur_y + 7), "晚会电子入场券", font=badge_font, fill="#FFF8EE")
        cur_y += 60

        title_font = _load_font(40, bold=True)
        cur_y = _draw_wrapped_text(
            draw,
            event.title,
            x=info_x,
            y=cur_y,
            max_width=cw - info_x * 2,
            font=title_font,
            fill="#261714",
            max_lines=2,
            line_gap=10,
        )

        theme_font = _load_font(28, bold=False)
        draw.text((info_x, cur_y + 4), f"主题｜{event.theme}", font=theme_font, fill="#B53218")
        cur_y += 52

        meta_font = _load_font(25, bold=False)
        starts_local = event.starts_at.astimezone(SHANGHAI_TZ).strftime("%Y年%m月%d日 %H:%M")
        draw.text((info_x, cur_y), f"时间｜{starts_local}", font=meta_font, fill="#5C463C")
        cur_y += 40
        _draw_wrapped_text(
            draw,
            f"地点｜{event.venue}",
            x=info_x,
            y=cur_y,
            max_width=cw - info_x * 2,
            font=meta_font,
            fill="#5C463C",
            max_lines=2,
            line_gap=6,
        )

        # 撕票虚线与左右半圆齿孔
        perf_y = max(poster_h + 378, min(cfg.qr_y - 44, ch - 600))
        notch_r = 20
        draw.ellipse(
            [(margin - notch_r, perf_y - notch_r), (margin + notch_r, perf_y + notch_r)],
            fill="#EADBC5",
            outline="#DEC398",
            width=2,
        )
        draw.ellipse(
            [(cw - margin - notch_r, perf_y - notch_r), (cw - margin + notch_r, perf_y + notch_r)],
            fill="#EADBC5",
            outline="#DEC398",
            width=2,
        )
        dash_x = margin + notch_r + 12
        while dash_x < cw - margin - notch_r - 16:
            draw.line([(dash_x, perf_y), (dash_x + 14, perf_y)], fill="#D5B88B", width=2)
            dash_x += 26

        # 票号上方小标签
        label_font = _load_font(24, bold=True)
        draw.text(
            (cfg.ticket_no_x, max(perf_y + 24, cfg.ticket_no_y - 44)),
            "票号 / 现场抽奖号码",
            font=label_font,
            fill="#8A6552",
        )

    # 绘制票号（两种模式共用精确坐标）
    no_font = _load_font(cfg.ticket_no_font_size, bold=True)
    draw.text(
        (cfg.ticket_no_x, cfg.ticket_no_y),
        f"NO.{ticket_no}",
        font=no_font,
        fill=cfg.ticket_no_color,
    )

    # 绘制脱敏持票人信息与安全提示
    if cfg.show_holder_info:
        holder_font = _load_font(cfg.holder_font_size, bold=False)
        masked_holder = f"持票人：{mask_name(holder_name)}（{mask_student_id(holder_student_id)}）"
        draw.text(
            (cfg.holder_x, cfg.holder_y),
            masked_holder,
            font=holder_font,
            fill=cfg.holder_color,
        )
        tip_font = _load_font(max(20, cfg.holder_font_size - 8), bold=False)
        draw.text(
            (cfg.holder_x, cfg.holder_y + cfg.holder_font_size + 18),
            "凭此二维码核验入场 · 含个人信息请勿公开传播",
            font=tip_font,
            fill="#8C7265",
        )

    # 绘制白色衬底框与高清检票二维码
    pad = 12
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

    if cfg.qr_y + cfg.qr_size + 46 < ch:
        qr_caption_font = _load_font(22, bold=False)
        caption = "检票扫码区"
        c_box = draw.textbbox((0, 0), caption, font=qr_caption_font)
        cap_x = cfg.qr_x + (cfg.qr_size - (c_box[2] - c_box[0])) // 2
        draw.text(
            (cap_x, cfg.qr_y + cfg.qr_size + 18),
            caption,
            font=qr_caption_font,
            fill="#6E564C",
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
