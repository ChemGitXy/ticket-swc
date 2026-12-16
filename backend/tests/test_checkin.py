from __future__ import annotations

import io
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.db.session import get_session_factory
from app.modules.checkin.service import verify_ticket_checkin
from tests.conftest import login_as_admin


def test_online_checkin_full_workflow_and_passcode_invalidation(app):
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)
    admin_headers = {"X-CSRF-Token": admin_csrf}

    # 1. 手动发放 2 张票给两位学生（保留前导零）
    r1 = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "检票甲",
            "student_id": "00231001",
            "email": "chk1@example.com",
            "count": 1,
            "send_mail": False,
        },
        headers=admin_headers,
    )
    assert r1.status_code == 200
    tno1 = r1.json()["data"]["ticket_nos"][0]

    r2 = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "检票乙",
            "student_id": "20231002",
            "email": "chk2@example.com",
            "count": 1,
            "send_mail": False,
        },
        headers=admin_headers,
    )
    assert r2.status_code == 200
    tno2 = r2.json()["data"]["ticket_nos"][0]

    # 2. 检票未开启时，志愿者无法登录
    staff = TestClient(app)
    r_disabled = staff.post(
        "/api/v1/checkin/login",
        json={"operator_name": "1号门-小李", "passcode": "Checkin2027!"},
    )
    assert r_disabled.status_code == 403
    assert r_disabled.json()["code"] == "CHECKIN_DISABLED"

    # 3. 管理员开启在线检票并设置志愿者口令
    ev = admin.patch(
        "/api/v1/admin/event",
        json={"checkin_enabled": True, "checkin_passcode": "Checkin2027!"},
        headers=admin_headers,
    )
    assert ev.status_code == 200
    assert ev.json()["data"]["checkin_enabled"] is True
    assert ev.json()["data"]["checkin_passcode_configured"] is True

    # 4. 错误口令被拦截，正确口令登录成功
    r_bad_pw = staff.post(
        "/api/v1/checkin/login",
        json={"operator_name": "1号门-小李", "passcode": "WrongPass!"},
    )
    assert r_bad_pw.status_code == 401

    r_login = staff.post(
        "/api/v1/checkin/login",
        json={"operator_name": "1号门-小李", "passcode": "Checkin2027!"},
    )
    assert r_login.status_code == 200
    staff_csrf = r_login.json()["data"]["csrf_token"]
    staff_headers = {"X-CSRF-Token": staff_csrf}

    # 5. 扫码枪核验（带 BOM 与全角逗号容错）
    req_id_1 = str(uuid.uuid4())
    v1 = staff.post(
        "/api/v1/checkin/verify",
        json={
            "payload": f"\ufeff00231001，{tno1}",
            "request_id": req_id_1,
        },
        headers=staff_headers,
    )
    assert v1.status_code == 200
    d1 = v1.json()["data"]
    assert d1["result"] == "success"
    assert d1["ticket"]["ticket_no"] == tno1
    assert d1["ticket"]["checked_in_by"] == "1号门-小李"
    assert d1["stats"]["checked_in_count"] == 1
    assert d1["stats"]["unchecked_count"] == 1

    # 6. 同 request_id 重试 -> already_processed；换票复用同 request_id -> request_mismatch
    v1_retry = staff.post(
        "/api/v1/checkin/verify",
        json={"payload": f"00231001,{tno1}", "request_id": req_id_1},
        headers=staff_headers,
    )
    assert v1_retry.json()["data"]["result"] == "already_processed"

    v1_mismatch = staff.post(
        "/api/v1/checkin/verify",
        json={"payload": f"20231002,{tno2}", "request_id": req_id_1},
        headers=staff_headers,
    )
    assert v1_mismatch.json()["data"]["result"] == "request_mismatch"

    # 7. 新 request_id 重复扫已检票 -> already_checked_in
    v1_dup = staff.post(
        "/api/v1/checkin/verify",
        json={"payload": f"00231001,{tno1}", "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v1_dup.json()["data"]["result"] == "already_checked_in"

    # 8. 学号不匹配（转票前旧截图） -> not_found
    v_wrong_sid = staff.post(
        "/api/v1/checkin/verify",
        json={"payload": f"99999999,{tno2}", "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v_wrong_sid.json()["data"]["result"] == "not_found"

    # 9. 管理员在后台对第二张票执行一键检票（标记为 ADMIN 管理员检票），并验证两种来源区分与导出
    tk_unchecked = admin.get("/api/v1/admin/tickets?valid_only=true&checked_in=false").json()["data"]
    assert tk_unchecked["total"] == 1
    tk2_id = tk_unchecked["items"][0]["id"]

    batch_resp = admin.post(
        "/api/v1/admin/tickets/batch-checkin",
        json={"ticket_ids": [tk2_id]},
        headers=admin_headers,
    )
    assert batch_resp.status_code == 200
    assert batch_resp.json()["data"]["checked_in_count"] == 1

    tk_station = admin.get("/api/v1/admin/tickets?valid_only=true&checkin_source=STATION").json()["data"]
    assert tk_station["total"] == 1
    assert tk_station["items"][0]["checkin_source"] == "STATION"
    tk1_id = tk_station["items"][0]["id"]

    tk_admin_chk = admin.get("/api/v1/admin/tickets?valid_only=true&checkin_source=ADMIN").json()["data"]
    assert tk_admin_chk["total"] == 1
    assert tk_admin_chk["items"][0]["checkin_source"] == "ADMIN"

    exp_checked = admin.get("/api/v1/admin/export/tickets?checked_in_only=true")
    assert exp_checked.status_code == 200
    assert (
        exp_checked.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert ".xlsx" in exp_checked.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(exp_checked.content))
    assert wb.sheetnames == ["门票名单"]
    ws = wb["门票名单"]
    assert ws.freeze_panes == "A2"
    assert [ws.cell(1, 1).value, ws.cell(1, 2).value] == ["学号", "票号"]
    assert str(ws.cell(1, 1).fill.start_color.rgb).upper().endswith("C00000")
    assert str(ws.cell(1, 2).fill.start_color.rgb).upper().endswith("C00000")
    assert ws.cell(2, 1).number_format == "@"
    assert ws.cell(2, 2).number_format == "@"
    expected_data = sorted(
        [
            ["00231001", tno1],
            ["20231002", tno2],
        ],
        key=lambda row: row[1],
    )
    actual_rows = [[ws.cell(r, 1).value, ws.cell(r, 2).value] for r in range(2, ws.max_row + 1)]
    assert actual_rows == expected_data

    # 10. 管理员撤销检票后允许重新检票，且检票台手动输入不带前导零或带 NO. 前缀均可自动补零核验
    undo_resp = admin.post(
        f"/api/v1/admin/tickets/{tk1_id}/undo-checkin",
        json={"reason": "测试误扫撤销", "confirm": True},
        headers=admin_headers,
    )
    assert undo_resp.status_code == 200
    assert undo_resp.json()["data"]["checked_in"] is False

    v_bad_manual_sid = staff.post(
        "/api/v1/checkin/verify",
        json={"student_id": "231001", "ticket_no": tno1, "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v_bad_manual_sid.json()["data"]["result"] == "invalid_payload"

    v_bad_manual_tno = staff.post(
        "/api/v1/checkin/verify",
        json={"student_id": "00231001", "ticket_no": "ABC", "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v_bad_manual_tno.json()["data"]["result"] == "invalid_payload"

    unpadded_tno1 = f"NO.{int(tno1)}"
    v_manual_autopad = staff.post(
        "/api/v1/checkin/verify",
        json={"student_id": "\u200b00231001", "ticket_no": unpadded_tno1, "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v_manual_autopad.json()["data"]["result"] == "success"
    assert v_manual_autopad.json()["data"]["ticket"]["ticket_no"] == tno1

    # 11. 管理员重置口令后，旧志愿者会话立即失效
    admin.patch(
        "/api/v1/admin/event",
        json={"checkin_passcode": "NewPass2027!"},
        headers=admin_headers,
    )
    v_after_reset = staff.post(
        "/api/v1/checkin/verify",
        json={"student_id": "00231001", "ticket_no": tno1, "request_id": str(uuid.uuid4())},
        headers=staff_headers,
    )
    assert v_after_reset.status_code == 401


def test_postgresql_concurrent_dual_gate_checkin_race(app):
    """验证真实 PostgreSQL 行级锁：两个入口同时扫同一张票，严格只有一个成功。"""
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)
    admin_headers = {"X-CSRF-Token": admin_csrf}

    admin.patch(
        "/api/v1/admin/event",
        json={"checkin_enabled": True, "checkin_passcode": "RacePass2027!"},
        headers=admin_headers,
    )
    r = admin.post(
        "/api/v1/admin/tickets/manual-issue",
        json={
            "name": "并发检票测试",
            "student_id": "20239001",
            "email": "race_chk@example.com",
            "count": 1,
            "send_mail": False,
        },
        headers=admin_headers,
    )
    assert r.status_code == 200
    tno = r.json()["data"]["ticket_nos"][0]

    def _gate_scan(gate_name: str) -> str:
        with get_session_factory()() as db:
            res = verify_ticket_checkin(
                db,
                operator_name=gate_name,
                actor_type="STAFF",
                actor_id=gate_name,
                payload=f"20239001,{tno}",
                student_id=None,
                ticket_no=None,
                request_id=str(uuid.uuid4()),
            )
            return res["result"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_gate_scan, "1号门-A")
        f2 = pool.submit(_gate_scan, "2号门-B")
        results = sorted([f1.result(), f2.result()])

    assert results == ["already_checked_in", "success"]
