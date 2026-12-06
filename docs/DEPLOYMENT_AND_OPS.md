# 部署、安全防护与运维应急指南

本文档面向系统部署与运维负责人，说明如何在云服务器使用 Docker Compose 部署本系统、配置 163 邮箱 SMTP 与云端安全防护，以及执行数据库备份、恢复与应急处置。

## 1. 服务器资源与基础安全准备

**建议配置**：面向单场晚会（≤1500 张初始票、2000～3000 名学生集中查票场景），建议起步选用 **4 vCPU / 8 GB 内存 / 60 GB SSD / 15～20 Mbps 带宽** 的 Linux 云服务器（Ubuntu 22.04/24.04 LTS）。

1. **云端网络与 WAF / DDoS 防护**：
   - 在云厂商控制台启用基础 DDoS 防护与 Web 应用防火墙（WAF），配置常见 CC 速率防护规则。
   - 云安全组与宿主机防火墙（`ufw` / `nftables`）仅对公网开放 `80/tcp` 与 `443/tcp`，SSH 运维端口仅对白名单管理 IP 与密钥登录开放。
   - **数据库（PostgreSQL 5432）、缓存（Redis 6379）与后端 API（8000）严禁绑定公网端口**；生产环境仅使用 `compose.yaml`（不要叠加本地调试用的 `compose.dev.yaml`）。
2. **HTTPS 证书与反向代理**：
   - 准备已备案正式域名（如 `tickets.example.edu.cn`），在宿主机边界或前置负载均衡/Nginx 配置 TLS 1.2/1.3 正式证书，将 `80` 端口强制 `301` 跳转至 `443`，并将 `.env` 中的 `PUBLIC_BASE_URL` 设为 `https://正式域名`、`COOKIE_SECURE=true`。

## 2. 163 邮箱 SMTP 准备规范

**做法**：登录发件专用 163 邮箱网页版，在“设置 -> POP3/SMTP/IMAP”中开启 **SMTP 服务** 并生成独立的**客户端授权码**（切勿使用网页登录密码）。

- 在正式服务器 `.env` 中配置：
  - `MAIL_PROVIDER=smtp`
  - `SMTP_HOST=smtp.163.com`
  - `SMTP_PORT=465`
  - `SMTP_TLS_MODE=ssl`
  - `SMTP_USERNAME=发件账号@163.com`
  - `SMTP_AUTH_CODE=生成的客户端授权码`
  - `MAIL_RATE_LIMIT=12`（个人免费 163 邮箱存在单日及每小时发信封数上限，切勿假定个人邮箱可在几分钟内连续发出 1500 封邮件；大批量发放应提前分天分批安排或申请校园企业邮箱 SMTP 通道）。
- **上线前必做验证**：先向 2～3 个测试组自有邮箱导入发送，确认云服务器 465 出站端口畅通、SPF/发件人显示正常且无退信后，再导入正式名单。

## 3. 标准生产部署步骤

```bash
# 1. 进入部署目录并准备私有环境变量文件（仅运维账号可读）
cd /opt/event-ticket
cp .env.example .env
chmod 600 .env
# 编辑 .env 填入高熵随机密钥 SESSION_SECRET、Fernet 密钥 MAIL_ENCRYPTION_KEY、数据库强密码及正式域名

# 2. 校验配置并构建镜像
docker compose config --quiet
docker compose build

# 3. 启动数据库与 Redis 并执行 Alembic 迁移
docker compose up -d postgres redis
docker compose run --rm api alembic upgrade head

# 4. 启动全部业务容器（API、邮件 Worker、Nginx 前端）
docker compose up -d
docker compose ps

# 5. 交互式安全初始化唯一管理员密码（密码不落盘、不写入 .env）
docker compose exec api python3 -m app.cli init-admin

# 6. 检查健康状态接口
curl -fsS http://127.0.0.1:8080/api/v1/health
```

## 4. 数据备份、恢复演练与故障处置

### 4.1 关键节点备份与异地保存

至少在以下三个时间点执行全量一致性备份，并将备份文件加密拷贝至异地存储：
1. **初始名单确认分票完成后**；
2. **全局转票截止时间到达后（导出最终有效名单前）**；
3. **任何镜像升级或数据库迁移前**。

```bash
# 备份 PostgreSQL 数据库
./scripts/backup_and_restore.sh backup ./backups/pre_cutoff.dump

# 备份私有票面背景及存储卷
docker run --rm -v ticket_ticket_storage:/data -v "$(pwd)/backups:/backup" alpine:3.20 \
  tar czf /backup/ticket_storage.tar.gz -C /data .

# 在隔离库验证备份可正常恢复（恢复演练）
./scripts/backup_and_restore.sh restore ./backups/pre_cutoff.dump event_ticket_verify
```

### 4.2 常见运行故障应对

- **163 SMTP 限流或临时故障**：查票与转票完全不受邮件故障影响。查看 `/admin/mail` 失败原因，调低 `.env` 中 `MAIL_RATE_LIMIT` 并重启 `worker` 容器（`docker compose up -d worker`），待限流解除后在后台点击“批量重试失败任务”，切勿重新导入发票。
- **Redis 重启或短暂故障**：票据归属与邮件队列全部持久化在 PostgreSQL 中，不会丢失数据。Redis 故障期间登录与敏感写接口会安全返回 `503` 提示稍后重试，恢复后学生重新登录即可继续查票。
- **晚会结束归档与个人数据清理**：晚会结束后先离线妥善封存最终名单与审计记录；按活动主办方确认的数据保留期限（建议 30 天内），执行 `docker compose down -v` 彻底销毁服务器上的学生姓名、学号、邮箱及备份文件。
