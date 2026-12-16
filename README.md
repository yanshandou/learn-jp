# かな帖 · 五十音入门

面向中文学习者的日语五十音学习站：完整覆盖平假名、片假名的清音、浊音 / 半浊音与拗音，共 **208 个假名**，内置五十音图、10 种练习模式、学习记录与排行榜、AI 助教及可选的 Gemini Live 实时语音对话。

v1.2.0 新增可选的云端后端（FastAPI + Uvicorn + MySQL 5.7/8.0 兼容）：账号注册 / 登录 / 登出、每用户云端进度同步、全站排行榜、成绩提交与 `/api/chat` 代理，并在同一进程托管静态站点。前端继续坚持**本地优先**：不配置、不登录时不发起任何云请求，直接打开 `index.html`（`file://`）即可离线使用全部基础功能；项目不依赖任何前端框架、构建工具或外部 CDN。

## 功能概览

### 五十音图

- 平假名 / 片假名切换，清音 46、浊音 · 半浊音 25、拗音 33，共 104 个假名格。
- 点击假名打开详情，显示罗马音、记忆提示，并可播放系统日语语音（浏览器支持时）。
- 跟读录音与评分：在安全上下文（`http://localhost` 或 HTTPS）且浏览器支持录音时可用；不支持时自动降级并提示。
- **打码自测**：一键遮住罗马音，点击假名格可单独揭晓 / 盖回，支持「全部揭晓」「全部盖回」；假名格为原生按钮，支持键盘 Enter / Space 与 `aria-pressed`，开关状态持久化。
- 假名格右上角显示闪卡掌握标记：✓ 已掌握、↻ 待复习；点击详情弹窗在打码模式下不会误触发。

### 10 种练习模式

共同特性：题目范围可配置（平假名 / 片假名 / 混合，清音 / 浊音 · 半浊音 / 拗音 / 全部），题量可选 10 或 20；答题有即时反馈、连对与正确率统计、计时；完成一轮后写入本地排行榜并显示朱印评价（全对 / 优秀 / 合格 / 加油）。登录云端账号后完成练习，会自动向云端提交一条成绩记录用于全站榜。

1. **看假名选罗马音**：四选一，巩固假名 → 读音。
2. **听发音选假名**：听系统日语发音辨认假名；无语音环境自动降级为显示罗马音。
3. **看罗马音选假名**：四选一，巩固读音 → 字形。
4. **闪卡记忆**：翻开卡片后自评「✓ 会了 / ✗ 再练」（点击或键盘 1 / 2，空格翻牌）。每个假名有「未评 / 已掌握 / 待复习」状态；「再练」的假名进入复习队列，可继续从练习页「复习待复习」集中复习。完成一组后显示总结、朱印与可继续练习未掌握假名的入口。
5. **配对翻牌**：4 × 3（6 对）、5 × 4（10 对）、6 × 4（12 对）三种难度，把假名与罗马音配对。
6. **混合挑战**：随机混合看假名、听发音、看罗马音三种题型。
7. **看假名打罗马音**：键盘输入罗马音；兼容常见异体写法（如 `shi / si`、`chi / ti`、`tsu / tu`、`fu / hu`、`ji / zi`、`wo / o`、`n / nn`、`sya / sha` 等）；自动归一化大小写、全角半角、空白与标点；Enter 提交，Esc 清空；答错显示正确答案、你的输入与易混提示。
8. **看罗马音打假名**：根据罗马音输入平假名或片假名；自动忽略空白与标点并归一化半角片假名；写错假名类型（平 / 片假名混淆）时给出文字提示；同样支持 Enter 提交与 Esc 清空。
9. **假名拼合**：从打乱的词块（目标词块 + 小假名 / 促音 / 浊点等干扰项）中点击拼出目标读音，答案槽可点击或 Backspace 撤回；共 12 个自编词（きょう、がっこう、きって、しゅみ、おちゃ 等），按一次拼对与错误次数计分，记录用时，完成后显示得分率、朱印并写入排行榜。
10. **单行微课**：12 节按行 / 类别划分的短课（あ行～わ行・拨音、浊音・半浊音、拗音），每节包含「今日目标 → 拆音 / 说明 → 易错点 → 2 分钟小测 → 明日复习」。易错点覆盖 シ / ツ、ソ / ン、ぬ / め、ね / れ / わ、っ / つ、大小写拗音等；小测为输入式默写，完成后记录成绩，可一键把本节假名加入复习队列。

