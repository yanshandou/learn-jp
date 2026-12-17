# 部署指南（v1.6.0）

本文面向生产环境部署「かな帖」站点与云端后端：FastAPI（Uvicorn）同进程托管静态前端与 `/api/*`，数据保存在 MySQL 5.7 / 8.0 或 MariaDB 10.x。所有示例域名、路径、账号、密码均为占位值，请替换为你自己的配置；**不要提交或分发包含真实凭据的 `.env`**。

配套文件：

- 部署检查清单：[deploy/CHECKLIST.md](../deploy/CHECKLIST.md)
- systemd 服务示例：[deploy/kanacho.service](../deploy/kanacho.service)
- Nginx 反向代理 + HTTPS 示例：[deploy/nginx-kanacho.conf](../deploy/nginx-kanacho.conf)
- 环境变量示例：[.env.example](../.env.example)

## 1. 环境要求

- Linux 服务器（可用 systemd），Python 3.10+（推荐 3.12）。
- MySQL 5.7 / 8.0 或 MariaDB 10.x，字符集 `utf8mb4`。
- Nginx（或 Caddy）用于 HTTPS 终结与反向代理；证书可用 Let's Encrypt / certbot。
- Python 依赖见 `requirements.txt`：`fastapi`、`uvicorn`、`pymysql`、`python-dotenv`、`cryptography`、`httpx`。

## 2. 获取代码与安装依赖

将 `kanacho-site.zip` 或仓库内容部署到 `/opt/kanacho`（以实际路径为准）：

```bash
sudo useradd --system --home /opt/kanacho --shell /usr/sbin/nologin kanacho
sudo mkdir -p /opt/kanacho
# 将发布包解压到 /opt/kanacho（或 git clone 后检出发布 tag）
sudo chown -R kanacho:kanacho /opt/kanacho
cd /opt/kanacho
sudo -u kanacho python3 -m venv .venv
sudo -u kanacho .venv/bin/pip install -r requirements.txt
```

发布包不包含 `.env`、`.git`、测试产物与真实凭据；`.env.example` 仅含占位值。

## 3. 创建数据库与最小权限账号

用有管理权限的 MySQL 账号执行（请换成随机强密码）：

```sql
CREATE DATABASE kanacho CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'kanacho'@'127.0.0.1' IDENTIFIED BY '替换为你自己的强密码';
GRANT ALL PRIVILEGES ON kanacho.* TO 'kanacho'@'127.0.0.1';
FLUSH PRIVILEGES;
```

- 数据库只监听 `127.0.0.1` 或内网，不要将 3306 暴露到公网。
- 后端与数据库分离时，把 `'kanacho'@'127.0.0.1'` 改为后端服务器的内网 IP。
- MySQL 8 默认 `caching_sha2_password` 由 `requirements.txt` 中的 `cryptography` 支持。

## 4. 配置 `.env`

```bash
cd /opt/kanacho
cp .env.example .env
chmod 600 .env
# 编辑 .env，填入实际数据库密码、监听地址、CORS 与管理员用户名
```

必填与关键项：

| 变量 | 说明 | 示例 / 默认 |
| --- | --- | --- |
| `DB_HOST` / `DB_PORT` | 数据库地址与端口 | `127.0.0.1` / `3306` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | 数据库账号、密码、库名 | `kanacho` / （必填强密码）/ `kanacho` |
| `APP_HOST` / `APP_PORT` | 后端监听地址与端口 | `127.0.0.1` / `8000` |
| `STATIC_DIR` | 前端静态目录；留空使用项目根目录 | 空 |
| `CORS_ORIGINS` | 允许的跨域来源（英文逗号分隔）；生产收紧为实际站点来源 | `*`（开发默认） |
| `ADMIN_USERNAMES` | 管理员用户名（英文逗号分隔，忽略大小写），可登录后进入「课程管理」维护在线课时，并在学习记录页「用户管理」查看用户、重置密码 | 空 |
| `SESSION_TTL_DAYS` | 登录会话有效天数 | `30` |
| `SYNC_MAX_BYTES` | 单用户云同步快照上限（字节） | `524288` |
| `SCORE_RATE_LIMIT` / `SCORE_RATE_WINDOW` | 每用户成绩提交限频条数 / 窗口秒数 | `20` / `60` |
| `AUTH_RATE_WINDOW` | 注册 / 登录限频窗口长度（秒） | `60` |
| `REGISTER_RATE_LIMIT` / `LOGIN_RATE_LIMIT` | 每个 IP 在认证窗口内最多注册 / 登录尝试次数 | `10` / `20` |
| `LOGIN_FAILURE_LIMIT` / `LOGIN_FAILURE_WINDOW` | 同一用户名 + IP 允许的登录失败次数 / 统计窗口秒数，超限暂时锁定 | `5` / `300` |
| `CAPTCHA_TTL` | 一次性算术验证码有效期（秒，下限 30） | `300` |
| `CHAT_RATE_LIMIT` / `CHAT_RATE_WINDOW` | `/api/chat` 每登录用户（匿名按 IP）限频条数 / 窗口秒数 | `30` / `60` |
| `DB_CONNECT_TIMEOUT` | 数据库连接超时（秒） | `10` |
| `AI_BASE_URL` / `AI_API_KEY` / `AI_TIMEOUT` | `/api/chat` 上游与可选服务端 Key | 见 `.env.example` |

