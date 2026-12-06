from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone
from typing import Any

_SHANGHAI_TZ = timezone(timedelta(hours=8))


def _format_display_time(raw: str) -> str:
    """将 ISO-8601 时间字符串转换为易读的中文日期时间格式。"""
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(_SHANGHAI_TZ)
        if dt.second:
            return dt.strftime("%Y年%m月%d日 %H:%M:%S")
        return dt.strftime("%Y年%m月%d日 %H:%M")
    except ValueError:
        return text


def render_mail_content(kind: str, payload: dict[str, Any]) -> tuple[str, str]:
    """根据任务类型与解密后的载荷生成纯文本与简洁 HTML 邮件正文。"""
    event_title = str(payload.get("event_title", "校园元旦晚会"))
    event_theme = str(payload.get("event_theme", ""))
    venue = str(payload.get("venue", ""))
    starts_at = _format_display_time(str(payload.get("starts_at", "")))
    public_url = str(payload.get("public_url", ""))
    contact_info = str(payload.get("contact_info", ""))

    e_title = html.escape(event_title)
    e_theme = html.escape(event_theme)
    e_venue = html.escape(venue)
    e_starts_at = html.escape(starts_at)
    e_public_url = html.escape(public_url, quote=True)
    e_contact_info = html.escape(contact_info)

    if kind in {"INITIAL_CREDENTIAL", "NEW_RECEIVER_CREDENTIAL", "RESET_CREDENTIAL"}:
        name = str(payload.get("name", "同学"))
        student_id = str(payload.get("student_id", ""))
        credential = str(payload.get("credential", ""))
        e_name = html.escape(name)
        e_student_id = html.escape(student_id)
        e_credential = html.escape(credential)

        headline_map = {
            "INITIAL_CREDENTIAL": "您的晚会电子票登录凭证已生成",
            "NEW_RECEIVER_CREDENTIAL": "您已成功接收转票，账号登录凭证如下",
            "RESET_CREDENTIAL": "您的电子票务系统登录凭证已重置",
        }
        headline = headline_map[kind]
        e_headline = html.escape(headline)
        text_body = (
            f"{name} 同学（学号：{student_id}），您好：\n\n"
            f"【{event_title}】{headline}。\n\n"
            f"登录网址：{public_url}\n"
            f"姓名：{name}\n"
            f"学号：{student_id}\n"
            f"登录凭证：{credential}\n\n"
            f"活动主题：{event_theme}\n"
            f"活动时间：{starts_at}\n"
            f"活动地点：{venue}\n\n"
            "注意事项：\n"
            "1. 请妥善保管本人登录凭证及电子票二维码，切勿公开晒图或转发给他人。\n"
            "2. 如需在微信中保存电子票，登录后打开票详情页长按完整票面图片即可保存至相册。\n"
            f"3. {contact_info}\n"
        )
        html_body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<body style="margin:0;padding:8px;background:#FAF4EB;color:#261714;font-family:'PingFang SC','Microsoft YaHei',-apple-system,BlinkMacSystemFont,sans-serif;line-height:1.7;">
  <div style="max-width:560px;margin:0 auto;background:#FFFFFF;border:1px solid #E5D3BC;border-top:4px solid #C82814;border-radius:8px;padding:18px 16px;">
    <p style="margin:0 0 6px;font-size:13px;color:#C82814;font-weight:600;">{e_title}</p>
    <h2 style="margin:0 0 14px;font-size:19px;line-height:1.4;color:#261714;">{e_headline}</h2>
    <p style="margin:0 0 14px;font-size:14px;">{e_name} 同学（学号：<strong>{e_student_id}</strong>），您好：</p>
    <div style="background:#FAF4EB;border:1px solid #E5D3BC;border-radius:6px;padding:12px 14px;margin:14px 0;">
      <div style="margin:0 0 8px;font-size:14px;line-height:1.75;"><strong>官方登录入口：</strong><a href="{e_public_url}" style="color:#C82814;text-decoration:underline;display:inline-block;max-width:100%;overflow-wrap:anywhere;vertical-align:top;">{e_public_url}</a></div>
      <div style="margin:0 0 8px;font-size:14px;line-height:1.75;"><strong>登录姓名：</strong>{e_name}</div>
      <div style="margin:0 0 8px;font-size:14px;line-height:1.75;"><strong>登录学号：</strong>{e_student_id}</div>
      <div style="margin:0;font-size:14px;line-height:1.75;"><strong>登录凭证：</strong><span style="display:inline-block;max-width:100%;overflow-wrap:anywhere;vertical-align:top;">{e_credential}</span></div>
    </div>
    <p style="margin:0 0 6px;font-size:14px;line-height:1.7;"><strong>晚会主题：</strong>{e_theme}</p>
    <p style="margin:0 0 6px;font-size:14px;line-height:1.7;"><strong>举办时间：</strong>{e_starts_at}</p>
    <p style="margin:0 0 16px;font-size:14px;line-height:1.7;"><strong>举办地点：</strong>{e_venue}</p>
    <hr style="border:none;border-top:1px dashed #E5D3BC;margin:16px 0;" />
    <p style="margin:0 0 6px;font-size:12px;line-height:1.65;color:#6E564C;">请勿向他人泄露登录凭证或公开传播个人检票二维码。本邮件状态仅表示发信服务已提交。</p>
    <p style="margin:0;font-size:12px;line-height:1.65;color:#6E564C;">{e_contact_info}</p>
  </div>
