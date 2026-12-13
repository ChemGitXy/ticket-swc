from __future__ import annotations

import io
import re
import threading
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import update

from app.db.models import Transfer
from app.db.session import get_session_factory
from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes, read_sandbox_mails
from tests.test_tickets_and_qr import decode_qr_from_png


def _setup_two_students(app) -> tuple[dict[str, str], str]:
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)
    xlsx = make_excel_bytes(
        [
            ["甲同学", "20230001", "jia@example.com"],
            ["乙同学", "20230002", "yi@example.com"],
        ]
    )
    b_id = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("init.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": admin_csrf},
    ).json()["data"]["id"]
    admin.post(f"/api/v1/admin/imports/{b_id}/commit", headers={"X-CSRF-Token": admin_csrf})
    admin.post("/api/v1/admin/mail/send", json={"confirm": True}, headers={"X-CSRF-Token": admin_csrf})
    run_worker_cycle(respect_rate_limit=False)

    creds: dict[str, str] = {}
    for m in read_sandbox_mails():
        sid = re.search(r"学号：(\S+)）", m["text_body"]).group(1)
        cred = re.search(r"登录凭证：(\S+)", m["text_body"]).group(1)
        creds[sid] = cred
    return creds, admin_csrf


def test_new_user_accept_existing_user_multi_tickets_and_qr_refresh(app):
    creds, _ = _setup_two_students(app)

    c_jia = TestClient(app)
    jia_csrf = c_jia.post(
        "/api/v1/auth/login",
        json={"name": "甲同学", "student_id": "20230001", "credential": creds["20230001"]},
    ).json()["data"]["csrf_token"]

    jia_tk = c_jia.get("/api/v1/tickets").json()["data"]["items"][0]
    ticket_id = jia_tk["id"]
    ticket_no = jia_tk["ticket_no"]

    # 禁止转给自己
    self_tr = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "甲同学", "target_student_id": "20230001"},
        headers={"X-CSRF-Token": jia_csrf},
    )
    assert self_tr.status_code == 422

    # 1. 发起转让给尚未建号的新同学“丙同学”（AC07）
    tr_resp = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "丙同学", "target_student_id": "00240088"},
        headers={"X-CSRF-Token": jia_csrf},
    )
    assert tr_resp.status_code == 200
    invite_url = tr_resp.json()["data"]["invite_url"]
    token = invite_url.split("#", 1)[1]

    # 同一张票不能重复发起第二个待处理转让
    dup_tr = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "丁同学", "target_student_id": "20240099"},
        headers={"X-CSRF-Token": jia_csrf},
    )
    assert dup_tr.status_code == 409

    # 2. 丙同学打开邀请链接：只读解析不改变状态（同时覆盖同一浏览器残留原登录Cookie的场景）
    c_same_browser = TestClient(app)
    c_same_browser.cookies.update(c_jia.cookies)
    c_bing = TestClient(app)
    res_info = c_bing.post("/api/v1/invites/resolve", json={"token": token}).json()["data"]
    assert res_info["state"] == "PENDING"
    assert res_info["recipient_has_account"] is False
    assert res_info["ticket_no"] == ticket_no

    # 未验证邮箱直接接受会被 401 拦截
    assert c_bing.post("/api/v1/invites/accept", json={"token": token}).status_code == 401

    # 发送邮箱验证码并校验（在带旧学生 Cookie 的同一浏览器中也能正常切换至 VERIFIED_NEW_EMAIL）
    code_resp = c_same_browser.post(
        "/api/v1/invites/email-code",
        json={"token": token, "email": "bing@example.com"},
    )
    assert code_resp.status_code == 200
    run_worker_cycle(respect_rate_limit=False)

    code_mails = [m for m in read_sandbox_mails() if m["recipient"] == "bing@example.com"]
    assert len(code_mails) == 1
    otp = re.search(r"验证码为：(\d{6})", code_mails[0]["text_body"]).group(1)

    ver_resp = c_same_browser.post(
        "/api/v1/invites/verify-email",
        json={"token": token, "email": "bing@example.com", "code": otp},
    )
    assert ver_resp.status_code == 200
    res_after_verify = c_same_browser.post("/api/v1/invites/resolve", json={"token": token}).json()["data"]
    assert res_after_verify["viewer_match_state"] == "VERIFIED_NEW_EMAIL"

    # 确认接收：原子建立账号、变更归属、自动登录并发放长期凭证邮件
    acc_resp = c_same_browser.post("/api/v1/invites/accept", json={"token": token})
    c_bing = c_same_browser
    assert acc_resp.status_code == 200
    acc_data = acc_resp.json()["data"]
    assert acc_data["created_new_account"] is True
    assert acc_data["ticket_no"] == ticket_no
    bing_csrf = acc_data["session"]["csrf_token"]

    # 一次性链接再次使用被 409 拒绝
    assert c_bing.post("/api/v1/invites/accept", json={"token": token}).status_code == 409

    # 原持票人甲同学变为 0 张票，且失去旧票详情与图片访问权限（AC05, AC11）
    assert len(c_jia.get("/api/v1/tickets").json()["data"]["items"]) == 0
    assert c_jia.get(f"/api/v1/tickets/{ticket_id}").status_code == 404
    assert c_jia.get(f"/api/v1/tickets/{ticket_id}/image").status_code == 404
    # 原持票人历史记录可见已转出状态但不含票据访问链接
    jia_hist = c_jia.get("/api/v1/transfers").json()["data"]["outgoing"]
    assert len(jia_hist) == 1 and jia_hist[0]["state"] == "ACCEPTED" and jia_hist[0]["ticket_id"] is None

    # 转票开放期间查看电子票：默认隐藏检票二维码以防旧截图外流
    bing_img = c_bing.get(f"/api/v1/tickets/{ticket_id}/image")
    assert bing_img.status_code == 200
    assert decode_qr_from_png(bing_img.content) == ""

    # 3. 丙同学继续将该票转给已有账号的乙同学：若姓名与系统已有账号登记不符，发起时即被 409 拦截且不泄露库内真名
    tr_mismatch = c_bing.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙写错", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": bing_csrf},
    )
    assert tr_mismatch.status_code == 409
    assert tr_mismatch.json()["code"] == "TARGET_NAME_MISMATCH"
    assert "乙同学" not in tr_mismatch.json()["message"]

    # 填写正确姓名后成功生成转票链接（AC08, AC05 多票持有）
    tr2_resp = c_bing.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": bing_csrf},
    )
    assert tr2_resp.status_code == 200
    token2 = tr2_resp.json()["data"]["invite_url"].split("#", 1)[1]

    # 甲同学冒名尝试接受给乙同学的链接必须被 403 拦截
    assert (
        c_jia.post(
            "/api/v1/invites/accept",
            json={"token": token2},
            headers={"X-CSRF-Token": jia_csrf},
        ).status_code
        == 403
    )

    # 乙同学登录并确认接受，持有 2 张独立电子票
    c_yi = TestClient(app)
    yi_csrf = c_yi.post(
        "/api/v1/auth/login",
        json={"name": "乙同学", "student_id": "20230002", "credential": creds["20230002"]},
    ).json()["data"]["csrf_token"]

    acc2 = c_yi.post(
        "/api/v1/invites/accept",
        json={"token": token2},
        headers={"X-CSRF-Token": yi_csrf},
    )
    assert acc2.status_code == 200

    yi_tickets = c_yi.get("/api/v1/tickets").json()["data"]["items"]
    assert len(yi_tickets) == 2

    # 到达全局转票截止时间后，系统自动向最终持票人开放检票二维码，且二维码三元组已刷新为乙同学（AC11）
    c_admin = TestClient(app)
    adm_csrf = login_as_admin(c_admin)
    past_deadline = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    dl_resp = c_admin.patch(
        "/api/v1/admin/event",
        json={"transfer_deadline": past_deadline, "reason": "转票截止自动解锁二维码测试"},
        headers={"X-CSRF-Token": adm_csrf},
    )
    assert dl_resp.status_code == 200

    for item in yi_tickets:
        raw_png = c_yi.get(f"/api/v1/tickets/{item['id']}/image").content
        assert decode_qr_from_png(raw_png) == f"20230002,{item['ticket_no']}"


