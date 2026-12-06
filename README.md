# 校园晚会电子票务管理系统（东北大学软件学院 2027 年元旦晚会）

本系统面向单场校园元旦晚会（主题：**吉羊献瑞 码绘华章**），承接外部抢票结果完成学生电子票随机分配、登录凭证邮件发放、手机端及微信内置浏览器查票存图、单张票据安全转让、以及转票截止后的最终有效持票名单导出。

## 1. 核心特性

- **随机且唯一的票号分配**：管理员导入 `.xlsx` 抢票名单并通过全批校验后，在指定号段内无放回随机分配唯一票号（即现场抽奖号码），学号全程保留前导零。
- **高清电子票合成与扫码支持**：服务端基于 Pillow 与 QRCode 将横版晚会主视觉、活动信息、唯一票号与 `姓名,学号,票号` UTF-8 二维码合成为高清 PNG，微信内置浏览器提供醒目的长按保存指引与全屏存图预览。
- **严格一致的单张转票状态机**：支持一次性高熵接收链接（URL Fragment 防日志泄露）、已有账号登录核验接收、新同学邮箱验证码建号接收、取消、拒绝与 24 小时/全局截止自动结清，基于 PostgreSQL 部分唯一索引与行级锁保障并发一致性。
- **解耦持久化的邮件任务系统**：支持本地测试沙箱（`sandbox`）与 163 邮箱 SMTP 授权码发送（`smtp`），待发凭证采用独立密钥 Fernet 加密存储，支持管理员手动确认批量发信、速率限制与失败重试。
- **单管理员后台与全链路审计**：提供仪表盘统计、晚会与票面坐标实时预览配置、身份核实后重置学生凭证、异常票二次确认撤销、临时快照/最终有效名单导出及脱敏安全审计日志。

## 2. 技术栈与目录结构

- **前端**：Vue 3、TypeScript、Vite 6、Vue Router 4、Pinia、Tailwind CSS 3、Vitest、Playwright
- **后端**：Python 3.12、FastAPI、SQLAlchemy 2、Alembic、psycopg 3、Redis、Pillow、qrcode、openpyxl、argon2-cffi、cryptography、pytest
- **数据与部署**：PostgreSQL 16、Redis 7、Nginx 1.27、Docker Compose

```text
.
├── backend/                # FastAPI 模块化单体后端、Alembic 迁移与 pytest 测试
│   ├── app/
│   │   ├── core/           # 配置、脱敏日志、统一异常、安全哈希与加密、Redis 限流
│   │   ├── db/             # SQLAlchemy 2 数据模型与连接池
│   │   ├── modules/        # auth / events / imports / mail / tickets / transfers / admin
│   │   ├── cli.py          # 唯一管理员安全初始化 CLI
│   │   ├── worker.py       # 独立邮件消费与过期转票结清 Worker
│   │   └── main.py         # API 应用装配与健康检查
│   ├── migrations/         # Alembic 数据库迁移版本
│   └── tests/              # 基于独立 PostgreSQL 测试库的单元、集成与并发测试
├── frontend/               # Vue 3 + TypeScript 用户端（移动优先）与管理端前端
│   ├── src/
│   └── tests/              # Vitest 单元测试与 Playwright 端到端测试
├── deploy/                 # API/Web Dockerfile、Nginx 反向代理与限流配置、数据库初始化脚本
├── scripts/                # 容量压测脚本与数据库一致性备份/恢复脚本
├── docs/                   # 需求/设计/部署原文档、决策记录、使用手册、测试报告与验收报告
├── compose.yaml            # 生产级一键启动编排（仅暴露 Nginx 入口，隔离内部网络）
├── compose.dev.yaml        # 本地开发端口映射覆盖配置
└── .env.example            # 环境变量配置占位模板
```

## 3. 一键 Docker Compose 启动指南

```bash
# 1. 复制环境变量模板并按需调整（默认使用 sandbox 沙箱发信，不向真实邮箱发信）
cp .env.example .env

# 2. 构建并启动完整五容器服务（PostgreSQL + Redis + API + Worker + Nginx Web）
docker compose config --quiet
docker compose build
docker compose up -d postgres redis
docker compose run --rm api alembic upgrade head
docker compose up -d

# 3. 初始化唯一管理员账号密码（交互式输入）
docker compose exec api python3 -m app.cli init-admin

# 4. 检查服务健康状态
curl http://127.0.0.1:8080/api/v1/health
```

启动完成后：
- **学生端访问入口**：`http://localhost:8080/login`
- **管理后台访问入口**：`http://localhost:8080/admin/login`

### 本地手工登录与测试步骤

当前容器已启动在 `http://localhost:8080`（默认开启本地邮件沙箱，不会向真实邮箱发信）：

1. **登录管理后台导入名单并发信**：
   - 打开 `http://localhost:8080/admin/login`，输入账号 `admin`、密码 `AdminInit#2027` 登录。
   - 进入左侧“名单导入与分票”，点击“下载标准 Excel 导入模板”，可直接使用模板中的示例数据（或自行填入测试姓名、学号、邮箱）保存后上传，校验通过后点击“确认发票”。
   - 进入“凭证邮件分发”，点击右上角“确认批量发送待发凭证”并二次确认。
2. **查看沙箱生成的学生登录凭证**：
   - 在项目根目录打开 PowerShell 运行以下命令，即可直接打印沙箱中每位学生的 22 位随机登录凭证（以及后续新用户转票时的 6 位邮箱验证码）：
     ```powershell
     .\scripts\view_sandbox_mail.ps1
     ```
3. **体验学生查票、保存与单张转票**：
   - 打开 `http://localhost:8080/login`（可在浏览器按 `F12` 切换手机设备模拟），输入刚才导入的学生姓名、学号及查看到的登录凭证登录。
   - 点击票卡查看完整电子票与二维码，体验大图预览、保存图片与“转让此票”；复制生成的 `/invite#...` 接收链接后，打开浏览器**无痕窗口**粘贴访问，即可完整体验已有账号登录接收或新同学邮箱验证码（同样用 `.\scripts\view_sandbox_mail.ps1` 查看验证码）建号接收流程。

## 4. 本地开发与自动化测试运行命令

```bash
# 启动本地开发依赖的 PostgreSQL 16 与 Redis 7
docker compose -f compose.yaml -f compose.dev.yaml up -d postgres redis

# 运行后端全量自动化测试（使用独立 PostgreSQL 库 event_ticket_test 与 Redis DB 1）
cd backend
pytest -v
ruff check app tests

# 运行前端单元测试与类型构建检查
cd ../frontend
npm run test:unit
npm run build

# 在完整 Docker Compose 环境运行 Playwright 桌面与微信模拟视口端到端测试
npx playwright test
```

## 5. 交付文档索引

- [架构与设计决策记录（DECISIONS.md）](docs/DECISIONS.md)
- [持票学生与接收同学使用说明（USER_GUIDE.md）](docs/USER_GUIDE.md)
- [管理员操作手册（ADMIN_GUIDE.md）](docs/ADMIN_GUIDE.md)
- [部署、安全防护与运维应急指南（DEPLOYMENT_AND_OPS.md）](docs/DEPLOYMENT_AND_OPS.md)
- [自动化、浏览器与性能测试报告（TEST_REPORT.md）](docs/TEST_REPORT.md)
- [功能与非功能逐项验收报告（ACCEPTANCE_REPORT.md）](docs/ACCEPTANCE_REPORT.md)