</body>
</html>"""
        return text_body, html_body

    if kind == "INVITE_EMAIL_CODE":
        code = html.escape(str(payload.get("code", "")))
        ticket_no = html.escape(str(payload.get("ticket_no", "")))
        ttl_minutes = html.escape(str(payload.get("ttl_minutes", 10)))
        raw_code = str(payload.get("code", ""))
        raw_ticket_no = str(payload.get("ticket_no", ""))
        raw_ttl = payload.get("ttl_minutes", 10)
        text_body = (
            f"您好：\n\n"
            f"您正在验证邮箱以接收【{event_title}】电子票（票号：{raw_ticket_no}）。\n"
            f"本次邮箱验证码为：{raw_code}\n"
            f"验证码有效期为 {raw_ttl} 分钟，请勿向他人透露。若非本人操作请忽略本邮件。\n"
        )
        html_body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<body style="margin:0;padding:12px 10px;background:#FAF4EB;color:#261714;font-family:'PingFang SC','Microsoft YaHei',-apple-system,BlinkMacSystemFont,sans-serif;line-height:1.7;">
  <div style="max-width:520px;margin:0 auto;background:#FFFFFF;border:1px solid #E5D3BC;border-top:4px solid #C82814;border-radius:8px;padding:20px 18px;">
    <p style="margin:0 0 6px;font-size:13px;color:#C82814;font-weight:600;">{e_title}</p>
    <h2 style="margin:0 0 14px;font-size:19px;line-height:1.4;">接收转票邮箱验证</h2>
    <p style="margin:0 0 12px;font-size:15px;">您正在接收票号为 <strong>{ticket_no}</strong> 的晚会电子票，请在页面输入以下验证码：</p>
    <div style="text-align:center;background:#FAF4EB;border:1px solid #E5D3BC;border-radius:6px;padding:16px 12px;margin:16px 0;">
      <span style="font-size:28px;letter-spacing:6px;font-weight:700;color:#C82814;">{code}</span>
    </div>
    <p style="margin:0;font-size:12px;line-height:1.65;color:#6E564C;">验证码在 {ttl_minutes} 分钟内有效。若非您本人操作，请直接忽略本邮件。</p>
  </div>
</body>
</html>"""
        return text_body, html_body

    raise ValueError(f"未知邮件模板类型: {kind}")
