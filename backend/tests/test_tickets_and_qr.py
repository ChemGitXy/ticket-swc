from __future__ import annotations

import re

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.worker import run_worker_cycle
from tests.conftest import login_as_admin, make_excel_bytes, read_sandbox_mails


def decode_qr_from_png(png_bytes: bytes) -> str:
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    assert img is not None, "PNG 解码失败"
    detector = cv2.QRCodeDetector()
    decoded_text, _, _ = detector.detectAndDecode(img)
    return decoded_text


def test_ticket_rendering_qr_decoding_access_control_and_revoke(app):
    admin = TestClient(app)
    admin_csrf = login_as_admin(admin)

    xlsx = make_excel_bytes(
        [
            ["陈晓宇", "00202308", "chen@example.com"],
            ["林思远", "20230099", "lin@example.com"],
        ]
    )
    b_id = admin.post(
        "/api/v1/admin/imports",
        files={"file": ("t.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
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

    c_chen = TestClient(app)
    c_lin = TestClient(app)

    c_chen.post(
        "/api/v1/auth/login",
        json={"name": "陈晓宇", "student_id": "00202308", "credential": creds["00202308"]},
    )
    c_lin.post(
        "/api/v1/auth/login",
        json={"name": "林思远", "student_id": "20230099", "credential": creds["20230099"]},
    )

    chen_tickets = c_chen.get("/api/v1/tickets").json()["data"]["items"]
    assert len(chen_tickets) == 1
    tk = chen_tickets[0]
    ticket_id = tk["id"]
    ticket_no = tk["ticket_no"]
    assert len(ticket_no) == 4

    # 默认策略为“转票截止后开放二维码”：转票截止前图片不含二维码，防止旧码截图外流
    detail_before = c_chen.get(f"/api/v1/tickets/{ticket_id}").json()["data"]
    assert detail_before["is_qr_available"] is False
    locked_img_resp = c_chen.get(f"/api/v1/tickets/{ticket_id}/image")
    assert locked_img_resp.status_code == 200
    assert decode_qr_from_png(locked_img_resp.content) == ""

    # 管理员将二维码开放策略设为立即开放（或到达转票截止时间）后，渲染完整电子票 PNG 并用 OpenCV 实测解码二维码三元组（AC06）
    unlock_resp = admin.patch(
        "/api/v1/admin/event",
        json={"qr_display_mode": "always"},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert unlock_resp.status_code == 200
    detail_after = c_chen.get(f"/api/v1/tickets/{ticket_id}").json()["data"]
    assert detail_after["is_qr_available"] is True

    img_resp = c_chen.get(f"/api/v1/tickets/{ticket_id}/image")
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/png"
    assert "no-store" in img_resp.headers["cache-control"]

    qr_text = decode_qr_from_png(img_resp.content)
    assert qr_text == f"陈晓宇,00202308,{ticket_no}"

    # 非持票人林思远访问陈晓宇的票详情或票面图片必须返回 404（AC15）
    assert c_lin.get(f"/api/v1/tickets/{ticket_id}").status_code == 404
    assert c_lin.get(f"/api/v1/tickets/{ticket_id}/image").status_code == 404

    # 管理员撤销异常票后，图片不再可用（FR-08）
    rev_resp = admin.post(
        f"/api/v1/admin/tickets/{ticket_id}/revoke",
        json={"reason": "核实退票收回", "confirm": True},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert rev_resp.status_code == 200

    revoked_img = c_chen.get(f"/api/v1/tickets/{ticket_id}/image")
    assert revoked_img.status_code == 409
    assert revoked_img.json()["code"] == "TICKET_REVOKED"
