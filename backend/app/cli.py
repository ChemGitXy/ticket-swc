from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.security import hash_secret
from app.db.models import Admin
from app.db.session import get_session_factory
from app.modules.events.service import ensure_event_config


def init_admin_command(
    *,
    username: str | None,
    password: str | None,
    password_stdin: bool,
    reset_existing: bool,
) -> int:
    settings = get_settings()
    admin_username = (username or settings.admin_username).strip()
    if not admin_username:
        print("错误：管理员用户名不能为空。", file=sys.stderr)
        return 1

    if password_stdin:
        raw_pw = sys.stdin.readline().rstrip("\r\n")
    elif password is not None:
        raw_pw = password
    else:
        pw1 = getpass.getpass(f"请输入唯一管理员 [{admin_username}] 的初始密码（至少8位）：")
        pw2 = getpass.getpass("请再次输入密码确认：")
        if pw1 != pw2:
            print("错误：两次输入的密码不一致。", file=sys.stderr)
            return 1
        raw_pw = pw1

    if len(raw_pw) < 8:
        print("错误：管理员密码长度至少需要 8 位字符。", file=sys.stderr)
        return 1

    session_factory = get_session_factory()
    with session_factory() as db:
        ensure_event_config(db)
        existing_admins = list(db.execute(select(Admin)).scalars().all())
        if existing_admins:
            target = next((a for a in existing_admins if a.username == admin_username), None)
            if target is None:
                print(
                    f"错误：系统已存在唯一管理员账号 [{existing_admins[0].username}]，禁止创建第二个管理员账号。",
                    file=sys.stderr,
                )
                return 1
            if not reset_existing:
                print(
                    f"提示：管理员账号 [{admin_username}] 已存在；如需重置密码请附带 --reset 参数。",
                    file=sys.stderr,
                )
                return 1
            target.password_hash = hash_secret(raw_pw)
            target.status = "ACTIVE"
            record_audit(
                db,
                actor_type="SYSTEM",
                actor_id="cli",
                action="ADMIN_PASSWORD_RESET_CLI",
                entity_type="admin",
                entity_id=str(target.id),
                metadata={"username": admin_username},
            )
            db.commit()
            print(f"管理员 [{admin_username}] 密码已更新。")
            return 0

        admin = Admin(
            username=admin_username,
            password_hash=hash_secret(raw_pw),
            status="ACTIVE",
        )
        db.add(admin)
        db.flush()
        record_audit(
            db,
            actor_type="SYSTEM",
            actor_id="cli",
            action="ADMIN_INITIALIZED",
            entity_type="admin",
            entity_id=str(admin.id),
            metadata={"username": admin_username},
        )
        db.commit()
        print(f"唯一管理员账号 [{admin_username}] 初始化成功。")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="校园晚会电子票务系统运维 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_admin = sub.add_parser("init-admin", help="初始化或重置唯一管理员账号")
    p_admin.add_argument("--username", default=None, help="指定管理员账号名（默认读取 ADMIN_USERNAME）")
    p_admin.add_argument("--password", default=None, help="直接传入密码（仅限自动化测试使用）")
    p_admin.add_argument("--password-stdin", action="store_true", help="从标准输入读取密码")
    p_admin.add_argument("--reset", action="store_true", help="若唯一管理员已存在则重置其密码")

    args = parser.parse_args()
    if args.command == "init-admin":
        return init_admin_command(
            username=args.username,
            password=args.password,
            password_stdin=args.password_stdin,
            reset_existing=args.reset,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
