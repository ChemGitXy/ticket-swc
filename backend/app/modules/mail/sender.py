from __future__ import annotations

import json
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings
from app.db.base import utcnow


class MailDeliveryError(Exception):
    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass
class MailSendResult:
    message_id: str


class MailSender(Protocol):
    def send(
        self,
        *,
        job_id: str,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        kind: str,
    ) -> MailSendResult: ...


class SandboxMailSender:
    """本地开发与自动化测试邮件沙箱，不向公网真实邮箱发送任何数据。"""

    def __init__(self, storage_dir: Path) -> None:
        self.outbox_dir = storage_dir / "sandbox_mail"
        self.outbox_dir.mkdir(parents=True, exist_ok=True)

    def send(
        self,
        *,
        job_id: str,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        kind: str,
    ) -> MailSendResult:
        lower_rcpt = recipient.lower()
        if lower_rcpt.endswith(("@permfail.invalid", "@permfail.example.org")):
            raise MailDeliveryError("目标邮箱域名不存在或被永久拒收 (550)", permanent=True)
        if lower_rcpt.endswith(("@tempfail.invalid", "@tempfail.example.org")):
            raise MailDeliveryError("模拟发信通道暂时繁忙连接超时 (451)", permanent=False)

        msg_id = f"<sandbox-{uuid.uuid4().hex}@event-ticket.local>"
        record = {
            "job_id": job_id,
            "message_id": msg_id,
            "recipient": recipient,
            "subject": subject,
            "kind": kind,
            "text_body": text_body,
            "html_body": html_body,
            "sent_at": utcnow().isoformat(),
        }
        target_file = self.outbox_dir / f"{job_id}.json"
        target_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return MailSendResult(message_id=msg_id)


class SmtpMailSender:
    """标准 SMTP 发信实现，支持 163 邮箱 SSL(465) / STARTTLS(587) 授权码连接。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(
        self,
        *,
        job_id: str,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        kind: str,
    ) -> MailSendResult:
        s = self.settings
        if not s.smtp_host or (s.smtp_tls_mode != "plain" and (not s.smtp_username or not s.smtp_auth_code)):
            raise MailDeliveryError("SMTP 发件账号或客户端授权码尚未配置", permanent=False)

        msg = EmailMessage()
        sender_addr = s.smtp_username or "noreply@event-ticket.local"
        msg["From"] = formataddr((s.mail_from_name, sender_addr))
        msg["To"] = recipient
        msg["Subject"] = subject
        msg_id = make_msgid(domain=sender_addr.split("@")[-1] if "@" in sender_addr else "163.com")
        msg["Message-ID"] = msg_id
        msg.set_content(text_body, charset="utf-8")
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

        def _make_tls_context(*, force_tls12: bool = False) -> ssl.SSLContext:
            ctx = ssl.create_default_context()
            if force_tls12:
                ctx.maximum_version = ssl.TLSVersion.TLSv1_2
                try:
                    ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
                except ssl.SSLError:
                    pass
            return ctx

        def _deliver_with_context(ctx: ssl.SSLContext) -> None:
            if s.smtp_tls_mode == "ssl":
                with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=ctx) as client:
                    client.login(s.smtp_username, s.smtp_auth_code)
                    client.send_message(msg)
            elif s.smtp_tls_mode == "starttls":
                with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as client:
                    client.ehlo()
                    client.starttls(context=ctx)
                    client.ehlo()
                    client.login(s.smtp_username, s.smtp_auth_code)
                    client.send_message(msg)
            else:
                with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as client:
                    if s.smtp_username and s.smtp_auth_code:
                        client.login(s.smtp_username, s.smtp_auth_code)
                    client.send_message(msg)

        try:
            try:
                _deliver_with_context(_make_tls_context(force_tls12=False))
            except ssl.SSLEOFError:
                # 兼容 OpenSSL 3.3 与 163 等国内邮件服务器在 TLS 1.3 协商阶段的握手截断，保持严格证书校验回退 TLS 1.2
                _deliver_with_context(_make_tls_context(force_tls12=True))
        except smtplib.SMTPRecipientsRefused as exc:
            raise MailDeliveryError("收件人邮箱地址被邮件服务器拒收", permanent=True) from exc
        except smtplib.SMTPAuthenticationError as exc:
            raise MailDeliveryError("SMTP 发件账号或授权码认证失败", permanent=False) from exc
        except smtplib.SMTPResponseException as exc:
            is_perm = 500 <= exc.smtp_code < 600 and exc.smtp_code not in {552, 554}
            raise MailDeliveryError(
                f"SMTP 响应异常 (状态码 {exc.smtp_code})",
                permanent=is_perm,
            ) from exc
        except (TimeoutError, OSError, smtplib.SMTPException) as exc:
            raise MailDeliveryError(f"SMTP 网络传输暂时异常 ({type(exc).__name__})", permanent=False) from exc

        return MailSendResult(message_id=msg_id)


def build_mail_sender(settings: Settings | None = None) -> MailSender:
    cfg = settings or get_settings()
    if cfg.mail_provider == "smtp":
        return SmtpMailSender(cfg)
    return SandboxMailSender(cfg.storage_dir)
