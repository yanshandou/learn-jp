# 部署上线检查清单（v1.6.0）

按顺序逐项确认；`[ ]` 全部勾选后再对外开放访问。示例中的域名、路径、账号与密码均需替换为你自己的实际值，**不要把真实密码、token 或 `.env` 提交到仓库或打进压缩包**。

## 1. 服务器与依赖

- [ ] 准备 Linux 服务器（Python 3.10+，推荐 3.12）与 MySQL 5.7 / 8.0 或 MariaDB 10.x，数据库使用 `utf8mb4`。
- [ ] 部署目录（示例 `/opt/kanacho`）已放入发布包内容，运行用户（示例 `kanacho`）对目录有读取权限、对日志目录可写。
- [ ] `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` 安装依赖成功。
- [ ] 服务器时间同步正常（证书校验、会话过期与成绩时间依赖 UTC 时间）。

## 2. 数据库与最小权限账号

- [ ] 已为应用创建专用数据库与账号，只授予业务库权限，不使用 `root`，密码为随机强密码。
- [ ] 数据库只监听 `127.0.0.1` 或内网地址；防火墙 / 安全组不向公网开放 3306。
- [ ] 如后端与数据库分离，数据库账号的来源主机限制为后端服务器地址。

```sql
CREATE DATABASE kanacho CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'kanacho'@'127.0.0.1' IDENTIFIED BY '替换为你自己的强密码';
GRANT ALL PRIVILEGES ON kanacho.* TO 'kanacho'@'127.0.0.1';
FLUSH PRIVILEGES;
```

## 3. `.env` 必填与安全

- [ ] 已执行 `cp .env.example .env && chmod 600 .env`，文件属主为运行用户。
- [ ] `DB_HOST`、`DB_PORT`、`DB_USER`、`DB_PASSWORD`、`DB_NAME` 已按实际环境填写并可连通。
- [ ] `APP_HOST=127.0.0.1`、`APP_PORT=8000`（由 Nginx 反代，后端端口不对公网直接开放）。
- [ ] `STATIC_DIR=` 留空（使用项目根目录）或填写正确的静态文件目录。
- [ ] `CORS_ORIGINS` 已收紧为实际站点来源（例如 `https://kanacho.example.com`），不要在生产长期保留 `*`。
- [ ] `ADMIN_USERNAMES` 已填写管理员用户名（逗号分隔，忽略大小写；这些账号可在前端维护在线课时、查看用户并重置密码；留空则无人可进入课程管理 / 用户管理）。
- [ ] 按需设置 `SESSION_TTL_DAYS`、`SYNC_MAX_BYTES`、`SCORE_RATE_LIMIT`、`SCORE_RATE_WINDOW`、`DB_CONNECT_TIMEOUT`。
- [ ] 按需调整安全防刷相关变量：`AUTH_RATE_WINDOW`、`REGISTER_RATE_LIMIT`、`LOGIN_RATE_LIMIT`、`LOGIN_FAILURE_LIMIT`、`LOGIN_FAILURE_WINDOW`、`CAPTCHA_TTL`、`CHAT_RATE_LIMIT`、`CHAT_RATE_WINDOW`（不填使用 `.env.example` 默认值）。
- [ ] `AI_BASE_URL` / `AI_API_KEY` / `AI_TIMEOUT` 按需配置；不启用服务端 AI 代理时保持 `AI_API_KEY=` 为空。
- [ ] `.env` 未被提交到 Git、未被复制进发布包、未出现在日志或截图中。

## 4. 初始化数据库

- [ ] 在项目目录执行 `.venv/bin/python backend/init_db.py`（或 `python3 backend/init_db.py`），确认输出「数据库初始化完成」。
- [ ] 旧版升级同样执行一次 `init_db.py`：会幂等创建/更新 8 张表，并为旧库补齐 `users.is_admin` 与 `sync_data.version`（保留已有数据）。v1.6.0 表结构无变化，仍可安全重复执行。
- [ ] 若数据库账号没有建库权限，先手工建库，再执行 `mysql -u kanacho -p kanacho < backend/schema.sql`。
- [ ] 确认存在 `users`、`sessions`、`sync_data`、`practice_records`、`friendships`、`classes`、`class_members`、`lessons` 共 8 张表。

## 5. 启动后端

- [ ] 安装 systemd 服务：复制 `deploy/kanacho.service` 到 `/etc/systemd/system/kanacho.service` 并按实际路径 / 用户修改。
- [ ] `sudo systemctl daemon-reload && sudo systemctl enable --now kanacho` 启动成功。
- [ ] `sudo systemctl status kanacho` 显示 `active (running)`，日志无数据库连接错误或启动异常。
- [ ] 本机访问 `curl -fsS http://127.0.0.1:8000/api/health` 返回 200。

## 6. 健康检查与版本确认

- [ ] `/api/health` 返回 JSON：`{"ok":true,"version":"1.6.0","database":"ok"}`。
- [ ] `version` 为当前发布版本（v1.6.0）。
- [ ] `database` 为 `ok`（数据库连通）；若为 `unavailable` 并返回 HTTP 503，请检查数据库服务、账号权限与 `.env` 后重启。
- [ ] 本机访问 `/` 返回站点页面且包含 `window.KANACHO_BACKEND = true;`（前端据此加载在线课时合并；未注入时仍可使用内置静态课程）。
- [ ] `curl -fsS http://127.0.0.1:8000/api/lessons` 返回 200，`sources.static` ≥ 1，`sources.online` 与数据库中已发布在线课时数量一致。
- [ ] `GET /api/auth/captcha` 返回 200 且包含 `captchaId`、`question`、`expiresIn`、`expiresAt`；`/manifest.webmanifest` 返回 200（`application/manifest+json`），`/sw.js` 返回 200（`Cache-Control: no-cache`、`Service-Worker-Allowed: /`），`/icons/` 下图标可访问。

