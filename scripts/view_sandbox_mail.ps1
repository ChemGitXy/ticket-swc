$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;$env:PATH"
Set-Location (Split-Path -Parent $PSScriptRoot)

$py = @'
import glob, json, sys

sys.stdout.reconfigure(encoding="utf-8")
files = sorted(glob.glob("/var/lib/event-ticket/sandbox_mail/*.json"))
if not files:
    print("\u5f53\u524d\u672c\u5730\u90ae\u4ef6\u6c99\u7bb1\u6682\u65e0\u90ae\u4ef6\uff0c\u8bf7\u5148\u5728\u7ba1\u7406\u540e\u53f0\u5bfc\u5165\u540d\u5355\u786e\u8ba4\u53d1\u7968\uff0c\u5e76\u5728\u3010\u51ed\u8bc1\u90ae\u4ef6\u5206\u53d1\u3011\u70b9\u51fb\u786e\u8ba4\u6279\u91cf\u53d1\u9001\u3002")
else:
    for idx, path in enumerate(files, 1):
        with open(path, encoding="utf-8") as fp:
            d = json.load(fp)
        print(f"=== [{idx}] {d['recipient']} | {d['kind']} | {d['sent_at']} ===")
        print(d["text_body"].strip())
        print()
'@

$py | docker compose exec -T api python3 -