### 学习记录与排行榜

- 统计卡片：累计答题、总正确率、最佳连对、已掌握假名与待复习数量。
- 各模式表现：按模式统计答题数、正确率与最佳正确率。
- 个人排行榜：按模式分组，按用时从短到长排序，首次或更快成绩标记 NEW。
- 全站排行榜：学习记录页排行榜可切换「个人榜 / 全站榜」，全站榜公开可看，按模式筛选，展示 Top 20（每用户取最好成绩），包含用户名、用时、正确率与说明。
- 错题本：答错的假名自动收集，附短解析（易混提示 / 记忆要点），答对后自动移出，可清空。
- 重置全部进度：一次清空答题统计、排行榜、错题本、闪卡掌握记录、复习队列与微课完成记录。

### 云端账号（可选）

学习记录页顶部提供「云端账号」区，未登录时保持纯本地模式，不发起任何网络请求：

- **服务器地址**：默认同源（留空即当前站点），也可填写自定义 `http://` 或 `https://` 接口地址；只有用户点击保存或执行云端操作时才访问该地址，页面加载时不联网。
- **注册 / 登录 / 登出**：中文错误提示（用户名或密码错误、用户名已被注册、登录已过期等）；登录状态与用户名保存在本机浏览器 `localStorage` 的 `kanacho:cloud:v1`，刷新后保持。
- **上传进度到云端**：把当前学习进度快照（统计、掌握记录、错题本、复习队列、微课、成绩记录与偏好）保存到当前账号，服务端有大小上限（默认 512 KiB），超出时返回中文错误提示。
- **从云端恢复**：把云端保存的快照写回本地并刷新界面，覆盖前会二次确认；本地与云端为整份快照覆盖（后保存者生效），不做自动合并。
- **成绩自动提交**：已登录时完成练习 / 闪卡 / 微课等一轮后自动提交成绩到全站榜；失败时在页面提示且不影响本地记录。
- 账号会话令牌仅以 SHA-256 摘要存入服务端数据库；密码使用 PBKDF2-HMAC-SHA256 加盐哈希，不保存明文。

### AI 助教与语音

- 页面右下角「AI 助教」面板：默认使用**内置离线基础答疑**，不发起网络请求即可回答常见五十音问题，会结合当前题目、错题本、掌握统计等上下文。
- **页面上下文框选与高亮**：
  - 点击助教面板中的「框选上下文」进入框选模式：鼠标悬停显示截图式选框，点击可选中题目卡、选项、假名格、闪卡、弹窗或任意讲解句子 / 段落；拖拽可一次框选区域内的相关元素，移动端点按即可选中。
  - 选中元素会生成可删除的引用 chip（如「已引用：题目卡 · し」「已引用：讲解文字 · …」），支持同时引用多个元素；退出框选后页面保留选中高亮框，滚动或窗口缩放时自动重新对齐。
  - 发送问题时会把引用元素的完整文本、关联假名读音与题目内容作为引用上下文注入请求；离线答疑也会先依据引用原文作答，可直接追问「这句什么意思 / 怎么读」。
  - 点击「高亮 AI 上下文」可开关当前自动上下文可视化：用虚线框与标签标出 AI 正在使用的当前题目、假名详情、闪卡、翻牌板、拼合目标或微课内容，切换题目或窗口变化时自动更新。
  - 框选与高亮完全基于 DOM overlay（`getBoundingClientRect` + `fixed`），不截屏、不加载外部资源；支持 `Esc` / 取消按钮退出，提供 `aria-pressed`、`aria-live` 播报与无障碍标签。
