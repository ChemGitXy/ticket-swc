from __future__ import annotations

import io
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, text

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://ticket_app:local_dev_db_pass_2027@127.0.0.1:5432/event_ticket_test",
)
ADMIN_DB_URL = os.environ.get(
    "ADMIN_DATABASE_URL",
    "postgresql+psycopg://ticket_app:local_dev_db_pass_2027@127.0.0.1:5432/postgres",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/1")
TEST_STORAGE_DIR = Path(__file__).resolve().parent / ".tmp_test_storage"

os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["REDIS_URL"] = TEST_REDIS_URL
os.environ["COOKIE_SECURE"] = "false"
os.environ["MAIL_PROVIDER"] = "sandbox"
os.environ["MAIL_RATE_LIMIT"] = "600"
os.environ["PUBLIC_BASE_URL"] = "http://testserver"
os.environ["SESSION_SECRET"] = "pytest_session_secret_key_for_event_ticket_2027"
os.environ["MAIL_ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["TEMPLATE_STORAGE_PATH"] = str(TEST_STORAGE_DIR)

from app.core.config import get_settings  # noqa: E402
from app.core.redis_client import get_redis, reset_redis_cache  # noqa: E402
from app.core.security import hash_secret  # noqa: E402
from app.db.models import Admin  # noqa: E402
from app.db.session import get_session_factory, reset_engine_cache  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.events.service import ensure_event_config  # noqa: E402


def _ensure_test_database_exists() -> None:
    admin_engine = create_engine(ADMIN_DB_URL, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = 'event_ticket_test'")
        ).scalar_one_or_none()
        if not exists:
            conn.execute(text("CREATE DATABASE event_ticket_test"))
    admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def setup_test_infrastructure():
    if TEST_STORAGE_DIR.exists():
        shutil.rmtree(TEST_STORAGE_DIR, ignore_errors=True)
    TEST_STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    get_settings.cache_clear()
    reset_engine_cache()
    reset_redis_cache()

    _ensure_test_database_exists()

    alembic_cfg = AlembicConfig(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    yield

    reset_engine_cache()
    reset_redis_cache()
    if TEST_STORAGE_DIR.exists():
        shutil.rmtree(TEST_STORAGE_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_state_between_tests():
    # 清空测试库业务表与测试 Redis 命名空间，重新初始化默认晚会与唯一管理员
    sandbox_dir = TEST_STORAGE_DIR / "sandbox_mail"
    if sandbox_dir.exists():
        shutil.rmtree(sandbox_dir, ignore_errors=True)
    sandbox_dir.mkdir(parents=True, exist_ok=True)

    get_redis().flushdb()

    session_factory = get_session_factory()
    with session_factory() as db:
        db.execute(
            text(
                "TRUNCATE TABLE audit_logs, mail_jobs, transfers, tickets, "
                "import_rows, import_batches, event_config, admins, users RESTART IDENTITY CASCADE"
            )
        )
        db.commit()

        ensure_event_config(db)
        admin = Admin(
            username="admin",
            password_hash=hash_secret("AdminPass#2027"),
            status="ACTIVE",
        )
        db.add(admin)
        db.commit()
    yield


@pytest.fixture()
def app():
    return create_app()


@pytest.fixture()
def client(app) -> TestClient:
    return TestClient(app)


def make_excel_bytes(rows: list[list[Any]], headers: list[str] | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(headers or ["姓名", "学号", "邮箱"])
    for r_idx, row in enumerate(rows, start=2):
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            if isinstance(val, str):
                cell.number_format = "@"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def login_as_admin(client: TestClient, password: str = "AdminPass#2027") -> str:
    resp = client.post(
        "/api/v1/admin/auth/login",
        json={"username": "admin", "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["csrf_token"]


def read_sandbox_mails() -> list[dict[str, Any]]:
    sandbox_dir = TEST_STORAGE_DIR / "sandbox_mail"
    if not sandbox_dir.exists():
        return []
    records = []
    for p in sorted(sandbox_dir.glob("*.json")):
        records.append(json.loads(p.read_text(encoding="utf-8")))
    return records
