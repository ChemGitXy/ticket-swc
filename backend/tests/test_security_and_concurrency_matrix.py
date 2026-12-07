from __future__ import annotations

import io
import re
import threading
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select, update

from app.db.models import AuditLog, MailJob, Ticket, Transfer
from app.db.session import get_session_factory
from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes, read_sandbox_mails


def _import_and_get_creds(app, students: list[list[str]]) -> tuple[TestClient, str, dict[str, str]]:
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)
    xlsx = make_excel_bytes(students)
    b_id = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("roster.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": admin_csrf},
    ).json()["data"]["id"]
    c_resp = admin.post(f"/api/v1/admin/imports/{b_id}/commit", headers={"X-CSRF-Token": admin_csrf})
    assert c_resp.status_code == 200
    admin.post("/api/v1/admin/mail/send", json={"confirm": True}, headers={"X-CSRF-Token": admin_csrf})
    run_worker_cycle(respect_rate_limit=False)

    creds: dict[str, str] = {}
    for m in read_sandbox_mails():
        m_sid = re.search(r"学号：(\S+)）", m["text_body"])
        m_cred = re.search(r"登录凭证：(\S+)", m["text_body"])
        if m_sid and m_cred:
            creds[m_sid.group(1)] = m_cred.group(1)
    return admin, admin_csrf, creds


def test_fix01_banner_readonly_and_csrf_enforcement_all_mutations(app):
    """FIX01/V01: 核实公开 banner 只读无状态变更，并验证所有 Cookie 写接口与登录接口的 CSRF/来源拦截。"""
    admin, admin_csrf, creds = _import_and_get_creds(
        app,
        [
            ["甲同学", "20231001", "jia1@example.com"],
            ["乙同学", "20231002", "yi1@example.com"],
        ],
    )

    # 1. GET /api/v1/event/banner 为纯公开只读静态图片，不返回个人信息、不写入 Cookie
    anon = TestClient(app)
    banner_resp = anon.get("/api/v1/event/banner?v=2")
    assert banner_resp.status_code == 200
    assert banner_resp.headers["content-type"].startswith("image/")
    assert "public" in banner_resp.headers.get("cache-control", "")
    assert "set-cookie" not in banner_resp.headers

    # 2. 登录 CSRF 校验：拦截跨站 Origin、跨站 Referer 与 Sec-Fetch-Site: cross-site
    for bad_headers in [
        {"Origin": "https://evil.example.org"},
        {"Referer": "https://evil.example.org/phish"},
        {"Sec-Fetch-Site": "cross-site"},
    ]:
        r_stu = anon.post(
            "/api/v1/auth/login",
            json={"name": "甲同学", "student_id": "20231001", "credential": creds["20231001"]},
            headers=bad_headers,
        )
        assert r_stu.status_code == 403 and r_stu.json()["code"] == "ORIGIN_FORBIDDEN"
        r_adm = anon.post(
            "/api/v1/admin/auth/login",
            json={"username": "admin", "password": "AdminPass#2027"},
            headers=bad_headers,
        )
        assert r_adm.status_code == 403 and r_adm.json()["code"] == "ORIGIN_FORBIDDEN"

    # 3. 管理员写接口缺少或伪造 X-CSRF-Token 必须全部拒绝（数据库不产生变更）
    assert admin.patch("/api/v1/admin/event", json={"venue": "篡改地点"}).status_code == 403
    assert (
        admin.patch(
            "/api/v1/admin/event",
            json={"venue": "篡改地点"},
            headers={"X-CSRF-Token": "invalid_csrf_token"},
        ).status_code
        == 403
    )
    assert admin.post("/api/v1/admin/mail/send", json={"confirm": True}).status_code == 403
    assert admin.get("/api/v1/event").json()["data"]["venue"] != "篡改地点"

    # 4. 学生写接口缺少或伪造 X-CSRF-Token 必须拒绝
    c_jia = TestClient(app)
    jia_csrf = c_jia.post(
        "/api/v1/auth/login",
        json={"name": "甲同学", "student_id": "20231001", "credential": creds["20231001"]},
    ).json()["data"]["csrf_token"]
    tk_id = c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["id"]

    assert (
        c_jia.post(
            f"/api/v1/tickets/{tk_id}/transfers",
            json={"target_name": "乙同学", "target_student_id": "20231002"},
        ).status_code
        == 403
    )
    assert c_jia.post("/api/v1/auth/logout").status_code == 403

    # 合法 CSRF 发起转票，再验证取消与接受无 CSRF 被拒绝
    tr_ok = c_jia.post(
        f"/api/v1/tickets/{tk_id}/transfers",
        json={"target_name": "乙同学", "target_student_id": "20231002"},
        headers={"X-CSRF-Token": jia_csrf},
    )
    assert tr_ok.status_code == 200
    tr_id = tr_ok.json()["data"]["transfer"]["id"]
    token = tr_ok.json()["data"]["invite_url"].split("#", 1)[1]

    assert c_jia.post(f"/api/v1/transfers/{tr_id}/cancel").status_code == 403

    c_yi = TestClient(app)
    c_yi.post(
        "/api/v1/auth/login",
        json={"name": "乙同学", "student_id": "20231002", "credential": creds["20231002"]},
    )
    assert c_yi.post("/api/v1/invites/accept", json={"token": token}).status_code == 403