- **AI 设置（可选）**：
  - Base URL、API Key、模型名：兼容 OpenAI 格式的 `/chat/completions` 接口；设置只保存在本机浏览器 `localStorage`。
  - 后端已并入原 `server.py` 的 `/api/chat` 代理：运行 `python3 backend/app.py` 后，可在 AI 设置中把 Base URL 填为 `/api/chat`，API Key 可只配置在服务端 `.env` 的 `AI_API_KEY`（无需下发到浏览器）。旧的 `python3 server.py` 仍可单独使用。
  - 浏览器支持时也提供浏览器内置 Prompt API 通道（以实际浏览器能力为准）。
  - 提供「测试连接」「清除配置」。
- **浏览器语音输入与朗读**：基于 Web Speech API 的语音识别与朗读（支持度取决于浏览器与系统语音包），需要麦克风权限，建议在 `http://localhost` 或 HTTPS 下使用。
- **Gemini Live 实时语音（可选）**：在 AI 助教设置中填写 Gemini API Key、Live 模型名与音色后，可从「Live 语音」进入实时语音对话；字幕会显示在面板中。API Key 仅保存在本机浏览器，由浏览器直连 Gemini Live 接口；需通过 `localhost` 或 HTTPS 打开并允许麦克风权限，模型名与音色以 Google 官方当前可用列表为准。
- 页面加载时不访问外部网络；只有在你保存并主动发送 AI 请求、开启 Live 对话，或主动执行云端账号 / 同步 / 全站榜操作时，才会访问你配置的接口地址。

### 其他

- 提示音开关（顶部导航栏 ♪）：可关闭 / 开启答对、答错、完成等轻量提示音，设置持久化。
- 移动端响应式布局，支持 360px 及以上宽度。

## 使用方法

### 直接打开（离线）

解压 `kanacho-site.zip` 后双击 `index.html` 即可使用五十音图、打码自测、全部练习模式、闪卡、假名拼合、单行微课、学习记录与离线 AI 助教。`file://` 下语音朗读、录音跟读、实时语音等依赖浏览器安全上下文的能力会受限并自动降级；云端账号需要部署并连接后端后使用。

### 本地静态服务器

```bash
# 在项目根目录
python3 -m http.server 8765
# 浏览器打开 http://127.0.0.1:8765/
```

### 带本地 AI 代理的静态服务器（旧版兼容）

```bash
python3 server.py                    # 默认 http://127.0.0.1:8765/
python3 server.py --port 9000
python3 server.py --base-url https://api.openai.com/v1
```

启动后在「AI 助教 → 设置」中把 Base URL 填为 `/api/chat`，即可经本机代理转发到 OpenAI 兼容接口，避免浏览器 CORS 问题。`server.py` 仅使用 Python 标准库，API Key 优先读取请求头 `Authorization: Bearer ...`，其次读取 `--api-key` 参数或环境变量 `AI_API_KEY`。v1.2.0 起推荐使用下方后端启动方式，它同时提供静态站点、账号 / 同步 / 排行榜与相同的 `/api/chat` 协议。

## 部署云端后端（v1.2.0）

后端基于 FastAPI + Uvicorn + PyMySQL，同一进程同时托管静态站点（`index.html`、`favicon.svg`、`css/`、`js/`）和 `/api/*` 接口，不会对外暴露 `.env`、`backend/`、`tests/` 等文件。兼容 MySQL 5.7 / 8.0（以及 MariaDB 10.x），数据库与表统一使用 `utf8mb4`。

### 1. 环境要求

- Python 3.10+（推荐 3.12）。
- MySQL 5.7 / 8.0 或 MariaDB，字符集 `utf8mb4`。
- 依赖见 `requirements.txt`：`fastapi`、`uvicorn`、`pymysql`、`python-dotenv`、`cryptography`、`httpx`。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 建立数据库与最小权限账号

使用有管理权限的 MySQL 账号执行（请把 `改成强密码` 换成你自己的随机强密码，不要使用示例值）：

```sql
CREATE DATABASE kanacho CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'kanacho'@'127.0.0.1' IDENTIFIED BY '改成强密码';
GRANT ALL PRIVILEGES ON kanacho.* TO 'kanacho'@'127.0.0.1';
FLUSH PRIVILEGES;
```

