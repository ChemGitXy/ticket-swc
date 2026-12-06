from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.modules.mail.templates import render_mail_content
from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes, read_sandbox_mails


def test_import_validation_idempotency_range_lock_and_mail_retry(app):
    admin = TestClient(app)
    csrf = login_as_admin(admin)

    # 1. 下载标准导入模板
    tpl_resp = admin.get("/api/v1/admin/imports/template")
    assert tpl_resp.status_code == 200
    wb = load_workbook(io.BytesIO(tpl_resp.content))
    assert [wb.active.cell(1, i).value for i in range(1, 4)] == ["姓名", "学号", "邮箱"]

    # 2. 先将票号范围配置为 001 ~ 005（容量 5 张）
    patch_resp = admin.patch(
        "/api/v1/admin/event",
        json={"ticket_min": 1, "ticket_max": 5, "ticket_width": 3},
        headers={"X-CSRF-Token": csrf},
    )
    assert patch_resp.status_code == 200

    # 3. 含重复学号、逗号分隔符、邮箱格式错误、公式注入的名单拒绝提交（AC02）
    bad_xlsx = make_excel_bytes(
        [
            ["王五", "00101", "wangwu@example.com"],
            ["王五重复", "00101", "dup@example.com"],
            ["英,文逗号", "00102", "comma@example.com"],
            ["邮箱错", "00103", "not-an-email"],
            ["=1+1", "00104", "formula@example.com"],
        ]
    )
    r_bad = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("bad.xlsx", bad_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad.status_code == 200
    bad_data = r_bad.json()["data"]
    assert bad_data["state"] == "VALIDATION_FAILED"
    assert bad_data["error_count"] == 4
    assert bad_data["can_commit"] is False

    # 尝试强行 commit 失败批次必须被 409 拒绝且不产生任何票据
    r_bad_commit = admin.post(
        f"/api/v1/admin/imports/{bad_data['id']}/commit",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad_commit.status_code == 409

    # 4. 超出剩余容量（6 人 > 5 张票）应整体校验失败（AC02）
    over_xlsx = make_excel_bytes(
        [[f"学生{i}", f"20230{i}", f"s{i}@example.com"] for i in range(1, 7)]
    )
    r_over = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("over.xlsx", over_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_over.json()["data"]["can_commit"] is False
    assert len(r_over.json()["data"]["error_summary"]["global_errors"]) == 1

    # 5. 合法名单导入（含前导零学号、1封临时失败邮箱、1封永久失败邮箱）（AC01, AC03）
    good_xlsx = make_excel_bytes(
        [
            ["张三", "002301", "ok1@example.com"],
            ["李四", "002302", "retry_me@tempfail.example.org"],
            ["赵六", "002303", "bounce@permfail.example.org"],
        ]
    )
    r_good = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("good.xlsx", good_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    good_id = r_good.json()["data"]["id"]
    assert r_good.json()["data"]["can_commit"] is True

    c1 = admin.post(f"/api/v1/admin/imports/{good_id}/commit", headers={"X-CSRF-Token": csrf})
    assert c1.status_code == 200
    assert c1.json()["data"]["issued_count"] == 3
    assert c1.json()["data"]["already_committed"] is False

    # 幂等重复确认：不会重复建号或发票
    c2 = admin.post(f"/api/v1/admin/imports/{good_id}/commit", headers={"X-CSRF-Token": csrf})
    assert c2.status_code == 200
    assert c2.json()["data"]["already_committed"] is True

    # 发票后禁止修改票号范围（FR-01）
    lock_resp = admin.patch(
        "/api/v1/admin/event",
        json={"ticket_max": 100},
        headers={"X-CSRF-Token": csrf},
    )
    assert lock_resp.status_code == 409
    assert lock_resp.json()["code"] == "TICKET_RANGE_LOCKED"

    # 再次导入包含历史已发票学号 002301 的表格，必须报错拒绝
    dup_hist_xlsx = make_excel_bytes([["张三", "002301", "ok1@example.com"]])
    r_dup_hist = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("dup_hist.xlsx", dup_hist_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_dup_hist.json()["data"]["can_commit"] is False

    # 6. 管理员确认发送前，DRAFT 任务不会被 Worker 发出
    assert run_worker_cycle(respect_rate_limit=False) == 0
    assert len(read_sandbox_mails()) == 0

    # 管理员确认批量发送
    send_resp = admin.post(
        "/api/v1/admin/mail/send",
        json={"confirm": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert send_resp.json()["data"]["queued_count"] == 3

    assert run_worker_cycle(respect_rate_limit=False) == 3
    jobs_data = admin.get("/api/v1/admin/mail/jobs").json()["data"]
    summary = jobs_data["summary"]
    assert summary["sent"] == 1
    assert summary["retry_wait"] == 1
    assert summary["failed"] == 1

    # 后台重试失败/待重试邮件任务：保持同一 credential_version，不重复产生票据（AC03）
    retry_resp = admin.post(
        "/api/v1/admin/mail/retry",
        json={"retry_all_failed": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["data"]["retried_count"] == 2

    dash = admin.get("/api/v1/admin/dashboard").json()["data"]
    assert dash["valid_tickets_count"] == 3
    assert dash["imported_users_count"] == 3


def test_mail_template_plain_credential_and_readable_time():
    text_body, html_body = render_mail_content(
        "RESET_CREDENTIAL",
        {
            "name": "张测试",
            "student_id": "20230001",
            "credential": "TestCred_AbCdEfGh123456",
            "event_title": "东北大学软件学院 2027 年元旦晚会",
            "event_theme": "吉羊献瑞 码绘华章",
            "venue": "东北大学浑南校区学生活动中心礼堂",
            "starts_at": "2026-12-27T18:30:00+08:00",
            "public_url": "http://127.0.0.1:8080",
            "contact_info": "如遗失登录凭证，请联系软件学院晚会票务组（邮箱：ticket@example.edu.cn）",
        },
    )
    assert "登录凭证：TestCred_AbCdEfGh123456" in text_body
    assert "2026年12月27日 18:30" in text_body
    assert "<code" not in html_body
    assert "TestCred_AbCdEfGh123456" in html_body
    assert "2026年12月27日 18:30" in html_body

