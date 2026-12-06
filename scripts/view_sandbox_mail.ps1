$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;$env:PATH"
Set-Location (Split-Path -Parent $PSScriptRoot)

$py = @'
import glob, json

files = sorted(glob.glob('/var/lib/event-ticket/sandbox_mail/*.json'))
if not files:
    print('当前本地邮件沙箱暂无邮件。请先在管理后台导入名单确认发票，并在【凭证邮件分发】点击确认批量发送。')
else:
    for idx, f in enumerate(files, 1):
        d = json.load(open(f, encoding='utf-8'))
        print(f"=== [{idx}] 收件人: {d['recipient']} | 类型: {d['kind']} | 时间: {d['sent_at']} ===")
        print(d['text_body'].strip())
        print()
'@

$py | docker compose exec -T api python3 -