- 如果后端与 MySQL 不在同一台机器，把 `@'127.0.0.1'` 改为后端服务器的内网 IP，并限制数据库只监听内网 / 本机。
- 若使用 MySQL 8 的默认认证插件 `caching_sha2_password`，`requirements.txt` 中的 `cryptography` 已支持；也可继续使用 `mysql_native_password` 兼容旧客户端。
- 表结构使用 `utf8mb4_unicode_ci`（MySQL 5.7 与 8.0 均支持），不使用仅 8.0 可用的排序规则。

### 3. 配置环境变量

在项目根目录复制示例文件并修改（`.env` 已被 `.gitignore` 忽略，**绝不要把真实密码或 API Key 提交到仓库**）：

```bash
cp .env.example .env
chmod 600 .env
```

主要变量：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `DB_HOST` / `DB_PORT` | MySQL 地址与端口 | `127.0.0.1` / `3306` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | 数据库账号、密码与库名 | `kanacho` / 空 / `kanacho` |
| `APP_HOST` / `APP_PORT` | 后端监听地址与端口 | `127.0.0.1` / `8000` |
| `STATIC_DIR` | 静态文件目录，留空使用项目根目录 | 空 |
| `CORS_ORIGINS` | 允许的跨域来源，英文逗号分隔；`*` 表示任意来源 | `*` |
| `SESSION_TTL_DAYS` | 登录会话有效天数 | `30` |
| `SYNC_MAX_BYTES` | 单用户云端进度快照大小上限（字节） | `524288`（512 KiB） |
| `DB_CONNECT_TIMEOUT` | 数据库连接超时（秒） | `10` |
| `AI_BASE_URL` | `/api/chat` 默认上游（OpenAI 兼容，不带 `/chat/completions`） | `https://api.openai.com/v1` |
| `AI_API_KEY` | 服务端 AI Key，为空时需由客户端请求头携带 | 空 |
| `AI_TIMEOUT` | 上游 AI 请求超时（秒） | `45` |

### 4. 初始化数据表

```bash
# 方式一：推荐（可重复执行，不会删除已有数据；需要 DB 用户有建库权限时也会自动创建数据库）
python3 backend/init_db.py

# 方式二：DB 用户仅有建表权限时，先手工建库再导入表结构
mysql -u kanacho -p kanacho < backend/schema.sql
```

数据表共 4 张：`users`（账号与加盐密码哈希）、`sessions`（会话 token 的 SHA-256 摘要与过期时间）、`sync_data`（每用户一份 JSON 进度快照）、`practice_records`（练习成绩，用于全站榜）。全部为 InnoDB + `utf8mb4`，兼容 MySQL 5.7 / 8.0。

### 5. 启动后端

```bash
# 读取项目根目录 .env 后启动（默认 http://127.0.0.1:8000/）
python3 backend/app.py

# 或直接用 uvicorn 启动
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

启动后：

- 浏览器访问 `http://127.0.0.1:8000/` 即为完整站点（前端与 API 同源，云端账号的服务器地址留空即可）。
- 接口文档：`http://127.0.0.1:8000/api/docs`；健康检查：`GET /api/health`。
- 前端也可继续单独用静态服务器托管，在「学习记录 → 云端账号」中把服务器地址填为后端地址（如 `http://127.0.0.1:8000`）；此时后端 `.env` 的 `CORS_ORIGINS` 应包含前端来源。

### 6. systemd 示例（Linux 服务器）

假设项目部署在 `/opt/kanacho`，虚拟环境在 `/opt/kanacho/.venv`，运行用户为 `kanacho`：

```ini
[Unit]
Description=Kanacho site and cloud backend
After=network.target mysql.service

[Service]
Type=simple
User=kanacho
Group=kanacho
WorkingDirectory=/opt/kanacho
EnvironmentFile=/opt/kanacho/.env
ExecStart=/opt/kanacho/.venv/bin/python backend/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now kanacho
sudo systemctl status kanacho
```

生产环境建议用 Nginx / Caddy 反向代理并配置 HTTPS，后端只监听 `127.0.0.1:8000`（或内网地址），同时把 `CORS_ORIGINS` 收紧为实际站点来源；HTTPS 下网页的语音、录音等安全上下文能力也能正常使用。

### 公网 MySQL 安全提醒

