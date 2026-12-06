from __future__ import annotations

import asyncio
import io
import json
import re
import statistics
import time
from pathlib import Path
from typing import Any

import httpx
from openpyxl import Workbook

BASE_URL = "http://127.0.0.1:8080"


def _make_roster_bytes(students: list[tuple[str, str, str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["姓名", "学号", "邮箱"])
    for r_i, (n, sid, em) in enumerate(students, start=2):
        for c_i, v in enumerate((n, sid, em), start=1):
            cell = ws.cell(row=r_i, column=c_i, value=v)
            cell.number_format = "@"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def _summarize(name: str, latencies_ms: list[float], errors: int, duration_s: float) -> dict[str, Any]:
    s = sorted(latencies_ms)
    total = len(s) + errors
    return {
        "scenario": name,
        "total_requests": total,
        "succeeded": len(s),
        "failed": errors,
        "error_rate_pct": round((errors * 100.0 / total), 3) if total else 0.0,
        "rps": round(total / max(0.001, duration_s), 2),
        "p50_ms": _percentile(s, 50),
        "p95_ms": _percentile(s, 95),
        "p99_ms": _percentile(s, 99),
        "mean_ms": round(statistics.mean(s), 2) if s else 0.0,
    }


async def run_load_benchmark(
    *,
    student_Accounts: list[dict[str, str]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    limits = httpx.Limits(max_connections=120, max_keepalive_connections=80)

    # 1. 集中登录与获取会话基准（受 Nginx/应用限流保护，模拟多不同来源 IP 正常登录请求）
    login_latencies: list[float] = []
    login_errors = 0
    sessions: list[tuple[dict[str, str], str, dict[str, str]]] = []
    sem_login = asyncio.Semaphore(16)

    async def login_one(idx: int, acct: dict[str, str]) -> None:
        nonlocal login_errors
        fake_ip = f"10.24.{idx // 200}.{(idx % 200) + 10}"
        async with sem_login:
            async with httpx.AsyncClient(base_url=BASE_URL, timeout=15.0) as client:
                t0 = time.perf_counter()
                r = await client.post(
                    "/api/v1/auth/login",
                    json=acct,
                    headers={"X-Forwarded-For": fake_ip, "X-Real-IP": fake_ip},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                if r.status_code == 200:
                    login_latencies.append(dt)
                    csrf = r.json()["data"]["csrf_token"]
                    sessions.append((dict(client.cookies), csrf, acct))
                else:
                    login_errors += 1

    t_start = time.perf_counter()
    await asyncio.gather(*(login_one(i, a) for i, a in enumerate(student_Accounts)))
    results.append(_summarize("集中学生登录 (Argon2id + Redis单会话)", login_latencies, login_errors, time.perf_counter() - t_start))

    # 2. 高并发查票 API 压测（模拟活动开场前集中打开票夹查询，共 600 次请求，60 并发协程）
    query_latencies: list[float] = []
    query_errors = 0
    ticket_ids_by_session: list[tuple[dict[str, str], str, str, str]] = []
    sem_query = asyncio.Semaphore(60)

    async with httpx.AsyncClient(base_url=BASE_URL, limits=limits, timeout=15.0) as shared_client:
        async def query_tickets_task(i: int) -> None:
            nonlocal query_errors
            cookies, csrf, acct = sessions[i % len(sessions)]
            fake_ip = f"10.25.{i // 200}.{(i % 200) + 10}"
            async with sem_query:
                t0 = time.perf_counter()
                r = await shared_client.get(
                    "/api/v1/tickets",
                    cookies=cookies,
                    headers={"X-Forwarded-For": fake_ip, "X-Real-IP": fake_ip},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                if r.status_code == 200:
                    query_latencies.append(dt)
                    items = r.json()["data"]["items"]
                    if i < len(sessions) and items:
                        ticket_ids_by_session.append((cookies, csrf, items[0]["id"], fake_ip))
                else:
                    query_errors += 1

        t_q = time.perf_counter()
        await asyncio.gather(*(query_tickets_task(i) for i in range(600)))
        results.append(_summarize("集中票务列表查询 (60并发 / 600请求)", query_latencies, query_errors, time.perf_counter() - t_q))

        # 3. 电子票高清 PNG 首次冷渲染 vs 热缓存读取
        cold_latencies: list[float] = []
        cold_errors = 0
        sem_img = asyncio.Semaphore(30)

        async def fetch_img(entry: tuple[dict[str, str], str, str, str], bucket: list[float]) -> bool:
            cookies, _csrf, tk_id, fake_ip = entry
            async with sem_img:
                t0 = time.perf_counter()
                r = await shared_client.get(
                    f"/api/v1/tickets/{tk_id}/image",
                    cookies=cookies,
                    headers={"X-Forwarded-For": fake_ip, "X-Real-IP": fake_ip},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                if r.status_code == 200 and len(r.content) > 10_000:
                    bucket.append(dt)
                    return True
                return False

        t_cold = time.perf_counter()
        cold_oks = await asyncio.gather(*(fetch_img(e, cold_latencies) for e in ticket_ids_by_session))
        cold_errors = sum(1 for ok in cold_oks if not ok)
        results.append(_summarize("电子票高清PNG首次合成 (冷缓存)", cold_latencies, cold_errors, time.perf_counter() - t_cold))

        hot_latencies: list[float] = []
        t_hot = time.perf_counter()
        hot_oks = await asyncio.gather(
            *(fetch_img(ticket_ids_by_session[i % len(ticket_ids_by_session)], hot_latencies) for i in range(300))
        )
        hot_errors = sum(1 for ok in hot_oks if not ok)
        results.append(_summarize("电子票高清PNG集中读取 (热缓存 / 300请求)", hot_latencies, hot_errors, time.perf_counter() - t_hot))

        # 4. 正常并发发起转票与取消闭环压测
        tr_latencies: list[float] = []
        tr_errors = 0
        subset = ticket_ids_by_session[:25]

        async def transfer_and_cancel(idx: int, entry: tuple[dict[str, str], str, str, str]) -> None:
            nonlocal tr_errors
            cookies, csrf, tk_id, fake_ip = entry
            t0 = time.perf_counter()
            r1 = await shared_client.post(
                f"/api/v1/tickets/{tk_id}/transfers",
                cookies=cookies,
                headers={"X-CSRF-Token": csrf, "X-Forwarded-For": fake_ip, "X-Real-IP": fake_ip},
                json={"target_name": f"受让人{idx}", "target_student_id": f"202699{idx:02d}"},
            )
            dt1 = (time.perf_counter() - t0) * 1000.0
            if r1.status_code != 200:
                tr_errors += 1
                return
            tr_latencies.append(dt1)
            tr_id = r1.json()["data"]["transfer"]["id"]

            t1 = time.perf_counter()
            r2 = await shared_client.post(
                f"/api/v1/transfers/{tr_id}/cancel",
                cookies=cookies,
                headers={"X-CSRF-Token": csrf, "X-Forwarded-For": fake_ip, "X-Real-IP": fake_ip},
            )
            dt2 = (time.perf_counter() - t1) * 1000.0
            if r2.status_code == 200:
                tr_latencies.append(dt2)
            else:
                tr_errors += 1

        t_tr = time.perf_counter()
        await asyncio.gather(*(transfer_and_cancel(i, e) for i, e in enumerate(subset)))
        results.append(_summarize("并发单张转票发起与取消事务", tr_latencies, tr_errors, time.perf_counter() - t_tr))

    return results


def main() -> None:
    import subprocess

    docker_exe = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
    repo_root = Path(__file__).resolve().parents[1]

    # 使用管理员导入 60 名压测虚拟学生（沙箱发信，绝不连接真实 SMTP）
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as admin_client:
        r_login = admin_client.post(
            "/api/v1/admin/auth/login",
            json={"username": "admin", "password": "AdminE2E#2027"},
        )
        r_login.raise_for_status()
        admin_csrf = r_login.json()["data"]["csrf_token"]

        tag = int(time.time()) % 100000
        roster = [
            (f"压测同学{i}", f"29{tag}{i:03d}", f"perf_{tag}_{i}@example.com")
            for i in range(60)
        ]
        xlsx_bytes = _make_roster_bytes(roster)
        r_up = admin_client.post(
            "/api/v1/admin/imports",
            files={"file": ("perf.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers={"X-CSRF-Token": admin_csrf},
        )
        r_up.raise_for_status()
        batch_id = r_up.json()["data"]["id"]

        admin_client.post(
            f"/api/v1/admin/imports/{batch_id}/commit",
            headers={"X-CSRF-Token": admin_csrf},
        ).raise_for_status()

        admin_client.post(
            "/api/v1/admin/mail/send",
            json={"confirm": True},
            headers={"X-CSRF-Token": admin_csrf},
        ).raise_for_status()

    # 等待沙箱邮件全部消费生成
    time.sleep(4.0)
    extract_py = (
        "import glob, json, re; "
        "res = {}; "
        "[res.update({d['recipient']: re.search(r'登录凭证：(\\S+)', d['text_body']).group(1)}) "
        "for f in glob.glob('/var/lib/event-ticket/sandbox_mail/*.json') "
        "for d in [json.load(open(f, encoding='utf-8'))] if f'perf_" + str(tag) + "_' in d.get('recipient','')]; "
        "print(json.dumps(res))"
    )
    out = subprocess.check_output(
        [docker_exe, "compose", "exec", "-T", "api", "python3", "-c", extract_py],
        cwd=str(repo_root),
        text=True,
    )
    cred_map: dict[str, str] = json.loads(out.strip())

    accounts = [
        {"name": name, "student_id": sid, "credential": cred_map[email]}
        for (name, sid, email) in roster
        if email in cred_map
    ]
    assert len(accounts) == 60, f"仅收集到 {len(accounts)} 个测试账号凭证"

    summary = asyncio.run(run_load_benchmark(student_Accounts=accounts))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
