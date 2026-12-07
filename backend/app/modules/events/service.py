from __future__ import annotations

import io
import json
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.exceptions import bad_input, conflict
from app.core.security import hash_secret
from app.db.base import utcnow
from app.db.models import Admin, EventConfig
from app.modules.events import repository
from app.modules.events.schemas import EventUpdateRequest, TemplateConfigSchema

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 25_000_000


def _locate_seed_visual() -> Path | None:
    candidates = [
        Path("/app/seed/主视觉.jpg"),
        Path(__file__).resolve().parents[4] / "docs" / "主视觉.jpg",
        Path.cwd() / "docs" / "主视觉.jpg",
        Path.cwd().parent / "docs" / "主视觉.jpg",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _ensure_timezone(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=SHANGHAI_TZ).astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def format_iso_shanghai(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(SHANGHAI_TZ).isoformat()


def ensure_event_config(db: Session, *, for_update: bool = False) -> EventConfig:
    event = repository.get_event_config(db, for_update=for_update)
    if event is not None:
        return event

    settings = get_settings()
    templates_dir = settings.storage_dir / "templates"
    templates_dir.mkdir(parents=True, exist_ok=True)

    bg_rel_path: str | None = None
    seed_img = _locate_seed_visual()
    if seed_img is not None:
        target = templates_dir / "default_key_visual.jpg"
        if not target.exists():
            shutil.copy2(seed_img, target)
        bg_rel_path = "templates/default_key_visual.jpg"

    now = utcnow()
    default_starts = datetime(2026, 12, 16, 18, 30, 0, tzinfo=SHANGHAI_TZ).astimezone(timezone.utc)
    default_deadline = datetime(2026, 12, 16, 12, 0, 0, tzinfo=SHANGHAI_TZ).astimezone(timezone.utc)
    if default_deadline <= now:
        default_deadline = now + timedelta(days=14)
        default_starts = default_deadline + timedelta(hours=6)

    default_tpl = TemplateConfigSchema().model_dump()
    event = EventConfig(
        singleton_key=1,
        title="东北大学软件学院 2027 年元旦晚会",
        theme="吉羊献瑞 码绘华章",
        venue="东北大学浑南校区大学生活动中心多功能厅",
        description=(
            "欢迎参加东北大学软件学院 2027 年元旦晚会！请凭本人电子票及有效学生证件按时入场。"
            "票面二维码包含个人身份信息，请勿公开分享至社交平台；晚会现场抽奖以您的唯一票号为准。"
        ),
        contact_info=(
            "如遗失登录凭证或需人工核验身份，请携带本人学生证联系软件学院晚会票务组"
            "（值班邮箱：ticket_support@swc.neu.edu.cn｜地点：信息学馆软件学院学生工作办公室）"
        ),
        starts_at=default_starts,
        transfer_deadline=default_deadline,
        ticket_min=1,
        ticket_max=1500,
        ticket_width=4,
        background_path=bg_rel_path,
        template_config=default_tpl,
        template_version=1,
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
    loaded = repository.get_event_config(db, for_update=for_update)
    assert loaded is not None
    return loaded


def resolve_background_file(event: EventConfig) -> Path | None:
    if not event.background_path:
        seed_img = _locate_seed_visual()
        return seed_img
    full_path = (get_settings().storage_dir / event.background_path).resolve()
    if full_path.is_file():
        return full_path
    return _locate_seed_visual()


def get_qr_display_mode(event: EventConfig) -> str:
    raw = (event.template_config or {}).get("qr_display_mode")
    if raw in {"after_transfer_deadline", "always", "hidden"}:
        return str(raw)
    return "after_transfer_deadline"


def is_ticket_qr_available(event: EventConfig, now: datetime | None = None) -> bool:
    current = now or utcnow()
    mode = get_qr_display_mode(event)
    if mode == "always":
        return True
    if mode == "hidden":
        return False
    return current >= event.transfer_deadline


def serialize_public_event(event: EventConfig) -> dict[str, Any]:
    now = utcnow()
    bg_file = resolve_background_file(event)
    return {
        "id": str(event.id),
        "title": event.title,
        "theme": event.theme,
        "venue": event.venue,
        "description": event.description,
        "contact_info": event.contact_info,
        "starts_at": format_iso_shanghai(event.starts_at),
        "transfer_deadline": format_iso_shanghai(event.transfer_deadline),
        "is_transfer_open": now < event.transfer_deadline,
        "qr_display_mode": get_qr_display_mode(event),
        "is_qr_available": is_ticket_qr_available(event, now),
        "has_banner": bg_file is not None,
        "banner_url": f"/api/v1/event/banner?v={event.template_version}" if bg_file else None,
        "server_time": format_iso_shanghai(now),
    }


def serialize_admin_event(db: Session, event: EventConfig) -> dict[str, Any]:
    issued_count = repository.count_issued_tickets(db, event.id)
    total_capacity = event.ticket_max - event.ticket_min + 1
    public_data = serialize_public_event(event)
    return {
        **public_data,
        "ticket_min": event.ticket_min,
        "ticket_max": event.ticket_max,
        "ticket_width": event.ticket_width,
        "total_capacity": total_capacity,
        "issued_ticket_count": issued_count,
        "available_ticket_count": max(0, total_capacity - issued_count),
        "range_locked": issued_count > 0,
        "checkin_enabled": event.checkin_enabled,
        "checkin_passcode_configured": bool(event.checkin_passcode_hash),
        "template_config": TemplateConfigSchema(**(event.template_config or {})).model_dump(),
        "template_version": event.template_version,
    }


def update_event_config(
    db: Session,
    *,
    admin: Admin,
    req: EventUpdateRequest,
) -> dict[str, Any]:
    event = ensure_event_config(db, for_update=True)
    issued_count = repository.count_issued_tickets(db, event.id)

    new_min = req.ticket_min if req.ticket_min is not None else event.ticket_min
    new_max = req.ticket_max if req.ticket_max is not None else event.ticket_max
    new_width = req.ticket_width if req.ticket_width is not None else event.ticket_width

    range_changed = (
        new_min != event.ticket_min
        or new_max != event.ticket_max
        or new_width != event.ticket_width
    )
    if range_changed and issued_count > 0:
        raise conflict(
            "系统已发行电子票，禁止修改票号起止范围或显示位数，以保证既有票号不变",
            code="TICKET_RANGE_LOCKED",
        )

    if new_max < new_min:
        raise bad_input("票号结束值不能小于起始值")
    if new_max - new_min + 1 > 50_000:
        raise bad_input("单场活动票号容量上限不能超过 50000")
    if len(str(new_max)) > new_width:
        raise bad_input("票号显示位数不足以容纳最大票号，请增大显示位数")

    visual_changed = False
    for field_name in ("title", "theme", "venue", "description", "contact_info"):
        val = getattr(req, field_name)
        if val is not None:
            cleaned = val.strip()
            if getattr(event, field_name) != cleaned:
                setattr(event, field_name, cleaned)
                if field_name in {"title", "theme", "venue"}:
                    visual_changed = True

    if req.starts_at is not None:
        new_starts = _ensure_timezone(req.starts_at)
        if event.starts_at != new_starts:
            event.starts_at = new_starts
            visual_changed = True

    old_deadline = event.transfer_deadline
    deadline_changed = False
    if req.transfer_deadline is not None:
        new_deadline = _ensure_timezone(req.transfer_deadline)
        if event.transfer_deadline != new_deadline:
            event.transfer_deadline = new_deadline
            deadline_changed = True

    event.ticket_min = new_min
    event.ticket_max = new_max
    event.ticket_width = new_width

    if req.qr_display_mode is not None:
        tpl_dict = TemplateConfigSchema(**(event.template_config or {})).model_dump()
        if tpl_dict.get("qr_display_mode") != req.qr_display_mode:
            tpl_dict["qr_display_mode"] = req.qr_display_mode
            event.template_config = tpl_dict
            visual_changed = True

    checkin_changed = False
    passcode_updated = False
    if req.checkin_enabled is not None and event.checkin_enabled != req.checkin_enabled:
        event.checkin_enabled = req.checkin_enabled
        checkin_changed = True
    if req.checkin_passcode is not None:
        clean_passcode = req.checkin_passcode.strip()
        if len(clean_passcode) < 4:
            raise bad_input("现场检票口令长度至少需要 4 位")
        event.checkin_passcode_hash = hash_secret(clean_passcode)
        checkin_changed = True
        passcode_updated = True

    if visual_changed:
        event.template_version += 1

    if checkin_changed:
        record_audit(
            db,
            actor_type="ADMIN",
            actor_id=str(admin.id),
            action="CHECKIN_CONFIG_UPDATED",
            entity_type="event_config",
            entity_id=str(event.id),
            metadata={
                "checkin_enabled": event.checkin_enabled,
                "passcode_updated": passcode_updated,
            },
        )

    if deadline_changed:
        record_audit(
            db,
            actor_type="ADMIN",
            actor_id=str(admin.id),
            action="EVENT_DEADLINE_UPDATED",
            entity_type="event_config",
            entity_id=str(event.id),
            metadata={
                "old_deadline": format_iso_shanghai(old_deadline),
                "new_deadline": format_iso_shanghai(event.transfer_deadline),
                "reason": (req.reason or "").strip(),
            },
        )

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="EVENT_CONFIG_UPDATED",
        entity_type="event_config",
        entity_id=str(event.id),
        metadata={
            "ticket_min": event.ticket_min,
            "ticket_max": event.ticket_max,
            "ticket_width": event.ticket_width,
            "template_version": event.template_version,
        },
    )
    db.commit()
    db.refresh(event)
    return serialize_admin_event(db, event)


async def update_template_and_background(
    db: Session,
    *,
    admin: Admin,
    template_config_raw: str | None,
    background_file: UploadFile | None,
) -> dict[str, Any]:
    event = ensure_event_config(db, for_update=True)
    current_cfg = TemplateConfigSchema(**(event.template_config or {}))

    if template_config_raw:
        try:
            parsed = json.loads(template_config_raw)
            if "qr_display_mode" not in parsed:
                parsed["qr_display_mode"] = current_cfg.qr_display_mode
            current_cfg = TemplateConfigSchema(**parsed)
        except (json.JSONDecodeError, ValueError) as exc:
            raise bad_input(f"票面坐标配置格式不合法：{exc}") from exc

    if background_file is not None and background_file.filename:
        raw_bytes = await background_file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise bad_input("背景图片大小不能超过 10MB")
        if len(raw_bytes) == 0:
            raise bad_input("上传的背景图片为空文件")

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img_verify:
                img_verify.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                fmt = (img.format or "").upper()
                if fmt not in {"JPEG", "PNG"}:
                    raise bad_input("背景图片仅支持 PNG 或 JPEG 格式")
                width, height = img.size
                if width < 300 or height < 200:
                    raise bad_input("背景图片分辨率过低，至少需要 300×200 像素")
                rgb_or_rgba = img.convert("RGBA" if fmt == "PNG" else "RGB")
                ext = "png" if fmt == "PNG" else "jpg"
                templates_dir = get_settings().storage_dir / "templates"
                templates_dir.mkdir(parents=True, exist_ok=True)
                filename = f"bg_{uuid.uuid4().hex}.{ext}"
                dest = templates_dir / filename
                save_kwargs: dict[str, Any] = {"quality": 92} if ext == "jpg" else {"optimize": True}
                rgb_or_rgba.save(dest, format=fmt, **save_kwargs)
        except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise bad_input("上传的图片无法安全解码或像素尺寸超出限制") from exc

        event.background_path = f"templates/{filename}"

    event.template_config = current_cfg.model_dump()
    event.template_version += 1

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="TEMPLATE_UPDATED",
        entity_type="event_config",
        entity_id=str(event.id),
        metadata={
            "template_version": event.template_version,
            "layout_mode": current_cfg.layout_mode,
            "uploaded_new_background": bool(background_file and background_file.filename),
        },
    )
    db.commit()
    db.refresh(event)
    return serialize_admin_event(db, event)
