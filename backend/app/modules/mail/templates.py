from __future__ import annotations

from typing import Any



def render_mail_content(kind: str, payload: dict[str, Any]) -> tuple[str, str]:
    """根据任务类型与解密后的载荷生成纯文本与简洁 HTML 邮件正文。"""
    event_title = payload.get("event_title", "校园元旦晚会")
    event_theme = payload.get("event_theme", "")
    venue = payload.get("venue", "")
    starts_at = payload.get("starts_at", "")
    public_url = payload.get("public_url", "")
    contact_info = payload.get("contact_info", "")

    if kind in {"INITIAL_CREDENTIAL", "NEW_RECEIVER_CREDENTIAL", "RESET_CREDENTIAL"}:
        name = payload.get("name", "同学")
        student_id = payload.get("student_id", "")
        credential = payload.get("credential", "")
        headline_map = {
            "INITIAL_CREDENTIAL": "您的晚会电子票登录凭证已生成",
            "NEW_RECEIVER_CREDENTIAL": "您已成功接收转票，账号登录凭证如下",
            "RESET_CREDENTIAL": "您的电子票务系统登录凭证已重置",
        }
        headline = headline_map[kind]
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
<body style="margin:0;padding:24px;background:#FAF4EB;color:#261714;font-family:'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.65;">
  <div style="max-width:560px;margin:0 auto;background:#FFFFFF;border:1px solid #E5D3BC;border-top:4px solid #C82814;border-radius:8px;padding:24px;">
    <p style="margin:0 0 6px;font-size:13px;color:#C82814;font-weight:600;">{event_title}</p>
    <h2 style="margin:0 0 16px;font-size:20px;color:#261714;">{headline}</h2>
    <p style="margin:0 0 14px;">{name} 同学（学号：<strong>{student_id}</strong>），您好：</p>
    <div style="background:#FAF4EB;border:1px solid #E5D3BC;border-radius:6px;padding:16px;margin:16px 0;">
      <p style="margin:0 0 8px;"><strong>官方登录入口：</strong><a href="{public_url}" style="color:#C82814;">{public_url}</a></p>
      <p style="margin:0 0 8px;"><strong>登录姓名：</strong>{name}</p>
      <p style="margin:0 0 8px;"><strong>登录学号：</strong>{student_id}</p>
      <p style="margin:0;"><strong>登录凭证：</strong><code style="font-size:16px;background:#FFF;padding:3px 8px;border:1px solid #DEC8AC;border-radius:4px;color:#C82814;font-weight:700;">{credential}</code></p>
    </div>
    <p style="margin:0 0 6px;font-size:14px;"><strong>晚会主题：</strong>{event_theme}</p>
    <p style="margin:0 0 6px;font-size:14px;"><strong>举办时间：</strong>{starts_at}</p>
    <p style="margin:0 0 16px;font-size:14px;"><strong>举办地点：</strong>{venue}</p>
    <hr style="border:none;border-top:1px dashed #E5D3BC;margin:16px 0;" />
    <p style="margin:0 0 6px;font-size:12px;color:#6E564C;">请勿向他人泄露登录凭证或公开传播个人检票二维码。本邮件状态仅表示发信服务已提交。</p>
    <p style="margin:0;font-size:12px;color:#6E564C;">{contact_info}</p>
  </div>
</body>
</html>"""
        return text_body, html_body

    if kind == "INVITE_EMAIL_CODE":
        code = payload.get("code", "")
        ticket_no = payload.get("ticket_no", "")
        ttl_minutes = payload.get("ttl_minutes", 10)
        text_body = (
            f"您好：\n\n"
            f"您正在验证邮箱以接收【{event_title}】电子票（票号：{ticket_no}）。\n"
            f"本次邮箱验证码为：{code}\n"
            f"验证码有效期为 {ttl_minutes} 分钟，请勿向他人透露。若非本人操作请忽略本邮件。\n"
        )
        html_body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<body style="margin:0;padding:24px;background:#FAF4EB;color:#261714;font-family:'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.65;">
  <div style="max-width:520px;margin:0 auto;background:#FFFFFF;border:1px solid #E5D3BC;border-top:4px solid #C82814;border-radius:8px;padding:24px;">
    <p style="margin:0 0 6px;font-size:13px;color:#C82814;font-weight:600;">{event_title}</p>
    <h2 style="margin:0 0 14px;font-size:19px;">接收转票邮箱验证</h2>
    <p style="margin:0 0 12px;">您正在接收票号为 <strong>{ticket_no}</strong> 的晚会电子票，请在页面输入以下验证码：</p>
    <div style="text-align:center;background:#FAF4EB;border:1px solid #E5D3BC;border-radius:6px;padding:16px;margin:16px 0;">
      <span style="font-size:28px;letter-spacing:6px;font-weight:700;color:#C82814;font-family:monospace;">{code}</span>
    </div>
    <p style="margin:0;font-size:12px;color:#6E564C;">验证码在 {ttl_minutes} 分钟内有效。若非您本人操作，请直接忽略本邮件。</p>
  </div>
</body>
</html>"""
        return text_body, html_body

    raise ValueError(f"未知邮件模板类型: {kind}")