- **不要将 3306 端口暴露到公网**：MySQL 只监听 `127.0.0.1` 或内网网卡，用防火墙 / 云安全组限制来源，仅允许后端服务器访问；远程管理请走 SSH 隧道或堡垒机。
- 为应用创建专用最小权限账号，只授予 `kanacho.*` 权限，不要使用 `root`；密码使用随机强密码，不要复用其他服务密码。
- `.env` 权限设为 `600`，不要提交到 Git、不要打进压缩包或贴到日志 / 聊天中；怀疑泄露时立即修改数据库密码与 `AI_API_KEY`。
- 线上收紧 `CORS_ORIGINS`，不要长期保留 `*`；按需缩短 `SESSION_TTL_DAYS`。
- 定期备份数据库（至少 `users`、`sync_data`、`practice_records`）并验证可恢复；及时安装 MySQL 与 Python 依赖的安全更新。
- 建议只通过 HTTPS 对外提供服务，避免账号密码与会话令牌在明文链路中传输；后端默认不记录密码与 token。

### 接口概览

所有错误统一返回 `{"error": {"message": "中文提示", "code": "..."}}`，需登录接口使用 `Authorization: Bearer <token>`；`/api/docs` 提供交互式 OpenAPI 文档。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查（含数据库连通性） |
| `POST` | `/api/auth/register` | 注册并登录（用户名 2–20 位字母 / 数字 / 下划线 / 连字符 / 中文，密码 6–128 位） |
| `POST` | `/api/auth/login` | 登录，返回 token 与用户信息 |
| `POST` | `/api/auth/logout` | 登出并使当前 token 失效 |
| `GET` | `/api/auth/me` | 当前登录用户信息 |
| `GET` | `/api/sync` | 获取当前用户云端进度快照 |
| `PUT` | `/api/sync` | 保存当前用户云端进度快照（JSON，默认上限 512 KiB，超出返回 413） |
| `POST` | `/api/scores` | 提交一条练习成绩（需登录：模式、用时、正确率、说明） |
| `GET` | `/api/leaderboard?mode=all` | 公开全站榜 Top 20；`mode` 省略或为 `all` 时每用户取跨模式最好成绩，指定模式时取该模式最好成绩 |
| `POST` | `/api/chat` | AI 代理（兼容原 `server.py` 协议），API Key 优先读取请求头，其次使用服务端 `AI_API_KEY` |

排行榜支持的模式：`kana2romaji`、`listening`、`romaji2kana`、`dict-kana2romaji`、`dict-romaji2kana`、`mix`、`flash`、`memory:4x3`、`memory:5x4`、`memory:6x4`、`build`、`lesson`、`review`。

> 说明：本项目仅作为本地静态站点与代码仓库 / Release 分发，不提供在线托管站点或 GitHub Pages 部署。

## 项目结构

```text
.
├── index.html          # 页面结构与内联 SVG 图标
├── favicon.svg
├── css/
│   └── style.css       # 全站样式（含移动端适配）
├── js/
│   ├── data.js         # 208 个假名数据（读音、行、类型、记忆提示）
│   ├── score.js        # 跟读评分纯函数
│   ├── live.js         # Gemini Live 实时语音模块
│   ├── tutor.js        # AI 助教、离线答疑、语音与设置
│   └── app.js          # 五十音图、打码、练习、闪卡、拼合、微课、进度、云端账号
├── backend/
│   ├── app.py          # FastAPI 应用：账号 / 同步 / 排行榜 / AI 代理 / 静态托管
│   ├── config.py       # 环境变量与 .env 配置
│   ├── db.py           # MySQL 连接与建库建表
│   ├── security.py     # 密码哈希、token 摘要、输入校验
│   ├── init_db.py      # 数据库初始化入口
│   └── schema.sql      # 表结构（MySQL 5.7/8.0，utf8mb4）
├── server.py           # 旧版本地静态服务器 + /api/chat 代理（Python 标准库）
├── requirements.txt    # 后端 Python 依赖
├── .env.example        # 环境变量示例（不含真实凭据）
├── tests/
│   ├── smoke.py        # Playwright 端到端冒烟测试
│   └── test_backend.py # 后端 API 与安全逻辑测试
├── README.md
└── .gitignore
```

## 测试

### 后端 API 测试