def test_cancel_reject_timeout_deadline_and_export(app):
    creds, _ = _setup_two_students(app)

    c_jia = TestClient(app)
    jia_csrf = c_jia.post(
        "/api/v1/auth/login",
        json={"name": "甲同学", "student_id": "20230001", "credential": creds["20230001"]},
    ).json()["data"]["csrf_token"]
    c_yi = TestClient(app)
    yi_csrf = c_yi.post(
        "/api/v1/auth/login",
        json={"name": "乙同学", "student_id": "20230002", "credential": creds["20230002"]},
    ).json()["data"]["csrf_token"]

    ticket_id = c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["id"]

    # 1. 原持票人主动取消（AC09）
    tr1 = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": jia_csrf},
    ).json()["data"]
    tr1_id = tr1["transfer"]["id"]
    tok1 = tr1["invite_url"].split("#", 1)[1]

    assert c_jia.post(f"/api/v1/transfers/{tr1_id}/cancel", headers={"X-CSRF-Token": jia_csrf}).status_code == 200
    assert c_yi.post("/api/v1/invites/accept", json={"token": tok1}, headers={"X-CSRF-Token": yi_csrf}).status_code == 409

    # 2. 接收方主动拒绝（AC09）
    tr2 = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": jia_csrf},
    ).json()["data"]
    tok2 = tr2["invite_url"].split("#", 1)[1]
    assert c_yi.post("/api/v1/invites/reject", json={"token": tok2}, headers={"X-CSRF-Token": yi_csrf}).status_code == 200
    assert c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["status"] == "ACTIVE"

    # 3. 超过 24 小时自动过期（AC09）
    tr3 = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": jia_csrf},
    ).json()["data"]
    tr3_id = tr3["transfer"]["id"]
    tok3 = tr3["invite_url"].split("#", 1)[1]

    with get_session_factory()() as db:
        db.execute(
            update(Transfer)
            .where(Transfer.id == tr3_id)
            .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=5))
        )
        db.commit()

    assert c_yi.post("/api/v1/invites/accept", json={"token": tok3}, headers={"X-CSRF-Token": yi_csrf}).status_code == 409
    assert c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["status"] == "ACTIVE"

    # 4. 截止前导出标记为 TEMPORARY_SNAPSHOT；到达截止时间后自动结清未决转让并导出 FINAL 名单（AC12, AC13）
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)

    snap_exp = admin.get("/api/v1/admin/export/tickets")
    assert snap_exp.status_code == 200
    assert snap_exp.headers["x-export-snapshot-type"] == "TEMPORARY_SNAPSHOT"

    # 发起一笔待处理转票，随后管理员将截止时间调整为过去时刻
    tr4 = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": jia_csrf},
    ).json()["data"]
    tok4 = tr4["invite_url"].split("#", 1)[1]

    past_deadline = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    admin.patch(
        "/api/v1/admin/event",
        json={"transfer_deadline": past_deadline, "reason": "到达转票截止时间"},
        headers={"X-CSRF-Token": admin_csrf},
    )

    # 截止后禁止接受或再次发起转票
    assert c_yi.post("/api/v1/invites/accept", json={"token": tok4}, headers={"X-CSRF-Token": yi_csrf}).status_code == 409
    assert (
        c_jia.post(
            f"/api/v1/tickets/{ticket_id}/transfers",
            json={"target_name": "乙同学", "target_student_id": "20230002"},
            headers={"X-CSRF-Token": jia_csrf},
        ).status_code
        == 409
    )

    # 导出最终有效名单并核验单元格内容（仅包含姓名、学号、票号，不含凭证或二维码）
    final_exp = admin.get("/api/v1/admin/export/tickets")
    assert final_exp.status_code == 200
    assert final_exp.headers["x-export-snapshot-type"] == "FINAL"
    wb = load_workbook(io.BytesIO(final_exp.content))
    ws = wb["有效持票名单"]
    assert [ws.cell(1, c).value for c in range(1, ws.max_column + 1)] == ["姓名", "学号", "票号"]
    assert ws.max_row == 3