注意：

- `ADMIN_USERNAMES` 中列出的用户名在注册或登录时会自动写入 `users.is_admin=1`（`init_db.py` 也会同步已有用户）。修改后重启服务即可生效；不要硬编码管理员密码，由管理员本人在前端注册。管理员可维护在线课时、查看用户并重置指定用户密码（返回一次性临时密码并使该用户全部会话失效），不能重置自己的密码。
- 线上 `CORS_ORIGINS` 建议只填写实际域名（如 `https://kanacho.example.com`），不要长期保留 `*`。
- 注册 / 登录限频与登录失败锁定按客户端 IP 统计（优先 `X-Real-IP`，其次 `X-Forwarded-For`），由 Nginx 反向代理传入；不要把后端 8000 端口直接暴露到公网，避免伪造转发头或绕过反代限流。
- 验证码、注册 / 登录 / `/api/chat` 限频与登录失败计数保存在单个后端进程内存中，重启后清零；多 worker / 多实例部署时各自计数，可结合 Nginx 限流使用。
- `.env` 权限设为 `600`，不要提交到 Git、不要打进 zip、不要贴到日志或聊天记录。

## 5. 初始化数据库

```bash
cd /opt/kanacho
sudo -u kanacho .venv/bin/python backend/init_db.py
```

- 可重复执行，不会删除已有数据；会创建 / 迁移 8 张表：`users`、`sessions`、`sync_data`、`practice_records`、`friendships`、`classes`、`class_members`、`lessons`。
- 旧库升级：会幂等补齐 `users.is_admin` 与 `sync_data.version` 列，并按照 `ADMIN_USERNAMES` 更新管理员标记；新增表会自动创建。v1.6.0 未新增表或列，无需额外迁移步骤。
- 如数据库账号没有建库权限，先手工创建数据库，再执行 `mysql -u kanacho -p kanacho < backend/schema.sql`。

## 6. 启动后端

### 方式一：systemd

按实际路径和用户修改 `deploy/kanacho.service` 后安装：

```bash
sudo cp deploy/kanacho.service /etc/systemd/system/kanacho.service
# 按实际路径编辑 User / Group / WorkingDirectory / EnvironmentFile / ExecStart
sudo systemctl daemon-reload
sudo systemctl enable --now kanacho
sudo systemctl status kanacho
sudo journalctl -u kanacho -n 100 --no-pager
```

### 方式二：手动验证

```bash
cd /opt/kanacho
sudo -u kanacho .venv/bin/python backend/app.py
# 或：sudo -u kanacho .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

后端启动时会读取项目根目录 `.env`；`APP_HOST=127.0.0.1` 时仅本机可访问，由 Nginx 对外提供 HTTPS。

## 7. 配置 Nginx 反向代理与 HTTPS

1. 将域名 A / AAAA 记录解析到服务器公网 IP，并放行 80 / 443 端口；不要放行 3306。
2. 参照 `deploy/nginx-kanacho.conf` 修改 `server_name` 与证书路径，复制到 `/etc/nginx/sites-available/kanacho` 并创建 `sites-enabled` 链接。
3. 使用 certbot 等签发证书（示例签发方式，按实际环境选择）：

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo certbot certonly --nginx -d kanacho.example.com
sudo nginx -t && sudo systemctl reload nginx
```

4. 配置示例包含：80 → 443 跳转、TLS 1.2/1.3、HSTS、`X-Content-Type-Options`、`client_max_body_size 2m`（覆盖 512 KiB 同步上限与 1 MiB `/api/chat` 请求上限）以及转发头 `Host` / `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto`。其中 `X-Real-IP` / `X-Forwarded-For` 用于后端注册 / 登录限频与登录失败锁定，请保留由 Nginx 覆盖设置。
5. 建议在 Nginx 层为 `/api/chat`、`/api/auth/*`、`/api/scores` 增加限流；后端内存限频只按单进程生效。后端已内置一次性验证码、登录失败锁定与默认限频，Nginx 限流可作为多实例部署时的补充。
6. PWA（安装与 Service Worker）需要 HTTPS（`http://localhost` / `127.0.0.1` 例外）；示例配置的 HTTPS 已满足。`/manifest.webmanifest` 与 `/sw.js` 由后端直接返回并设置 `Cache-Control: no-cache` 与 `Service-Worker-Allowed: /`，无需额外 Nginx location，也不要为这两个路径设置长缓存。