## 7. Nginx 反向代理与 HTTPS

- [ ] 按实际域名与证书路径修改 `deploy/nginx-kanacho.conf`，复制到 `/etc/nginx/sites-available/kanacho` 并启用链接到 `sites-enabled/`。
- [ ] 已为域名签发有效 TLS 证书并配置自动续期（如 certbot）；80 端口跳转到 443。
- [ ] `sudo nginx -t` 通过后 `sudo systemctl reload nginx`。
- [ ] 公网访问 `https://kanacho.example.com/api/health` 返回 `{"ok":true,"version":"1.6.0","database":"ok"}`。
- [ ] 确认 8000（后端）与 3306（数据库）未对公网开放；仅 80 / 443 对外。
- [ ] 确认 Nginx 已转发 `X-Real-IP` 与 `X-Forwarded-For`（示例配置已包含，由 Nginx 覆盖），供后端按客户端 IP 做注册 / 登录限频与登录失败锁定；后端不直接对公网暴露。
- [ ] 确认站点通过 HTTPS 访问（PWA / Service Worker 需要 HTTPS，`localhost` / `127.0.0.1` 例外）；`/manifest.webmanifest` 与 `/sw.js` 未被配置长缓存。
- [ ] 可选：在 Nginx 配置中为 `/api/chat`、`/api/auth/*`、`/api/scores` 增加限流。

## 8. 上线后功能验收

- [ ] 打开站点可正常显示五十音图与静态课程；未登录、未配置服务器地址时页面加载不发起 `/api/` 请求（带后端同源时仅请求公开 `/api/lessons`）。
- [ ] 登录 / 注册表单可见「安全验证」验证码（聚焦表单或点击题面 / 「换一题」时获取，页面加载不提前请求）；缺失 / 错误 / 复用验证码提示中文并刷新；`aaaaaa`、`123456` 等弱密码被拒绝并提示原因。
- [ ] 连续错误登录同一账号 5 次后，第 6 次即使密码正确也返回 429 并提示「登录失败次数过多，请稍后再试」；等待窗口结束或成功登录后恢复。
- [ ] 登录表单「忘记密码？」展开联系管理员提示；管理员登录后在学习记录页看到「用户管理」，可加载用户列表并重置测试用户密码（二次确认），得到 `Kana-` 开头 10 位临时密码，旧密码与旧登录令牌失效，新临时密码可登录（测试后修改密码）；普通用户看不到面板且接口 403。
- [ ] 注册普通账号：学习记录页可见「好友与班级」面板与「个人榜 / 全站榜 / 好友榜 / 班级榜」四个标签，课程页无「课程管理」入口。
- [ ] 搜索并添加好友 → 对方同意 → 双方好友列表与好友榜可见；删除好友后好友榜移除。
- [ ] 创建班级生成 8 位唯一邀请码 → 另一账号输入邀请码加入 → 班级榜只显示班级成员；成员退出 / 创建者解散正常。
- [ ] 使用 `ADMIN_USERNAMES` 中的账号注册并登录：课程页出现「课程管理」，可新增（草稿 / 发布）、编辑、删除在线课时；草稿不出现在公开目录，发布后普通用户刷新即可看到并带「在线课时」来源标记；普通账号直接调用 `/api/admin/lessons` 返回 403 `admin_required`。
- [ ] 学习记录页可导出学习数据 JSON（文件名 `kanacho-backup-YYYYMMDD-HHMMSS.json`，不含云端 token 与 AI 助教 API Key）；导入 JSON 会弹出覆盖确认，取消不改变本地数据，确认后统计与偏好刷新且云端登录状态不变。
- [ ] 顶部导航「学习报告」页未登录时显示本地统计（近 7 天学习天数、总用时、正确率趋势、按模式与掌握进度 / 连续天数 / 印章）且不请求 `/api/reports/summary`；登录并提交练习后刷新可结合云端记录（来源标注、模式与每日趋势更新）。
- [ ] PWA：通过 HTTPS / localhost 打开后浏览器控制台可确认 Service Worker 注册成功、作用域为站点根；缓存版本为 `v1.6.0` 且包含 15 个核心静态资源、不包含 `/api/`；manifest 与本地图标返回 200 且无外链资源；`file://` 打开不注册 SW 且无报错。
- [ ] 浏览器控制台无报错、无失败请求；360px / 390px 移动端宽度无横向溢出。

## 9. 备份、监控与回滚

- [ ] 已配置数据库定时备份（至少 `users`、`sessions`、`sync_data`、`practice_records`、`friendships`、`classes`、`class_members`、`lessons`）并完成一次恢复演练。
- [ ] 已配置对 `/api/health` 的探活 / 监控与日志轮转。
- [ ] 保留上一版本发布包与数据库备份；升级前先备份数据库并重新执行 `init_db.py`（v1.6.0 表结构无变化，可安全重复执行）；后端验证码 / 限频计数为内存态，重启后清零。
- [ ] 怀疑 `.env`、数据库密码、临时密码或 AI Key 泄露时，立即更换对应凭据并重启服务；临时密码请通过安全渠道交付用户并提醒登录后及时修改。