def test_postgresql_concurrent_accept_vs_cancel_race(app):
    """在真实 PostgreSQL 行级锁下测试并发接受与取消竞争，确保严格只有一个操作成功（AC10）。"""
    creds, _ = _setup_two_students(app)

    c_jia = TestClient(app)
    jia_csrf = c_jia.post(
        "/api/v1/auth/login",
        json={"name": "甲同学", "student_id": "20230001", "credential": creds["20230001"]},
    ).json()["data"]["csrf_token"]
    c_yi = TestClient(app)
    yi_csrf = c_yi.post(
        "/api/v1/auth/login",
        json={"name": "乙同学", "student_id": "20230002", "credential": creds["20230002"]},
    ).json()["data"]["csrf_token"]

    ticket_id = c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["id"]
    tr_data = c_jia.post(
        f"/api/v1/tickets/{ticket_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20230002"},
        headers={"X-CSRF-Token": jia_csrf},
    ).json()["data"]
    tr_id = tr_data["transfer"]["id"]
    token = tr_data["invite_url"].split("#", 1)[1]

    barrier = threading.Barrier(2)
    results: dict[str, int] = {}

    def do_accept() -> None:
        local_client = TestClient(app)
        local_client.cookies.update(c_yi.cookies)
        barrier.wait()
        resp = local_client.post(
            "/api/v1/invites/accept",
            json={"token": token},
            headers={"X-CSRF-Token": yi_csrf},
        )
        results["accept"] = resp.status_code

    def do_cancel() -> None:
        local_client = TestClient(app)
        local_client.cookies.update(c_jia.cookies)
        barrier.wait()
        resp = local_client.post(
            f"/api/v1/transfers/{tr_id}/cancel",
            headers={"X-CSRF-Token": jia_csrf},
        )
        results["cancel"] = resp.status_code

    t1 = threading.Thread(target=do_accept)
    t2 = threading.Thread(target=do_cancel)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    codes = sorted(results.values())
    assert codes == [200, 409], f"并发竞争结果异常: {results}"

    # 校验最终数据库归属一致性：总票数仍为 2 张，且无 PENDING_TRANSFER 残留
    jia_cnt = len(c_jia.get("/api/v1/tickets").json()["data"]["items"])
    yi_cnt = len(c_yi.get("/api/v1/tickets").json()["data"]["items"])
    assert jia_cnt + yi_cnt == 2
    if results["accept"] == 200:
        assert jia_cnt == 0 and yi_cnt == 2
    else:
        assert jia_cnt == 1 and yi_cnt == 1
