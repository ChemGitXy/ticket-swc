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

    # 3. 含重复学号、姓名带数字、学号非7~8位纯数字、逗号分隔符、邮箱格式错误、公式注入的名单拒绝提交（AC02）
    bad_xlsx = make_excel_bytes(
        [
            ["王五", "00230101", "wangwu@example.com"],
            ["王五重复", "00230101", "dup@example.com"],
            ["张三2", "20230105", "digitname@example.com"],
            ["位数不足", "230106", "short@example.com"],
            ["含字母学号", "2023010A", "alpha@example.com"],
            ["英,文逗号", "20230102", "comma@example.com"],
            ["邮箱错", "20230103", "not-an-email"],
            ["=1+1", "20230104", "formula@example.com"],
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
    assert bad_data["error_count"] == 7
    assert bad_data["can_commit"] is False

    # 尝试强行 commit 失败批次必须被 409 拒绝且不产生任何票据
    r_bad_commit = admin.post(
        f"/api/v1/admin/imports/{bad_data['id']}/commit",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad_commit.status_code == 409

    # 4. 超出剩余容量（6 人 > 5 张票）应整体校验失败（AC02）
    cn_nums = ["甲", "乙", "丙", "丁", "戊", "己"]
    over_xlsx = make_excel_bytes(
        [[f"学生{cn_nums[i]}", f"2023000{i + 1}", f"s{i + 1}@example.com"] for i in range(6)]
    )
    r_over = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("over.xlsx", over_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_over.json()["data"]["can_commit"] is False
    assert len(r_over.json()["data"]["error_summary"]["global_errors"]) == 1

    # 5. 合法名单导入（含零宽隐藏字符自动清理、8位前导零学号、7位研究生学号、1封临时失败邮箱、1封永久失败邮箱）（AC01, AC03）
    good_xlsx = make_excel_bytes(
        [
            ["\u200b张三\ufeff", "0023\u200b0001", "ok1@example.com"],
            ["李四", "2471002", "retry_me@tempfail.example.org"],
            ["赵六", "20230003", "bounce@permfail.example.org"],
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

    # 再次导入包含历史已发票学号 00230001 但姓名不一致的表格，必须报错拒绝
    mismatch_hist_xlsx = make_excel_bytes([["张四", "00230001", "ok1@example.com"]])
    r_mismatch_hist = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("mismatch_hist.xlsx", mismatch_hist_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_mismatch_hist.json()["data"]["can_commit"] is False

    # 再次导入包含历史已发票学号 00230001（姓名一致）的新批次表格，应允许叠加发放第 2 张票且不重复建号/发初始凭证
    dup_hist_xlsx = make_excel_bytes([["张三", "00230001", "ok1@example.com"]])
    r_dup_hist = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("dup_hist.xlsx", dup_hist_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_dup_hist.json()["data"]["can_commit"] is True
    dup_hist_id = r_dup_hist.json()["data"]["id"]
    c_dup = admin.post(f"/api/v1/admin/imports/{dup_hist_id}/commit", headers={"X-CSRF-Token": csrf})
    assert c_dup.status_code == 200
    assert c_dup.json()["data"]["issued_count"] == 1
    assert c_dup.json()["data"]["created_users_count"] == 0
    assert c_dup.json()["data"]["draft_mail_jobs_count"] == 0

    # 6. 管理员确认发送前，DRAFT 任务不会被 Worker 发出
    assert run_worker_cycle(respect_rate_limit=False) == 0
    assert len(read_sandbox_mails()) == 0

    # 管理员确认批量发送（仅 3 个首次建号用户各 1 封初始凭证邮件，张三不会收到重复邮件）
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
    assert dash["valid_tickets_count"] == 4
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


def test_admin_manual_issue_leftover_tickets_and_pool_summary(app):
    admin = TestClient(app)
    csrf = login_as_admin(admin)
    csrf_headers = {"X-CSRF-Token": csrf}

    # 先将号段设为小容量 1~6（共 6 张），便于验证余票统计与超额拦截
    ev_resp = admin.patch(
        "/api/v1/admin/event",
        json={"ticket_min": 1, "ticket_max": 6, "ticket_width": 4},
        headers=csrf_headers,
    )
    assert ev_resp.status_code == 200

    # 1. 列表接口自带 pool_summary
    tk_list0 = admin.get("/api/v1/admin/tickets").json()["data"]
    assert tk_list0["pool_summary"]["total_capacity"] == 6
    assert tk_list0["pool_summary"]["issued_ticket_count"] == 0
    assert tk_list0["pool_summary"]["available_ticket_count"] == 6

    # 2. 缺少 CSRF 头应被拒绝
    no_csrf = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "余票新同学",
            "student_id": "00239999",
            "email": "leftover@example.com",
            "count": 1,
        },
    )
    assert no_csrf.status_code == 403

    # 3. 给新账号一次分配 3 张余票（保留前导零，且立即入队登录凭证邮件）
    r1 = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "余票新同学",
            "student_id": "00239999",
            "email": "leftover@example.com",
            "count": 3,
            "send_mail": True,
            "reason": "余票补发测试",
        },
        headers=csrf_headers,
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()["data"]
    assert d1["created_new_user"] is True
    assert d1["mail_queued"] is True
    assert d1["count"] == 3
    assert len(set(d1["ticket_nos"])) == 3
    assert d1["user"]["student_id"] == "00239999"
    assert d1["pool_summary"]["issued_ticket_count"] == 3
    assert d1["pool_summary"]["available_ticket_count"] == 3

    # 4. 给同一学号再追加 2 张余票（允许一人多张，不重置凭证、不重复发初始邮件）
    r2 = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "余票新同学",
            "student_id": "00239999",
            "email": "leftover@example.com",
            "count": 2,
            "send_mail": True,
            "reason": "再次追加余票",
        },
        headers=csrf_headers,
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()["data"]
    assert d2["created_new_user"] is False
    assert d2["mail_queued"] is False
    assert d2["count"] == 2
    assert len(set(d1["ticket_nos"]) | set(d2["ticket_nos"])) == 5
    assert d2["pool_summary"]["issued_ticket_count"] == 5
    assert d2["pool_summary"]["available_ticket_count"] == 1

    # 5. 同化学号但姓名不一致应被拦截
    r_mismatch = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "错误姓名",
            "student_id": "00239999",
            "email": "leftover@example.com",
            "count": 1,
        },
        headers=csrf_headers,
    )
    assert r_mismatch.status_code == 409
    assert r_mismatch.json()["code"] == "USER_NAME_MISMATCH"

    # 6. 超出当前剩余余票（剩 1 张却要 2 张）应被拦截
    r_over = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "另一位同学",
            "student_id": "20238888",
            "email": "other@example.com",
            "count": 2,
        },
        headers=csrf_headers,
    )
    assert r_over.status_code == 409
    assert r_over.json()["code"] == "INSUFFICIENT_TICKET_POOL"

    # 7. Excel 批量导入也允许给已发过票的同一学号继续叠加分配最后 1 张余票
    xlsx_dup = make_excel_bytes([["余票新同学", "00239999", "leftover@example.com"]])
    up_dup = admin.post(
        "/api/v1/admin/imports",
        files={
            "file": (
                "dup.xlsx",
                xlsx_dup,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=csrf_headers,
    )
    assert up_dup.status_code == 200
    assert up_dup.json()["data"]["can_commit"] is True
    assert up_dup.json()["data"]["error_count"] == 0
    commit_dup = admin.post(
        f"/api/v1/admin/imports/{up_dup.json()['data']['id']}/commit",
        headers=csrf_headers,
    )
    assert commit_dup.status_code == 200
    assert commit_dup.json()["data"]["issued_count"] == 1
    tk_list_final = admin.get("/api/v1/admin/tickets").json()["data"]
    assert tk_list_final["pool_summary"]["issued_ticket_count"] == 6
    assert tk_list_final["pool_summary"]["available_ticket_count"] == 0