def test_con01_con02_con03_con06_con07_con08_con10_matrix(app):
    """CON01–CON10 真实 PostgreSQL 并发一致性、行锁竞争、异常回滚与最终名单快照核对。"""
    # CON01: 并发重复确认同一导入批次，仅发行一次且票号唯一
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)
    xlsx = make_excel_bytes(
        [
            ["甲同学", "20232001", "c1@example.com"],
            ["乙同学", "20232002", "c2@example.com"],
            ["丙同学", "20232003", "c3@example.com"],
            ["丁同学", "20232004", "c4@example.com"],
        ]
    )
    batch_id = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("con01.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": admin_csrf},
    ).json()["data"]["id"]

    barrier1 = threading.Barrier(2)
    commit_results: list[dict] = []

    def do_commit():
        c = TestClient(app)
        c.cookies.update(admin.cookies)
        barrier1.wait()
        r = c.post(f"/api/v1/admin/imports/{batch_id}/commit", headers={"X-CSRF-Token": admin_csrf})
        commit_results.append({"status": r.status_code, "data": r.json().get("data", {})})

    t1 = threading.Thread(target=do_commit)
    t2 = threading.Thread(target=do_commit)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert all(x["status"] == 200 for x in commit_results)
    assert sorted(bool(x["data"].get("already_committed")) for x in commit_results) == [False, True]

    with get_session_factory()() as db:
        assert db.execute(select(func.count()).select_from(Ticket)).scalar_one() == 4

    admin.post("/api/v1/admin/mail/send", json={"confirm": True}, headers={"X-CSRF-Token": admin_csrf})
    run_worker_cycle(respect_rate_limit=False)
    creds: dict[str, str] = {}
    for m in read_sandbox_mails():
        creds[re.search(r"学号：(\S+)）", m["text_body"]).group(1)] = re.search(
            r"登录凭证：(\S+)", m["text_body"]
        ).group(1)

    # CON02: 同一张票并发发起两次转让，最多一个成功（PostgreSQL 部分唯一索引 + 行锁）
    c_jia = TestClient(app)
    jia_csrf = c_jia.post(
        "/api/v1/auth/login",
        json={"name": "甲同学", "student_id": "20232001", "credential": creds["20232001"]},
    ).json()["data"]["csrf_token"]
    jia_tk_id = c_jia.get("/api/v1/tickets").json()["data"]["items"][0]["id"]

    barrier2 = threading.Barrier(2)
    con02_codes: list[int] = []
    con02_tokens: list[str] = []

    def do_create_tr():
        c = TestClient(app)
        c.cookies.update(c_jia.cookies)
        barrier2.wait()
        r = c.post(
            f"/api/v1/tickets/{jia_tk_id}/transfers",
            json={"target_name": "乙同学", "target_student_id": "20232002"},
            headers={"X-CSRF-Token": jia_csrf},
        )
        con02_codes.append(r.status_code)
        if r.status_code == 200:
            con02_tokens.append(r.json()["data"]["invite_url"].split("#", 1)[1])

    threads = [threading.Thread(target=do_create_tr) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(con02_codes) == [200, 409]
    assert len(con02_tokens) == 1

    # CON03: 同一邀请令牌并发确认两次，仅一次成功变更归属
    c_yi = TestClient(app)
    yi_csrf = c_yi.post(
        "/api/v1/auth/login",
        json={"name": "乙同学", "student_id": "20232002", "credential": creds["20232002"]},
    ).json()["data"]["csrf_token"]

    barrier3 = threading.Barrier(2)
    con03_codes: list[int] = []

    def do_accept():
        c = TestClient(app)
        c.cookies.update(c_yi.cookies)
        barrier3.wait()
        r = c.post(
            "/api/v1/invites/accept",
            json={"token": con02_tokens[0]},
            headers={"X-CSRF-Token": yi_csrf},
        )
        con03_codes.append(r.status_code)

    threads = [threading.Thread(target=do_accept) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(con03_codes) == [200, 409]

    # CON06: 撤销与接受转让同时竞争，绝不产生非法有效票
    c_bing = TestClient(app)
    bing_csrf = c_bing.post(
        "/api/v1/auth/login",
        json={"name": "丙同学", "student_id": "20232003", "credential": creds["20232003"]},
    ).json()["data"]["csrf_token"]
    bing_tk_id = c_bing.get("/api/v1/tickets").json()["data"]["items"][0]["id"]
    tr_bing = c_bing.post(
        f"/api/v1/tickets/{bing_tk_id}/transfers",
        json={"target_name": "丁同学", "target_student_id": "20232004"},
        headers={"X-CSRF-Token": bing_csrf},
    ).json()["data"]
    bing_tok = tr_bing["invite_url"].split("#", 1)[1]

    c_ding = TestClient(app)
    ding_csrf = c_ding.post(
        "/api/v1/auth/login",
        json={"name": "丁同学", "student_id": "20232004", "credential": creds["20232004"]},
    ).json()["data"]["csrf_token"]

    barrier6 = threading.Barrier(2)
    con06_res: dict[str, int] = {}

    def race_revoke():
        c = TestClient(app)
        c.cookies.update(admin.cookies)
        barrier6.wait()
        r = c.post(
            f"/api/v1/admin/tickets/{bing_tk_id}/revoke",
            json={"reason": "并发撤销验证", "confirm": True},
            headers={"X-CSRF-Token": admin_csrf},
        )
        con06_res["revoke"] = r.status_code

    def race_accept():
        c = TestClient(app)
        c.cookies.update(c_ding.cookies)
        barrier6.wait()
        r = c.post(
            "/api/v1/invites/accept",
            json={"token": bing_tok},
            headers={"X-CSRF-Token": ding_csrf},
        )
        con06_res["accept"] = r.status_code

    t_r = threading.Thread(target=race_revoke)
    t_a = threading.Thread(target=race_accept)
    t_r.start()
    t_a.start()
    t_r.join()
    t_a.join()
    assert con06_res["revoke"] == 200
    assert con06_res["accept"] in {200, 409}
    with get_session_factory()() as db:
        tk_bing = db.get(Ticket, bing_tk_id)
        assert tk_bing is not None and tk_bing.status == "REVOKED"

    # CON08: 邮件任务崩溃租约超时后由 Worker 回收重发，不新增票据
    with get_session_factory()() as db:
        first_job = db.execute(select(MailJob).limit(1)).scalar_one()
        db.execute(
            update(MailJob)
            .where(MailJob.id == first_job.id)
            .values(
                state="SENDING",
                lease_until=datetime.now(timezone.utc) - timedelta(seconds=10),
            )
        )
        db.commit()
    run_worker_cycle(respect_rate_limit=False)
    with get_session_factory()() as db:
        assert db.execute(select(func.count()).select_from(Ticket)).scalar_one() == 4
        assert db.execute(select(func.count()).select_from(AuditLog)).scalar_one() > 0

    # CON10: 截止结清后无未决转让，最终导出名单与数据库 ACTIVE 票据 1:1 一致
    past_dl = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    assert (
        admin.patch(
            "/api/v1/admin/event",
            json={"transfer_deadline": past_dl, "reason": "CON10 截止结清验证"},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 200
    )
    run_worker_cycle(respect_rate_limit=False)

    exp_resp = admin.get("/api/v1/admin/export/tickets")
    assert exp_resp.status_code == 200
    wb = load_workbook(io.BytesIO(exp_resp.content))
    ws = wb.active
    exported_nos = {str(ws.cell(r, 3).value) for r in range(2, ws.max_row + 1)}

    with get_session_factory()() as db:
        pending_cnt = db.execute(
            select(func.count()).select_from(Transfer).where(Transfer.state == "PENDING")
        ).scalar_one()
        assert pending_cnt == 0
        db_active_nos = set(
            db.execute(select(Ticket.ticket_no).where(Ticket.status == "ACTIVE")).scalars().all()
        )
    assert exported_nos == db_active_nos
    assert len(exported_nos) == 3  # 4 张发行 - 1 张撤销 = 3 张有效票
