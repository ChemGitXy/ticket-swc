from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes, read_sandbox_mails


def _seed_single_student_via_import(app) -> tuple[str, str, str]:
    admin_client = TestClient(app)
    csrf = login_as_admin(admin_client)
    xlsx = make_excel_bytes([["张三", "00230001", "zhangsan@example.com"]])
    r_up = admin_client.post(
        "/api/v1/admin/imports",
        files={"file": ("roster.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_up.status_code == 200
    batch_id = r_up.json()["data"]["id"]

    r_commit = admin_client.post(
        f"/api/v1/admin/imports/{batch_id}/commit",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_commit.status_code == 200

    r_send = admin_client.post(
        "/api/v1/admin/mail/send",
        json={"confirm": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_send.status_code == 200
    run_worker_cycle(respect_rate_limit=False)

    mails = read_sandbox_mails()
    assert len(mails) == 1
    m = re.search(r"登录凭证：(\S+)", mails[0]["text_body"])
    assert m is not None
    return "张三", "00230001", m.group(1)


def test_student_login_session_replacement_and_csrf(app):
    name, sid, cred = _seed_single_student_via_import(app)

    c1 = TestClient(app)
    c2 = TestClient(app)

    # 错误凭证与不存在学号均返回一致错误提示
    bad1 = c1.post(
        "/api/v1/auth/login",
        json={"name": name, "student_id": sid, "credential": "wrong_cred_12345"},
    )
    bad2 = c1.post(
        "/api/v1/auth/login",
        json={"name": "不存在", "student_id": "99999999", "credential": "wrong_cred_12345"},
    )
    assert bad1.status_code == 401
    assert bad2.status_code == 401
    assert bad1.json()["message"] == bad2.json()["message"]

    # 正常登录会话 1
    ok1 = c1.post(
        "/api/v1/auth/login",
        json={"name": name, "student_id": sid, "credential": cred},
    )
    assert ok1.status_code == 200
    csrf1 = ok1.json()["data"]["csrf_token"]
    assert c1.get("/api/v1/auth/me").status_code == 200

    # 新会话替换旧会话（AC04）
    ok2 = c2.post(
        "/api/v1/auth/login",
        json={"name": name, "student_id": sid, "credential": cred},
    )
    assert ok2.status_code == 200
    csrf2 = ok2.json()["data"]["csrf_token"]

    old_me = c1.get("/api/v1/auth/me")
    assert old_me.status_code == 401
    assert old_me.json()["code"] in {"SESSION_EXPIRED", "SESSION_REPLACED"}
    assert c2.get("/api/v1/auth/me").status_code == 200

    # 缺少 CSRF 令牌或跨站 Origin 的写操作被拒绝
    no_csrf = c2.post("/api/v1/auth/logout")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "CSRF_INVALID"

    evil_origin = c2.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf2, "Origin": "https://evil.example.org"},
    )
    assert evil_origin.status_code == 403
    assert evil_origin.json()["code"] == "ORIGIN_FORBIDDEN"

    # 普通学生访问管理端接口被 403 拒绝（AC15）
    forbid_resp = c2.get("/api/v1/admin/dashboard")
    assert forbid_resp.status_code == 403

    # 正常携带 CSRF 注销
    out_resp = c2.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    assert out_resp.status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 401
    _ = csrf1


def test_login_rate_limit_and_admin_credential_reset(app):
    name, sid, old_cred = _seed_single_student_via_import(app)

    student_client = TestClient(app)
    r_login = student_client.post(
        "/api/v1/auth/login",
        json={"name": name, "student_id": sid, "credential": old_cred},
    )
    assert r_login.status_code == 200

    # 管理员重置该学生凭证并修正邮箱后，旧会话与旧凭证立即失效
    admin_client = TestClient(app)
    admin_csrf = login_as_admin(admin_client)
    users_resp = admin_client.get("/api/v1/admin/users", params={"keyword": sid})
    user_id = users_resp.json()["data"]["items"][0]["id"]

    reset_resp = admin_client.post(
        f"/api/v1/admin/users/{user_id}/reset-credential",
        json={
            "reason": "学生本人持学生证到现场核实重置",
            "confirm": True,
            "email": "zhangsan_new@example.com",
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert reset_resp.status_code == 200

    # 原会话立即失效
    assert student_client.get("/api/v1/tickets").status_code == 401

    # 原凭证无法再登录
    assert (
        student_client.post(
            "/api/v1/auth/login",
            json={"name": name, "student_id": sid, "credential": old_cred},
        ).status_code
        == 401
    )

    # Worker 发出重置邮件，新凭证可正常登录
    run_worker_cycle(respect_rate_limit=False)
    mails = [m for m in read_sandbox_mails() if m["recipient"] == "zhangsan_new@example.com"]
    assert len(mails) == 1
    new_cred = re.search(r"登录凭证：(\S+)", mails[0]["text_body"]).group(1)
    assert new_cred != old_cred

    relogin = student_client.post(
        "/api/v1/auth/login",
        json={"name": name, "student_id": sid, "credential": new_cred},
    )
    assert relogin.status_code == 200

    # 触发账号登录限流（同一 IP + 学号超过 8 次）
    attacker = TestClient(app)
    statuses = []
    for _ in range(10):
        resp = attacker.post(
            "/api/v1/auth/login",
            json={"name": "任意", "student_id": "20239999", "credential": "bad_cred"},
        )
        statuses.append(resp.status_code)
    assert 429 in statuses
