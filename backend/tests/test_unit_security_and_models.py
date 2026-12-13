from __future__ import annotations

import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import update

from app.cli import init_admin_command
from app.core.logging import sanitize_log_text
from app.core.security import (
    decrypt_mail_payload,
    encrypt_mail_payload,
    mask_email,
    mask_name,
    mask_student_id,
    sanitize_invisible_text,
    validate_person_name,
    validate_safe_person_field,
    validate_student_id,
)
from app.db.base import utcnow
from app.db.models import MailJob
from app.db.session import get_session_factory
from app.modules.mail.service import claim_due_mail_jobs
from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes
from tests.test_tickets_and_qr import decode_qr_from_png


def test_security_masking_encryption_and_log_desensitization():
    assert mask_name("张三") == "张*"
    assert mask_name("欧阳修") == "欧*修"
    assert mask_student_id("20230001") == "2023**01"
    assert mask_email("student1@example.com") == "st***@example.com"

    payload = {"name": "王小明", "credential": "AbCdEfGh1234567890_XYZ"}
    cipher = encrypt_mail_payload(payload)
    assert "AbCdEfGh" not in cipher
    assert decrypt_mail_payload(cipher) == payload

    log_str = sanitize_log_text("login failed credential=secret123 user=alice@example.com")
    assert "secret123" not in log_str
    assert "alice@example.com" not in log_str

    with pytest.raises(ValueError):
        validate_safe_person_field("张,三", "姓名")
    with pytest.raises(ValueError):
        validate_safe_person_field("2023\n01", "学号")

    # 隐藏零宽字符自动清理 + 7~8位纯数字学号 + 禁止含数字姓名校验
    assert sanitize_invisible_text("\u200b\ufeff张三\u200d\u3000") == "张三"
    assert validate_person_name("\u200b买买提•阿卜杜拉\ufeff") == "买买提·阿卜杜拉"
    assert validate_student_id("\u200b00230001\ufeff") == "00230001"
    assert validate_student_id("2471001") == "2471001"
    for bad_name in ["张三1", "李四2027", "王,五", "张", "张 三"]:
        with pytest.raises(ValueError):
            validate_person_name(bad_name)
    for bad_sid in ["230001", "202300019", "2023000A", "2023 001"]:
        with pytest.raises(ValueError):
            validate_student_id(bad_sid)


def test_unique_admin_cli_constraint():
    # conftest 已初始化唯一管理员 admin，尝试创建第二个不同名管理员必须失败返回非0
    rc_other = init_admin_command(
        username="second_admin",
        password="AnotherStrongPass#1",
        password_stdin=False,
        reset_existing=False,
    )
    assert rc_other == 1

    # 带 --reset 更新唯一管理员密码应成功返回 0
    rc_reset = init_admin_command(
        username="admin",
        password="UpdatedAdminPass#2027",
        password_stdin=False,
        reset_existing=True,
    )
    assert rc_reset == 0


def test_mail_payload_scrubbing_and_lease_recovery(app):
    admin = TestClient(app)
    csrf = login_as_admin(admin)

    xlsx = make_excel_bytes([["测试生", "20238888", "scrub@example.com"]])
    b_id = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("s.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    ).json()["data"]["id"]
    admin.post(f"/api/v1/admin/imports/{b_id}/commit", headers={"X-CSRF-Token": csrf})
    admin.post("/api/v1/admin/mail/send", json={"confirm": True}, headers={"X-CSRF-Token": csrf})

    # 模拟某个 Worker 领取任务后进程崩溃导致租约过期
    with get_session_factory()() as db:
        claimed = claim_due_mail_jobs(db, batch_size=5)
        assert len(claimed) == 1
        job_id = claimed[0]
        db.execute(
            update(MailJob)
            .where(MailJob.id == job_id)
            .values(lease_until=utcnow() - timedelta(seconds=5))
        )
        db.commit()

    # 新一轮 Worker 自动回收超时租约并成功发送
    assert run_worker_cycle(respect_rate_limit=False) == 1

    # 模拟发送完成超过 10 分钟确认窗口后，触发自动清理加密载荷
    with get_session_factory()() as db:
        db.execute(
            update(MailJob)
            .where(MailJob.id == job_id)
            .values(sent_at=utcnow() - timedelta(minutes=15))
        )
        db.commit()
        claim_due_mail_jobs(db, batch_size=5)
        db.commit()
        scrubbed_job = db.get(MailJob, job_id)
        assert scrubbed_job is not None
        assert scrubbed_job.encrypted_payload is None
        assert scrubbed_job.payload_scrubbed_at is not None


def test_admin_upload_custom_template_and_preview_qr(app):
    admin = TestClient(app)
    csrf = login_as_admin(admin)

    # 生成一张合法 PNG 背景上传并切换为整图叠加模式
    img = Image.new("RGB", (900, 1400), "#FAF3E6")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    tpl_json = (
        '{"layout_mode":"full_overlay","canvas_width":900,"canvas_height":1400,'
        '"poster_height":500,"ticket_no_x":60,"ticket_no_y":960,"ticket_no_font_size":64,'
        '"ticket_no_color":"#C82814","qr_x":520,"qr_y":920,"qr_size":300,'
        '"show_holder_info":true,"holder_x":60,"holder_y":1080,"holder_font_size":28,'
        '"holder_color":"#261714"}'
    )
    up_resp = admin.post(
        "/api/v1/admin/template",
        data={"template_config": tpl_json},
        files={"background": ("custom_bg.png", buf.getvalue(), "image/png")},
        headers={"X-CSRF-Token": csrf},
    )
    assert up_resp.status_code == 200
    assert up_resp.json()["data"]["template_config"]["layout_mode"] == "full_overlay"

    prev = admin.get("/api/v1/admin/template/preview")
    assert prev.status_code == 200
    assert decode_qr_from_png(prev.content) == "20230001,0086"

    # 测试实时草稿预览接口（自定义票面文案、前缀与字号间距，不落库仍可实时渲染扫码）
    draft_resp = admin.post(
        "/api/v1/admin/template/preview-render",
        json={
            "template_config": {
                "layout_mode": "poster_with_stub",
                "title_override": "2027 软院跨年嘉年华入场券",
                "ticket_no_prefix": "#",
                "title_font_size": 44,
                "perforation_y": 1000,
            },
            "sample_name": "李轩宇",
            "sample_student_id": "20237000",
            "sample_ticket_no": "0294",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert draft_resp.status_code == 200
    assert draft_resp.headers["content-type"] == "image/png"
    assert decode_qr_from_png(draft_resp.content) == "20237000,0294"