`tests/test_backend.py` 覆盖密码 / token 安全工具、建表与静态托管白名单、注册登录登出与鉴权、参数校验与中文错误、云同步往返 / 隔离 / 大小上限、成绩提交与排行榜每用户最优 / 并列 / 模式过滤 / Top 20、`/api/chat` 的模拟上游成功与错误分支、数据库不可用等。默认使用测试库 `kanacho_test`（可用 `TEST_DB_NAME` 覆盖），连接不上数据库时会打印 SKIP 并返回 0；设置 `KANACHO_REQUIRE_DB=1` 可要求必须连库：

```bash
DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=kanacho DB_PASSWORD='你的测试库密码' \
  TEST_DB_NAME=kanacho_test python3 tests/test_backend.py
```

### 前端回归测试

回归测试基于 Python Playwright 与系统 Chromium（`/usr/bin/chromium`），覆盖数据模型、五十音图、打码自测、弹窗、跟读评分、练习设置、全部练习模式、输入默写（异体 / 归一化 / 错题本 / 排行榜）、闪卡自评与复习队列、假名拼合、单行微课、提示音、学习记录与重置、本地排行榜、AI 助教离线 / 上下文 / 模拟接口 / Prompt API / 本地代理 / 语音降级、页面上下文框选与高亮（hover、点击多选、拖拽框选、任意句子引用、chip 增删、离线引用答疑、自动上下文高亮、滚动 / 缩放对齐、移动端点按、Esc 与 aria）、模型请求引用注入、Gemini Live 模块与面板、云端账号与全站排行榜（模拟 API：注册登录登出、上传恢复、自动提交成绩、全站榜筛选 / 空状态 / 重试、401 清会话、XSS 转义）、移动端 390px / 360px 响应式、`file://` 打开与零外部依赖检查。

```bash
# 终端 1：启动本地静态服务器
python3 -m http.server 8765

# 终端 2：运行完整回归
python3 tests/smoke.py
```

## 隐私与数据

- 不包含统计、广告或第三方前端依赖，不加载外部字体、脚本或样式。
- 未登录云端账号时，学习进度、错题本、闪卡掌握状态、复习队列、微课记录、本地排行榜、提示音设置只保存在浏览器 `localStorage` 的 `kanacho:v1`，不会上传；页面加载时不发起任何云请求或外部请求。
- 登录云端账号后，用户名、服务器地址与会话令牌保存在本机 `localStorage` 的 `kanacho:cloud:v1`；只有点击「上传进度到云端」、点击「从云端恢复」或完成练习自动提交成绩时才会访问你配置的后端。云端同步会保存整份学习进度快照；全站榜会公开展示用户名、模式、用时、正确率与成绩说明。
- AI 助教的 Base URL、API Key、模型名与 Gemini Live 配置只保存在本机浏览器 `localStorage`，不会写入代码仓库；发送请求时才会提交给你配置的服务端点。使用后端 `/api/chat` 代理时，Key 可只配置在服务端 `.env` 的 `AI_API_KEY`。
- 后端不保存明文密码（PBKDF2-HMAC-SHA256 加盐哈希），数据库仅保存会话 token 的 SHA-256 摘要；请自行妥善保管数据库、`.env` 与备份。
- 清理浏览器站点数据或更换设备后本地学习记录会重新开始；已上传到云端的快照可在同一账号下恢复。

## 已知限制

- 日语朗读、语音识别、录音与实时语音依赖浏览器能力、系统语音包与麦克风权限，不同设备体验可能不同；不支持时会自动降级或提示。
- 五十音数据、假名拼合词与微课文字均为项目内自编内容；AI 助教回答与 Live 字幕由模型生成，可能出错，仅供参考。
- Gemini Live 的模型名、音色与可用性以 Google 官方当前列表为准，可在设置中自行修改。
- 云端账号提供注册 / 登录 / 登出与每用户快照同步，不包含邮箱验证、找回密码、修改密码或账号注销功能；云端同步为整份快照覆盖（后保存者生效），不做自动冲突合并；全站排行榜进度数据公开可查。
- 未部署云端后端时，站点仍可完全离线使用本地功能；此时云端账号与全站榜会给出中文错误提示，不影响本地学习。