## 8. 健康检查与验收

```bash
curl -fsS http://127.0.0.1:8000/api/health
# {"ok":true,"version":"1.6.0","database":"ok"}

curl -fsS https://kanacho.example.com/api/health
curl -fsS https://kanacho.example.com/api/lessons
curl -fsS -I https://kanacho.example.com/sw.js
```

- `/api/health` 必须返回 `ok: true`、`version: "1.6.0"`、`database: "ok"`；数据库不可用时返回 HTTP 503 与 `database: "unavailable"`。
- 首次访问页面后确认前端源码包含 `window.KANACHO_BACKEND = true;`（后端托管时自动注入），未配置后端而直接打开 `index.html` 时前端继续使用内置 `js/content.js`。
- 确认 `/manifest.webmanifest` 返回 200 且 Content-Type 为 `application/manifest+json`，`/sw.js` 返回 200 且带 `Cache-Control: no-cache` 与 `Service-Worker-Allowed: /`，`/icons/icon-192.png` 等本地图标可访问。
- 按 [deploy/CHECKLIST.md](../deploy/CHECKLIST.md) 第 8 节逐项完成注册（验证码 / 弱密码） / 登录失败锁定 / 忘记密码提示 / 管理员重置密码 / 学习报告 / PWA / 好友 / 班级 / 排行榜 / 管理员在线课时 / 导出导入验收。
- 旧版 `python3 server.py` 仅提供静态托管与 `/api/chat`，不包含 v1.6.0 的账号、验证码防刷、社交、在线课时、用户管理与学习报告等接口。

## 9. 升级与回滚

- 升级前备份数据库与当前发布包；解压新版本后重新执行 `.venv/bin/python backend/init_db.py` 完成幂等迁移。
- v1.6.0 数据库表结构无变化（仍为 `users`、`sessions`、`sync_data`、`practice_records`、`friendships`、`classes`、`class_members`、`lessons` 8 张表），但 `init_db.py` 仍可安全重复执行；验证码、注册 / 登录 / 聊天限频与登录失败计数在后端进程内存中，重启服务后清零。
- 重启服务：`sudo systemctl restart kanacho`，随后检查 `/api/health` 的版本号与 `database` 状态。
- 静态资源由后端读取文件，升级后无需单独构建；如修改过 `content/` 或课程 JSON，需运行 `python3 tools/validate_content.py && python3 tools/build_content.py` 重新生成 `js/content.js`。
- PWA 静态资源由同一发布包提供（`manifest.webmanifest`、`sw.js`、`icons/`）；升级后 Service Worker 的缓存版本随发布更新，页面激活新 SW 时会清理旧版本缓存，用户刷新或重新打开页面即可获取新版本。
- 回滚：恢复上一版本代码与数据库备份，重新执行 `init_db.py`（如旧版本无新表可忽略）并重启服务。
- 在线课时保存在数据库 `lessons` 表中，与静态 `js/content.js` 合并展示；备份数据库时不要遗漏 `lessons` 表。

## 10. 安全与运维提醒

- 仅通过 HTTPS 对外提供服务；HTTP 只保留跳转与证书验证路径。HTTPS 同时是 PWA 安装 / Service Worker、语音录音与麦克风权限等安全上下文能力的前提。
- 数据库、`.env`、备份文件都只允许运行用户 / 管理员访问；不要把 `.env` 备份进 Web 根目录。
- 定期备份并验证恢复；配置 `/api/health` 监控、日志轮转与磁盘告警。
- 成绩提交、注册 / 登录 / `/api/chat` 限频、登录失败锁定与验证码均为单进程内存计数，多 worker / 多实例部署时各自计数；如需严格全局限频请结合 Nginx 限流或共享存储。
- 保留并正确设置反向代理的 `X-Real-IP` / `X-Forwarded-For` 请求头，使按 IP 的认证限频与登录失败锁定准确生效；后端端口只监听回环 / 内网，禁止公网直连。
- 管理员重置密码生成的临时密码只在响应中返回一次，请通过安全渠道交付用户并提醒登录后立即修改；重置会立即使目标用户所有会话失效。
- Service Worker 只缓存同源核心静态资源，不缓存 `/api/` 响应、登录令牌、验证码或学习数据；升级发布时更新 `sw.js` 缓存版本并确认旧缓存可被清理。
- 怀疑数据库密码、会话、临时密码或 AI Key 泄露时立即更换并重启服务。
