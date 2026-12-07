from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

# OWASP Argon2id 推荐基线（19 MiB / t=2 / p=1）+ 每工作进程有界并发信号量，防止集中登录高峰触发容器 OOM
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_ARGON2_SEM = threading.BoundedSemaphore(3)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def hash_secret(plain: str) -> str:
    with _ARGON2_SEM:
        return _ph.hash(plain)


def verify_secret(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    try:
        with _ARGON2_SEM:
            return _ph.verify(hashed, plain)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_student_credential() -> str:
    # 约 128 位随机熵，生成 22 位 URL 安全可复制凭证字符串
    return secrets.token_urlsafe(16)


def generate_invite_token() -> str:
    # 约 192 位随机熵，用于转票一次性邀请链接
    return secrets.token_urlsafe(24)


def generate_session_id() -> str:
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def generate_email_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def encrypt_mail_payload(payload: dict[str, Any]) -> str:
    fernet = Fernet(get_settings().fernet_key_bytes)
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return fernet.encrypt(raw).decode("ascii")


def decrypt_mail_payload(ciphertext: str) -> dict[str, Any]:
    fernet = Fernet(get_settings().fernet_key_bytes)
    try:
        raw = fernet.decrypt(ciphertext.encode("ascii"))
    except InvalidToken as exc:
        raise ValueError("邮件载荷解密失败") from exc
    return json.loads(raw.decode("utf-8"))


def validate_safe_person_field(value: str, field_label: str, max_len: int = 64) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_label}不能为空")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_label}长度不能超过 {max_len} 个字符")
    if "," in cleaned or "，" in cleaned and field_label == "学号":
        raise ValueError(f"{field_label}不能包含逗号分隔符")
    if "," in cleaned:
        raise ValueError(f"{field_label}不能包含英文逗号")
    if _CONTROL_CHAR_RE.search(cleaned):
        raise ValueError(f"{field_label}包含非法控制字符")
    return cleaned


def mask_name(name: str) -> str:
    s = (name or "").strip()
    if not s:
        return "*"
    if len(s) == 1:
        return "*"
    if len(s) == 2:
        return f"{s[0]}*"
    return f"{s[0]}{'*' * (len(s) - 2)}{s[-1]}"


def mask_student_id(student_id: str) -> str:
    s = (student_id or "").strip()
    if len(s) <= 4:
        return s[:1] + "*" * max(1, len(s) - 1)
    keep_head = min(4, len(s) // 2)
    keep_tail = 2 if len(s) >= 8 else 1
    masked_len = max(2, len(s) - keep_head - keep_tail)
    return f"{s[:keep_head]}{'*' * masked_len}{s[-keep_tail:]}"


def mask_email(email: str) -> str:
    s = (email or "").strip()
    if "@" not in s:
        return "***"
    local, domain = s.split("@", 1)
    if len(local) <= 2:
        masked_local = local[:1] + "***"
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}"
