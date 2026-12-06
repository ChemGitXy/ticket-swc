from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "testing", "production"] = Field(
        default="development", alias="APP_ENV"
    )
    public_base_url: str = Field(default="http://localhost:8080", alias="PUBLIC_BASE_URL")
    tz: str = Field(default="Asia/Shanghai", alias="TZ")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")

    database_url: str = Field(
        default="postgresql+psycopg://ticket_app:local_dev_db_pass_2027@127.0.0.1:5432/event_ticket",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="REDIS_URL")

    session_secret: str = Field(
        default="dev_only_session_secret_change_in_prod_2027_neu",
        alias="SESSION_SECRET",
    )
    mail_encryption_key: str = Field(
        default="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        alias="MAIL_ENCRYPTION_KEY",
    )

    mail_provider: Literal["sandbox", "smtp"] = Field(default="sandbox", alias="MAIL_PROVIDER")
    smtp_host: str = Field(default="smtp.163.com", alias="SMTP_HOST")
    smtp_port: int = Field(default=465, alias="SMTP_PORT")
    smtp_tls_mode: Literal["ssl", "starttls", "plain"] = Field(
        default="ssl", alias="SMTP_TLS_MODE"
    )
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_auth_code: str = Field(default="", alias="SMTP_AUTH_CODE")
    mail_from_name: str = Field(default="东北大学软件学院晚会票务组", alias="MAIL_FROM_NAME")
    mail_rate_limit: int = Field(default=20, ge=1, le=600, alias="MAIL_RATE_LIMIT")

    admin_username: str = Field(default="admin", alias="ADMIN_USERNAME")
    template_storage_path: str = Field(default="./storage", alias="TEMPLATE_STORAGE_PATH")

    user_session_idle_seconds: int = 24 * 3600
    user_session_abs_seconds: int = 7 * 24 * 3600
    admin_session_idle_seconds: int = 30 * 60
    admin_session_abs_seconds: int = 12 * 3600
    invite_verify_ttl_seconds: int = 15 * 60
    email_code_ttl_seconds: int = 10 * 60

    @property
    def storage_dir(self) -> Path:
        path = Path(self.template_storage_path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def fernet_key_bytes(self) -> bytes:
        raw = self.mail_encryption_key.strip().encode("utf-8")
        try:
            decoded = base64.urlsafe_b64decode(raw)
            if len(decoded) == 32:
                return raw
        except Exception:
            pass
        digest = hashlib.sha256(raw).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
