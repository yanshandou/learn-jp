# かな帖 · 开发与架构文档

> 对应代码版本：v1.4.0（commit `9eed2811a2d2e2f86fc914fef4b003ee461e6c0b`）  
> 本文依据仓库当前源码、`content/README.md`、git 提交历史与 GitHub Release（v1.0.0–v1.4.0）整理，所有功能、字段、接口与测试数字均以仓库实际实现和 Release 记录为准。  
> 面向使用与部署的概览见 [README](../README.md)，课程内容格式约定见 [content/README.md](../content/README.md)。

## 目录

1. [项目概览](#1-项目概览)
2. [开发记录](#2-开发记录)
3. [架构讲解](#3-架构讲解)
4. [后续未开发功能点](#4-后续未开发功能点)
5. [开发指南](#5-开发指南)

## 1. 项目概览

### 1.1 定位

「かな帖 · 五十音入门」是面向中文学习者的日语五十音学习站，覆盖平假名、片假名的清音、浊音 / 半浊音与拗音，共 **208 个假名**（104 个假名格 × 平 / 片两种写法）。项目坚持**本地优先**：

- 前端是零框架、零构建工具、零外部 CDN 的原生 HTML / CSS / JavaScript 单页应用，直接用 `file://` 打开 `index.html` 即可离线使用全部基础功能（含 v1.4.0 课程内容）。
- 未配置、未登录时不发起任何云请求；页面加载时不访问外部网络。
- v1.2.0 起提供可选的 FastAPI + Uvicorn + MySQL 后端，同一进程可同时托管静态站点与账号、云同步、全站排行榜、AI 代理接口。
- 当前仅以代码仓库与 Release 压缩包分发，不提供在线托管站点或 GitHub Pages 部署。

### 1.2 功能清单

| 模块 | 当前已实现能力 |
| --- | --- |
| 五十音图 | 平 / 片假名切换；清音 46、浊音 · 半浊音 25、拗音 33；假名详情弹窗、罗马音、记忆提示；系统日语语音朗读；跟读录音与参考评分；打码自测（单格揭晓 / 盖回、全部揭晓 / 全部盖回，状态持久化）；掌握标记 |
| 10 种练习模式 | 看假名选罗马音、听发音选假名、看罗马音选假名、闪卡记忆、配对翻牌（4×3 / 5×4 / 6×4）、混合挑战、看假名打罗马音、看罗马音打假名、假名拼合、单行微课 |
| 答题反馈与记录 | 即时对错反馈与解析、连对与正确率、朱印评价、错题本、各模式统计、本地个人排行榜（按模式、用时越短越靠前、NEW 标记） |
| 课程与课时 | v1.4.0 新增；课程目录、标签筛选与关键词搜索、课时详情（讲解段落 / 可朗读例句 / 词汇 / 易错点 / 小测）、小测即时解析与结果页、上一课 / 下一课、学完标记；课程词汇加入 SRS 今日复习 |
| 每日目标与打卡 | 今日题数目标（10 / 20 / 30 / 50，默认 20）、进度条、达到目标盖当日印章、连续学习天数、累计印章；历史保留最近 400 天 |
| 简化 SRS | 假名与课程词汇复习阶段，间隔按 1 → 3 → 7 → 14 天递增，答错或「没记住」重置为 1 天后；今日复习入口（优先到期假名四选一，其次词汇自评） |
| 假名描红与主题 | Canvas 手写描红板（鼠标 / 触屏、清空、下一个、平 / 片切换）；主题三态（跟随系统 / 浅色 / 深色）、页面加载前预置主题避免闪烁 |
| 云端账号（可选） | 注册 / 登录 / 登出 / 当前用户、修改密码（其他会话失效）、注销账号（删除账号及云端数据）；登录状态存本机 `localStorage` |
| 云同步 | 整份学习进度快照上传 / 恢复；服务端大小上限（默认 512 KiB）、`version` 递增、`baseVersion` / `baseUpdatedAt` 冲突检测；冲突时前端确认覆盖或取消 |
| 全站排行榜 | 登录后完成一轮自动提交成绩；`GET /api/leaderboard` 公开 Top 20，每用户取最好成绩，可按模式筛选；服务端校验模式、正确率、用时与限频 |
| AI 助教 | 离线基础答疑、OpenAI 兼容接口、浏览器内置 Prompt API（若可用）三通道；当前页面上下文与课程上下文；页面元素框选引用与自动上下文高亮；Web Speech 语音输入 / 朗读 / 连续对话；Gemini Live 实时语音（浏览器直连） |
| 后端与部署支持 | FastAPI 路由、PBKDF2 密码哈希、会话 token 摘要、MySQL 5.7 / 8.0 / MariaDB 兼容 4 张表、`/api/chat` 代理、静态站点同进程托管、`.env.example`、systemd 示例 |
| 内容工具 | `tools/validate_content.py` 课程结构与字段校验；`tools/build_content.py` 生成 `js/content.js`（`--check` 校验同步） |
| 响应式与无障碍 | 360px 及以上布局，浅 / 暗色均无横向溢出；假名格原生按钮、键盘操作、`aria-pressed`、`aria-live` 等 |

### 1.3 技术栈

| 层次 | 技术 |
| --- | --- |
| 前端 | 原生 HTML5、CSS3、ES5 风格 IIFE JavaScript；无前端框架、无打包器、无外部字体 / CDN |
| 浏览器能力 | `localStorage`、Fetch API + `AbortController`、Canvas 2D、Web Speech API（`speechSynthesis` / `SpeechRecognition`）、MediaRecorder、Web Audio API（AudioWorklet，降级 ScriptProcessor）、WebSocket、可选 `LanguageModel` Prompt API |
| 内容构建 | Python 3 脚本读取 `content/*.json` 并生成 `js/content.js`（`window.KANA_COURSE`），兼容 `file://` |
| 后端 | Python 3.10+（README 推荐 3.12）、FastAPI、Uvicorn、PyMySQL、python-dotenv、`cryptography`（MySQL 8 默认认证插件支持）、`httpx`（测试客户端依赖） |
| 数据库 | MySQL 5.7 / 8.0 或 MariaDB 10.x；InnoDB、`utf8mb4`、`utf8mb4_unicode_ci`；共 4 张表 |
| AI 接入 | OpenAI 兼容 `/chat/completions`（浏览器直连或经 `/api/chat` 代理）；浏览器内置 Prompt API；Gemini Live WebSocket（`BidiGenerateContent`，浏览器直连） |
| 测试 | Python Playwright + 系统 Chromium（`/usr/bin/chromium`）前端回归；FastAPI `TestClient` + 真实 MariaDB / MySQL 后端测试；内容校验 / 构建检查 |
| 运行环境 | `python3 -m http.server`、标准库 `server.py`、`python3 backend/app.py` 或 `uvicorn` |

### 1.4 目录结构

```text
.
├── index.html                      # 页面结构、内联主题预置脚本与 SVG 图标
├── favicon.svg
├── css/
│   └── style.css                   # 全站样式、暗色主题与移动端适配
├── js/
│   ├── data.js                     # 208 个假名数据（window.KANA）
│   ├── content.js                  # 由 tools/build_content.py 生成的课程数据（window.KANA_COURSE）
│   ├── score.js                    # 跟读参考评分纯函数（window.KanaScore）
│   ├── live.js                     # Gemini Live 实时语音模块（window.KanaLive）
│   ├── tutor.js                    # AI 助教、上下文框选、离线答疑、语音与 Live UI（window.KanaTutor）
│   └── app.js                      # 学习页面、练习、课程、SRS、记录、云同步等主逻辑（window.KanaApp / KanaCloud）
├── content/
│   ├── course.json                 # 课程元信息与课时索引
│   ├── lessons/
│   │   └── 001-a-row-greetings.json # 示例课时（5 种内容块）
│   └── README.md                   # 课程内容格式与编写约定
├── tools/
│   ├── validate_content.py         # 课程内容校验（结构、字段、题目、索引、bundle 同步）
│   └── build_content.py            # 校验并生成 js/content.js（--check 只检查）
├── backend/
│   ├── __init__.py
│   ├── app.py                      # FastAPI 应用：账号 / 同步 / 排行榜 / AI 代理 / 静态托管
│   ├── config.py                   # 环境变量与根目录 .env 读取
│   ├── db.py                       # MySQL 连接、建库、建表与幂等迁移
│   ├── security.py                 # 密码哈希、token 摘要、用户名 / 密码校验
│   ├── init_db.py                  # 数据库初始化命令行入口
│   └── schema.sql                  # 4 张表结构（MySQL 5.7 / 8.0 兼容）
├── docs/
│   └── DEVELOPMENT.md              # 本文档
├── server.py                       # 旧版兼容：本地静态服务器 + /api/chat 代理（仅标准库）
├── tests/
│   ├── smoke.py                    # Playwright 端到端回归测试（46 个测试段）
│   └── test_backend.py             # 后端 API 与安全逻辑测试
├── requirements.txt                # 后端 Python 依赖
├── .env.example                    # 环境变量示例（仅占位值）
├── README.md
└── .gitignore
```

### 1.5 运行方式

#### 方式一：直接打开（完全离线）

解压 Release 压缩包后直接双击 `index.html`（或 `file://` 打开）。可使用五十音图、课程、全部本地练习、SRS、每日目标、描红、主题、记录与离线 AI 助教；`localStorage` 键按源（`file://`）隔离。语音朗读、录音跟读、实时语音等依赖安全上下文的能力会受限并自动降级或提示。

#### 方式二：本地静态服务器

```bash
cd /path/to/kana-site
python3 -m http.server 8765
# 浏览器访问 http://127.0.0.1:8765/
```

`tests/smoke.py` 默认访问 `http://127.0.0.1:8765/index.html`，运行前端回归前需先启动该静态服务器。

#### 方式三：旧版本地服务器（静态托管 + `/api/chat` 代理）

```bash
python3 server.py                         # 默认 http://127.0.0.1:8765/
python3 server.py --host 127.0.0.1 --port 9000
python3 server.py --base-url https://api.openai.com/v1
python3 server.py --api-key <服务端 Key> --timeout 45
```

仅依赖标准库（`ThreadingHTTPServer`）。AI 设置中把 Base URL 填为 `/api/chat` 即可走本地代理，避免浏览器 CORS；API Key 优先取请求头 `Authorization: Bearer ...`，其次取 `--api-key` 或环境变量 `AI_API_KEY`。`/api/chat` 仅接受 POST，GET 等返回 405，其他路径的 POST 返回 404。

#### 方式四：后端（FastAPI + MySQL / MariaDB）

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
chmod 600 .env
# 编辑 .env：数据库账号密码、监听地址、CORS、AI_BASE_URL / AI_API_KEY 等

python3 backend/init_db.py                # 建库建表；已有旧库会幂等补列
python3 backend/app.py                    # 读取根目录 .env，默认监听 127.0.0.1:8000
# 或：python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

启动后访问 `http://127.0.0.1:8000/`（静态站与 API 同源）、`/api/health`（返回 `ok`、`version`、`database`）与 `/api/docs`（OpenAPI 文档）。也可以只把后端作为 API 服务：前端单独由静态服务器托管，在「学习记录 → 云端账号」把服务器地址填为后端地址（如 `http://127.0.0.1:8000`），并在 `.env` 的 `CORS_ORIGINS` 中允许前端来源。生产部署注意 HTTPS、反向代理、MySQL 仅内网监听、`.env` 不入库 / 不进包，详见 README。

## 2. 开发记录

### 2.1 版本时间线

以下提交时间、Release 发布时间均为 UTC，日期均为 2026-12-16；所有 tag 均指向对应提交且远程存在。

| 版本 | 提交时间（UTC） | Commit | Release 时间（UTC） | Release 标题 |
| --- | --- | --- | --- | --- |
| v1.0.0 | 06:52:00 | [e86dfa1536cff0bcc7a3f773b57774a400369f87](https://github.com/yanshandou/learn-jp/commit/e86dfa1536cff0bcc7a3f773b57774a400369f87) | 06:52:22 | [v1.0.0 · かな帖五十音入门](https://github.com/yanshandou/learn-jp/releases/tag/v1.0.0) |
| v1.1.0 | 07:11:20 | [d6be12ec90da89a0265b933b67985f62383a96e6](https://github.com/yanshandou/learn-jp/commit/d6be12ec90da89a0265b933b67985f62383a96e6) | 07:12:14 | [v1.1.0 · AI 助教页面上下文框选与高亮](https://github.com/yanshandou/learn-jp/releases/tag/v1.1.0) |
| v1.2.0 | 08:49:25 | [9afadcbffedb3b64b3b2ffa2b496ba5671a7009a](https://github.com/yanshandou/learn-jp/commit/9afadcbffedb3b64b3b2ffa2b496ba5671a7009a) | 08:49:41 | [v1.2.0 · 云端账号、云同步与全站排行榜](https://github.com/yanshandou/learn-jp/releases/tag/v1.2.0) |
| v1.3.0 | 11:50:29 | [35bcbcf7bf342faa9262a0a0f74adcbbf507dfb4](https://github.com/yanshandou/learn-jp/commit/35bcbcf7bf342faa9262a0a0f74adcbbf507dfb4) | 11:50:49 | [v1.3.0 · 每日目标、SRS、描红与暗色模式](https://github.com/yanshandou/learn-jp/releases/tag/v1.3.0) |
| v1.4.0 | 22:25:07 | [9eed2811a2d2e2f86fc914fef4b003ee461e6c0b](https://github.com/yanshandou/learn-jp/commit/9eed2811a2d2e2f86fc914fef4b003ee461e6c0b) | 22:25:25 | [v1.4.0 · 课程与课时](https://github.com/yanshandou/learn-jp/releases/tag/v1.4.0) |

### 2.2 各版本测试与发布资产

| 版本 | 验证记录 | `kanacho-site.zip` | SHA-256 |
| --- | --- | --- | --- |
| v1.0.0 | 前端冒烟 35 个测试段，2,270 条断言，0 失败 | 103,100 字节 | `1adc21ecbbe35dd626c2100ce3b027792d002b2995399b974fed23380455f922` |
| v1.1.0 | 前端回归 38 个测试段，2,447 条断言，0 失败 | 118,139 字节 | `7b93ad53e5b7de88a405271be7896753288ef3f11179fa1522413eafa573e74f` |
| v1.2.0 | 后端 447 断言 0 失败；前端 2,662 断言 0 失败；真实后端 + MariaDB 端到端通过 | 243,438 字节 | Release 说明未记录 |
| v1.3.0 | 后端 585 断言 0 失败；前端 2,994 断言 0 失败；真实 FastAPI + MariaDB 端到端 64 断言 0 失败 | 270,943 字节 | `73e3cbb24b95713be58c2e8d0f64096850611e71c2dab4030f58a2d53d68cb46` |
| v1.4.0 | 后端 587 断言 0 失败；前端 3,260 断言 0 失败（46 个测试段）；真实 FastAPI + MariaDB + Mock AI 端到端 85 断言 0 失败 | 310,156 字节 | `fb76aa161fc5aff695bddd129a121893fa1f071d1247de761b5bfd4f6419a249` |

说明：v1.4.0 发布包清单共 27 个文件，包含静态前端、`backend/`、`content/`、`tools/`、`tests/`、`server.py`、`requirements.txt`、`.env.example` 与 `README.md`；不包含 `.git`、`.env`、`.gitignore`、`kanacho-site.zip` 自身或 Python 缓存。`.env.example` 仅含占位值，`.env` 被 `.gitignore` 忽略。

### 2.3 逐版本更新摘要

**v1.0.0（初始公开版本）**

- 建立 208 个假名数据模型、五十音图、假名详情朗读与跟读录音评分、打码自测。
- 10 种练习模式：四选一、听音、闪卡、配对翻牌、混合挑战、两种键盘默写、假名拼合（12 个自编词）、12 节单行微课。
- 学习记录、错题本、本地排行榜、提示音、移动端响应式、`file://` 离线使用、零外部 CDN。
- 内置离线 AI 助教，可选 OpenAI 兼容接口、`server.py` 代理与 Gemini Live 实时语音。

**v1.1.0（AI 助教页面上下文框选与高亮）**

- AI 助教面板新增「框选上下文」：悬停选区、点击 / 拖拽多选、引用 chip 增删、`Esc` / 取消退出；选中元素与页面引用高亮框基于纯 DOM overlay（`getBoundingClientRect` + `fixed`），不截屏。
- 引用元素文本、关联假名与题目上下文注入模型请求与离线答疑；新增「高亮 AI 上下文」开关，自动标出当前题目、闪卡、翻牌、拼合、微课等上下文。
- 框选与对齐支持滚动 / resize、移动端点按与无障碍属性；新增相关回归断言，全量 2,447 条。

**v1.2.0（云端账号、云同步与全站排行榜）**

- 新增 `backend/` FastAPI 应用与 4 张 MySQL 表：`users`、`sessions`、`sync_data`、`practice_records`；PBKDF2-HMAC-SHA256 密码哈希、会话 token SHA-256 摘要、登录 / 登出 / 注册 / 当前用户。
- `GET/PUT /api/sync` 整份进度快照同步（512 KiB 默认上限）；`POST /api/scores` 成绩提交与 `GET /api/leaderboard` 公开 Top 20（每用户取最好成绩）。
- `POST /api/chat` AI 代理并入后端，兼容旧 `server.py` 协议；同进程仅暴露静态白名单文件（`index.html`、`favicon.svg`、`css/`、`js/`）。
- 前端新增云端账号区、自动提交成绩、个人榜 / 全站榜切换、401 清理会话与中文错误提示；无后端时完全回退本地模式。

**v1.3.0（每日目标、SRS、描红与暗色模式）**

- 每日目标与连续打卡：目标 10 / 20 / 30 / 50 题、当日印章、连续天数、累计印章；历史与目标纳入 `kanacho:v1` 与云同步快照。
- 简化 SRS：假名复习阶段间隔 1 → 3 → 7 → 14 天递增，答错重置；首页 / 记录页 / 练习页展示到期数与「今日复习」入口。
- 假名手写描红板（Canvas，鼠标 / 触屏、清空、下一个、平 / 片切换）；暗色模式三态循环、跟随系统、页面加载前预置主题。
- 云端账号管理：修改密码（校验旧密码、新密码不可相同、其他设备会话失效）、注销账号（前端二次确认，后端删除用户及会话 / 同步 / 成绩）。
- 云同步冲突检测与成绩提交防护：`PUT /api/sync` 支持 `baseVersion` / `baseUpdatedAt`，冲突 409 `sync_conflict`；成绩校验模式、正确率、最短用时 500ms 与进程内限频；旧库运行 `init_db.py` 自动补 `sync_data.version`。

**v1.4.0（课程与课时）**

- 新增「课程」主导航视图：课程目录（简介、继续学习、标签筛选、关键词搜索、课时卡片）、课时详情（讲解段落、可朗读例句、词汇、易错点、小测五种结构化内容块）、上一课 / 下一课、学完标记与小测结果页 / 再做一次。
- 课程源文件：`content/course.json` 与 `content/lessons/001-a-row-greetings.json`（1 门课程、1 节课时、6 个内容块，含 4 句例句、6 个词汇、4 条易错点与 5 道小测题），附 `content/README.md`、`tools/validate_content.py`、`tools/build_content.py`，离线打包为 `js/content.js`。
- 课程词汇可加入 SRS 今日复习（键 `v:<lessonId>:<index>`，立即到期，自评复用 1 → 3 → 7 → 14 天规则）；小测、词汇自评计入每日目标；课程完成状态、上次学习课时与小测作答写入 `store.course` 并随云同步快照保存。
- AI 助教上下文包含课程目录、当前课时全部内容块、小测题目 / 选项 / 答案 / 解析 / 已作答与当前未答题；框选支持课程文本与题目；离线答疑可回答当前课程 / 当前小测题。
- 后端接口与表结构保持兼容，仅版本号更新为 `1.4.0`；云同步原样保存新增 `course` 字段，无需数据库迁移。

### 2.4 关键修复与加固梳理

按 Release 记录与当前实现，版本演进中形成的关键加固点包括：

- **旧库兼容迁移**：`backend/db.py:init_database()` 在建表后查询 `information_schema.COLUMNS`，缺少 `sync_data.version` 时执行 `ALTER TABLE ... ADD COLUMN version ... AFTER payload_bytes`，保留旧数据且可重复执行。
- **避免静默覆盖云端进度**：`PUT /api/sync` 在事务内 `SELECT ... FOR UPDATE`，校验 `baseVersion` 与 `baseUpdatedAt`，不一致返回 409 `sync_conflict`；前端把冲突交给用户确认强制覆盖或取消恢复。
- **异常成绩与刷分防护**：提交成绩时校验模式白名单、正确率 0–100、用时 500–86400000 毫秒、清理 `detail`；按用户滑动窗口限频（默认 60 秒 20 条，超限 429 + `Retry-After`）。
- **账号与会话安全**：密码 PBKDF2-HMAC-SHA256（260,000 次迭代、16 字节随机盐、`hmac.compare_digest` 比较）；会话令牌仅存 SHA-256 摘要、带过期时间；修改密码使其他会话失效；注销账号清理全部关联数据。
- **错误与响应收敛**：统一中文错误 JSON 与错误码；数据库异常映射 503；`/api/` 响应 `Cache-Control: no-store`；全局 `X-Content-Type-Options: nosniff`；静态资源只暴露白名单目录 / 文件。
- **隐私与离线保障**：页面加载不发起云请求；不引入外部资源；测试包含零外部依赖扫描与 `file://` 打开检查；`.env`、zip、缓存不进入 Git。
- **内容一致性约束**：`validate_content.py` 与 `build_content.py --check` 防止课时 JSON 与生成的 `js/content.js` 漂移；课程文本在前端渲染时经 `esc()` / `escAttr()` 转义。

## 3. 架构讲解

### 3.1 总体结构

```text
浏览器（静态前端）
├─ index.html 注入主题 → 依次加载 data.js / content.js / score.js / live.js / tutor.js / app.js
├─ app.js：学习状态、练习、课程、SRS、目标、描红、主题、记录、云端账号
│   ├─ localStorage：
│   │    ├─ kanacho:v1          学习进度与偏好（可整份上传 / 恢复）
│   │    ├─ kanacho:cloud:v1    服务器地址、会话 token、用户、同步版本
│   │    └─ kanacho:tutor:v1    AI 设置、消息历史、语音与 Live 配置
│   ├─ 可选 fetch → 后端 /api/*（仅用户操作触发，不随页面加载）
│   ├─ 可选 fetch → 自定义 OpenAI 兼容接口或 /api/chat
│   └─ 可选 WebSocket → Gemini Live（浏览器直连，Key 仅存本机）
└─ tutor.js：上下文构建、引用框选、离线 FAQ、模型 / Prompt API、语音与 Live 面板

可选后端（backend/app.py）
├─ FastAPI 路由 + Pydantic 请求体 + 统一 ApiError
├─ db.py 连接 MySQL（PyMySQL，事务，UTC 会话时区）
└─ schema.sql：users / sessions / sync_data / practice_records
```

前端 `index.html` 在加载 CSS / JS 前以内联脚本读取 `kanacho:v1` 的 `prefs.theme`（无则跟随系统）写入 `<html data-theme data-theme-mode>`，避免主题闪烁；脚本依赖顺序为 `data.js → content.js → score.js → live.js → tutor.js → app.js`。主视图在 `chart`（五十音图）、`course`（课程）、`practice`（练习场）、`progress`（学习记录）之间切换。

### 3.2 前端模块职责

| 文件 | 职责与导出 |
| --- | --- |
| `js/data.js` | 定义 `ROWS`（清音 46 / 浊音·半浊音 25 / 拗音 33）、`TYPE_META`、每个假名格生成平 / 片两条 entry（共 208 条）。字段：`id`（`h:<char>` / `k:<char>`）、`char`、`script`（`hira` / `kata`）、`romaji`、`type`、`row`、`note`、`listen`（を / ぢ / づ为 `false`）。导出 `window.KANA = { rows, typeMeta, entries, byId, getEntries(script, scope) }` |
| `js/content.js` | 构建产物，不手工修改；内容为 `window.KANA_COURSE = {...}`，由 `content/` JSON 生成 |
| `js/score.js` | 跟读参考评分纯函数：`toHiragana`、`normalize`、`levenshtein`、`similarity`、`clampConfidence`、`score`；导出 `window.KanaScore` |
| `js/live.js` | Gemini Live 实时语音：WebSocket URL / setup 构建、PCM16 与 base64 转换、线性重采样、AudioWorklet / ScriptProcessor 采集、播放队列、字幕与状态、资源清理；导出 `window.KanaLive` |
| `js/tutor.js` | AI 助教：状态持久化、通道选择、模型请求与超时、系统提示与上下文格式化、页面元素框选 / 引用 / 自动高亮、离线 FAQ、Prompt API、Web Speech 输入朗读、Live 面板与字幕；导出 `window.KanaTutor` |
| `js/app.js` | 全部学习业务：假名图、弹窗、打码、描红、主题、提示音、练习设置与各模式、课程与课时、每日目标、SRS、记录与排行榜、云端账号 / 同步 / 全站榜、语音跟读实验；导出 `window.KanaApp` 与 `window.KanaCloud` |
| `index.html` | 静态 DOM 结构、弹窗 / 助教面板 / 引用 overlay 容器、移动端布局基础 |
| `css/style.css` | 全站样式、主题变量、暗色模式、响应式与描红 / 助教 / 课程等组件样式 |
| `server.py` | 旧版标准库本地服务器：静态托管 + `/api/chat` 代理（默认 8765） |
| `backend/*` | FastAPI 应用、配置、数据库、安全工具与初始化脚本 |

`window.KanaApp` 还向测试暴露纯函数 / 调试接口：`normalizeRomajiAnswer`、`normalizeKanaAnswer`、`acceptedRomajiFor`、`checkDictationAnswer`、`getConfusableHint`、`shortAnalysis`、`lessonIds`、`buildWords`、`getSrsDueCount`、`getTutorContext`、`getThemeMode`、`traceInfo` 等。`window.KanaCloud` 暴露 `getState` 与 `normalizeServerUrl`。

### 3.3 localStorage 键与数据结构

#### 1）`kanacho:v1`：学习进度与偏好

由 `defaultStore()`、`loadStore(rawOverride?)`、`saveStore()` 管理。读取时对字段做类型校验、白名单过滤与夹取（如 `wrong` 仅保留有效假名 id、`records` 最多 300 条、`recent` 每键最多 80、`goal.days` 最多 400 天、`stats.correct ≤ total`、`byMode` 正确数不超过答题数等）；`loadStore` 可接收 JSON 字符串用于云端恢复；写 `localStorage` 失败时给出提示。结构如下：

```json
{
  "stats": {
    "total": 0,
    "correct": 0,
    "bestStreak": 0,
    "sessions": 0,
    "byMode": {
      "<mode>": { "answered": 0, "correct": 0, "sessions": 0, "bestAccuracy": 0 }
    }
  },
  "wrong": { "<entryId>": { "count": 1, "at": 0 } },
  "known": { "<entryId>": true },
  "mastery": { "<entryId>": "known|review" },
  "reviewQueue": ["<entryId>"],
  "lessons": { "<lessonId>": { "done": true, "score": 0, "total": 0, "at": 0 } },
  "records": [
    {
      "id": "r:...",
      "category": "<mode|memory:4x3|review|flash|lesson|build>",
      "timeMs": 1,
      "accuracy": 0,
      "date": "ISO-8601",
      "detail": "",
      "newRecord": false
    }
  ],
  "recent": { "<poolKey>": ["<entryId>"] },
  "goal": {
    "dailyTarget": 20,
    "days": {
      "YYYY-MM-DD": { "answered": 0, "correct": 0, "target": 20, "stamped": false }
    },
    "stamps": 0
  },
  "srs": {
    "<entryId 或 v:<lessonId>:<index>>": {
      "stage": 0,
      "interval": 1,
      "due": 0,
      "last": 0,
      "lapses": 0,
      "kind": "vocab",
      "lessonId": "",
      "index": 0,
      "word": "",
      "kana": "",
      "romaji": "",
      "meaning": ""
    }
  },
  "course": {
    "completed": { "<lessonId>": true },
    "lastLessonId": "",
    "quiz": { "<lessonId>": { "answers": { "<qid>": 0 } } }
  },
  "prefs": {
    "chartScript": "hira",
    "practiceScript": "hira",
    "scope": "seion",
    "count": 10,
    "memoryLevel": "4x3",
    "chartMask": false,
    "sound": true,
    "theme": "system",
    "traceScript": "hira"
  }
}
```

- `srs` 中假名键为 `h:<char>` / `k:<char>`，只有 `stage/interval/due/last/lapses`；课程词汇键为 `v:<lessonId>:<index>`，额外保存 `kind: "vocab"` 与词条快照字段，便于离线与云同步恢复后仍能展示。
- 云端上传的 `data` 就是整份 `store` 对象；`clientUpdatedAt` 由前端附带，但服务端不存储、不参与冲突比较（只使用 `baseVersion` / `baseUpdatedAt`）。
- 重置全部进度会清空统计、排行榜、错题本、掌握、复习队列、微课、课程状态与小测、每日目标 / 印章 / 历史、SRS，并把包括主题与描红在内的偏好恢复默认。

#### 2）`kanacho:cloud:v1`：云端账号本地会话

```json
{
  "serverUrl": "",
  "token": "",
  "user": { "id": 0, "username": "" },
  "expiresAt": "",
  "lastSyncAt": "",
  "syncVersion": 0
}
```

`serverUrl` 为空表示同源；非空时经 `normalizeServerUrl` 校验（不允许 `//` 前缀与空白，支持 `/` 相对路径、`http(s)://`；缺少协议时沿用当前页面的 `http:` / `https:`，页面不是 HTTP(S) 时补 `http://`；仅允许 http / https 协议）。`loadCloud` 在缺 token 或 user 时清空会话相关字段。`cloudRequest` 使用 `AbortController` 设置 15 秒超时，`Authorization: Bearer <token>`；认证请求收到 401 会清除本地会话。

#### 3）`kanacho:tutor:v1`：AI 助教配置与历史

```json
{
  "settings": { "baseUrl": "", "apiKey": "", "model": "" },
  "messages": [
    {
      "role": "user|assistant",
      "content": "",
      "at": 0,
      "channel": "api|prompt|offline",
      "error": false,
      "note": ""
    }
  ],
  "voice": {
    "recogLang": "zh-CN",
    "autoSpeak": false,
    "voiceURI": "",
    "mode": false
  },
  "live": {
    "apiKey": "",
    "model": "gemini-2.5-flash-native-audio-preview-09-2025",
    "voice": "Zephyr"
  }
}
```

读取时保留最后 40 条消息，单条 `content` 截 4000 字符、`note` 截 200；`voice.recogLang` 仅 `zh-CN` / `ja-JP`，`live.voice` 仅 8 个预置音色（Zephyr、Puck、Charon、Kore、Fenrir、Aoede、Leda、Orus），非法值回到默认。模型 API Key 与 Gemini API Key 只保存在本机浏览器，不写入 `kanacho:v1`，不会随云同步上传。

### 3.4 练习模式与计分

前端 `MODES` 定义 10 种模式；排行榜 / 统计分类 `CATEGORY_ORDER` 共 13 项（`memory` 按难度拆为 `memory:4x3`、`memory:5x4`、`memory:6x4`，另有 `review` 用于错题 / SRS 复习记录），与后端 `ALLOWED_MODES` 完全一致。

| 分类 / 模式 | 交互与计分要点 |
| --- | --- |
| `kana2romaji`、`romaji2kana`、`mix` | 四选一（`buildOptions` 每题 4 个选项）；逐题 `commitAnswer` 计分，完成时 `accuracy = round(score / total * 100)`；混合挑战在允许题型间随机并保证题型多样 |
| `listening` | 听系统日语语音选假名；无语音能力降级显示罗马音；跳过不可听项并避免同音歧义 |
| `dict-kana2romaji`、`dict-romaji2kana` | 键盘输入；`normalize` 忽略大小写、全角 / 半角、空白、标点，并支持 `ROMAJI_ALIASES`（如 `shi/si`、`chi/ti`、`tsu/tu`、`fu/hu`、`ji/zi`、`wo/o`、`n/nn`、`sha/sya` 等）；假名输入自动归一化半角片假名并区分平 / 片假名提示；答错写入错题本并显示易混提示 |
| `flash` | 翻卡自评「✓ 会了 / ✗ 再练」（点击或键盘 1 / 2，空格翻牌）；`flashKnown` 写 mastery `known`、`srsRecord(true)`、`recordDailyAnswer(true)`、`known++`；`flashAgain` 写 mastery `review`、`srsRecord(false)`、`recordDailyAnswer(false)` 并把卡片放回队尾；完成后非复习模式写入 `flash` 记录（accuracy 100） |
| `memory:*` | 三种难度 4×3（6 对）/ 5×4（10 对）/ 6×4（12 对）；全部配对后 `accuracy = round(matched / moves * 100)`，写入对应 `memory:<level>` 记录 |
| `build` | 从 `BUILD_WORDS`（12 词）抽取 5 个目标词；每词拼对得分：一次拼对得 10，否则 `max(2, 10 - wrongAttempts * 4)`；答对调用 `recordDailyAnswer(true)`；完成时 `accuracy = round(score / (words * 10) * 100)`，写入 `build` 记录 |
| `lesson` | 12 节单行微课；每节抽 5 题（默认 `dict-kana2romaji`，偶数题在无同音歧义时用 `dict-romaji2kana`）；每题 `srsRecord` + `recordDailyAnswer`；完成写 `store.lessons[lessonId] = {done, score, total, at}` 与 `lesson` 记录 |
| `review` | 错题重练或 SRS 到期假名复习，复用 `kana2romaji` 四选一交互；完成记录分类为 `review`；仅到期课程词汇时进入词汇自评界面 |
| 课程小测 / 课程词汇复习 | 课程小测选项提交即判分，写入 `store.course.quiz[lessonId].answers[qid]`，调用 `recordDailyAnswer` 并累加全局 `stats.total/correct`；课程词汇「加入复习」后先显示答案再自评，`gradeVocabReview` 调用 `srsVocabRecord`、`recordDailyAnswer` 并累加全局 `stats.total/correct`；这两类都不写 `byMode`、`records` 或错题本 |

四选一流程细节：`startQuiz` 按设置（平 / 片 / 混合、清音 / 浊音·半浊音 / 拗音 / 全部）与模式约束建题池；`pickFresh` 借助 `store.recent` 避免短期重复；`commitAnswer` 更新本轮 score / streak / bestStreak / answered / mistakes，维护 `wrong`（答对移除、答错计数）、`stats.byMode`、全局 `stats`、调用 `srsRecord(question.entry.id, correct)` 与 `recordDailyAnswer(correct)`，最后持久化并播放提示音。`finishQuiz` 计算 accuracy、elapsed（至少 1ms），累加 `sessions`、更新 `bestAccuracy`，调用 `addRecord`（错题 / SRS 模式分类为 `review`）。

练习设置（`store.prefs`）：`practiceScript`（hira / kata / mixed）、`scope`（seion / dakuon / yoon / all）、`count`（10 / 20）、`memoryLevel`；启动时通过 `startQuiz` 和 `startSrsReview` 读取。错题本与闪卡复习队列在记录页 / 练习页提供集中复习入口。

### 3.5 每日目标与 SRS

**每日目标**

- 目标题数可选 `10 / 20 / 30 / 50`，默认 20；首页与学习记录页共享 `goalCardHTML()` 渲染。
- `recordDailyAnswer(correct)` 按本机自然日 `YYYY-MM-DD` 累加 `days[key].answered/correct`；达到当日 `target` 时只置一次 `stamped = true`；自动裁剪保留最近 400 天并重算 `stamps`。
- `goalStreak()` 从今天（若今天有作答）或昨天开始向前数连续有作答的自然日；今天尚未作答时仍可从昨天延续。
- 计入每日答题的操作：四选一 / 输入题、闪卡自评、假名拼合、单行微课小测、课程小测、课程词汇复习自评（以及 SRS 复习中复用的上述流程）。`stats.total` / `stats.correct` 与 `goal` 是两套独立累计，课程小测与词汇复习也累加全局统计。

**简化 SRS**

- 间隔常量 `SRS_INTERVALS = [1, 3, 7, 14]` 天，`SRS_DAY_MS = 86400000`。
- 假名：`srsRecord(id, correct)` 在答对时——首次写入 `stage = 0`、间隔 1 天；之后每次答对 `stage = min(stage + 1, 3)` 并取对应间隔；答错重置 `stage = 0`、间隔 1 天且 `lapses + 1`。`commitAnswer`（四选一 / 输入）、`submitLessonAnswer`、`flashKnown` / `flashAgain` 都会调用 `srsRecord`，因此练过的假名会进入 SRS 计划。
- 课程词汇：`addVocabToSrs(key)` 以 `stage = 0`、`due = now` 加入队列（立即可复习），键 `v:<lessonId>:<index>`（index 为该课时所有 `vocab` 块按顺序展平后的全局递增下标）；`srsVocabRecord(key, correct)` 复用同样的 1 / 3 / 7 / 14 天规则，没记住则重置为 1 天后并累计 `lapses`。
- 到期列表：`srsDueItems()`（有效假名且 `due <= now`，按 due 升序）与 `srsVocabDueItems()`（`v:` 开头且当前课程中仍存在对应词条）；`countSrsDue()` 求和用于首页 / 记录页 / 练习页横幅。
- 入口 `startSrsReview()`：有到期假名时优先 `startQuiz('kana2romaji', {srs: true})`；否则有到期词汇进入 `startVocabReview()` 自评流程（先显示答案，再选「记住了 / 没记住」）；都没有时中文 toast 提示。

### 3.6 计时与排行榜

- `startTimer(startedAt)` 用 `setInterval(..., 250)` 更新各练习屏计时标签；`stopTimer()` 在退出 / 完成时清理。完成时 `elapsed = max(1, Date.now() - startedAt)`。
- `addRecord(category, info)` 规格化 `timeMs ≥ 1`、`accuracy ∈ [0, 100]`、`detail` 截 120 字符；同 category 中若本次用时更短，则标记 `newRecord = true` 并清除该分类旧记录上的 `newRecord`；记录最多保留 300 条，写入 `kanacho:v1`。若已登录云端账号，同时调用 `submitScoreRecord(record)` 异步提交到 `/api/scores`（失败只在页面提示，不影响本地记录）。
- 个人排行榜按 `CATEGORY_ORDER` 分组展示，`sortRecords` 排序规则为 `timeMs` 升序 → `accuracy` 降序 → `date` 降序；`categoryLabel` 将 `memory:<level>` 映射为「配对翻牌 4 × 3」等，`review` 映射为「错题重练」，其余取 `MODES[category].label`。
- 全站榜前端在「个人榜 / 全站榜」间切换，按 `app.leaderboardFilter` 请求 `GET /api/leaderboard?mode=...`，展示 Top 20；后端每用户、每模式（或 `all` 跨模式）只取最好一条，按 `time_ms ASC, accuracy DESC, created_at ASC, id ASC` 排序。

### 3.7 跟读录音与参考评分

- 跟读功能需要安全上下文（`location.protocol !== 'file:' && window.isSecureContext !== false`）且浏览器提供 `getUserMedia` 与 `MediaRecorder`；不满足时显示中文降级提示。
- 启动录音后同时使用 `MediaRecorder` 收集音频 Blob（用于停止后回放自评）和浏览器 `SpeechRecognition`（`webkitSpeechRecognition`，`ja-JP`）收集多个候选 `{transcript, confidence}`；停止后 4 秒兜底结束处理。
- 评分完全在本地：`KanaScore.score(targetChar, targetRomaji, alternatives)` 对每个候选：
  - `normalize`：片假名转平假名、转小写、去空白 / 标点与括号；
  - `similarity`：完全相同为 1；存在子串关系为 `0.82 + 0.18 * minLen / maxLen`；否则 `max(0, 1 - levenshtein / maxLen)`；
  - 候选取 `max(kanaSimilarity, romajiSimilarity * 0.95)`，再按置信度（夹取 0–1，非有限值默认 0.5）计算 `round(100 * similarity * (0.7 + 0.3 * confidence))`，取最高分；无可用识别结果时仅保留录音回放供自评。
- 该评分是文本相似度启发式，不是音素级声学评测（见第 4 节）。

### 3.8 课程与课时

- 内容源：`content/course.json`（课程元信息 + `lessons` 索引）与 `content/lessons/*.json`（课时元数据 + `blocks`）。`tools/validate_content.py` 校验后，`tools/build_content.py` 将整个 bundle 写入 `js/content.js`；`app.js` 启动时读取 `COURSE = window.KANA_COURSE`，按 `order` 排序课时并汇总 `COURSE_TAGS`。
- 课时渲染：`renderCourseCatalog` / `renderCourseLesson`、`filteredCourseLessons`（按标签 + 关键词匹配标题、简介、id、标签与内容）；`courseBlockText/Examples/Vocab/Pitfalls/QuizHTML` 渲染五种 block。例句「朗读」按钮复用 `speak()`（浏览器日语语音合成，ja-JP；不可用时中文提示）。
- 学习状态：`openCourseLesson` 写 `store.course.lastLessonId`；`toggleCourseComplete` 切换 `store.course.completed[lessonId]`；`answerCourseQuiz(lessonId, qid, optionIndex)` 只接受首次作答并写入 `store.course.quiz[lessonId].answers[qid]`；`courseQuizQuestions/Summary` 计算已答、对错与是否完成；`retryCourseQuiz` 清空该课时答案；`courseContinueTarget` 决定「继续学习」目标（上次未完成课时或下一课）。
- 词汇与 SRS：`courseVocabList` 展平全部课时 vocab 块并生成 `v:<lessonId>:<index>`；`addVocabToSrs` 将词条信息快照存入 `store.srs[key]`，首页 / 记录页 / 练习页到期计数与复习自评均可用。
- 云同步：`course` 字段本来就在 `kanacho:v1` 快照中，整份上传 / 恢复即自动携带；恢复时 `applyRestoredStore` 重置运行态界面并重新渲染课程。

### 3.9 AI 助教与 Gemini Live 链路

#### 通道选择与请求

`js/tutor.js`（`STORAGE_KEY = 'kanacho:tutor:v1'`）按以下优先级选通道：

1. **模型接口（`api`）**：配置了 `settings.baseUrl` 且 `settings.model` 非空。`endpointFor` 将相对 `/` 路径原样使用（如 `/api/chat`）；其他地址若未以 `/chat/completions` 结尾则补齐，localhost / 127.0.0.1 / 0.0.0.0 / `[::1]` 无协议时补 `http://`，其余补 `https://`。`requestChat` 以 `AbortController` 控制超时（默认 25000ms，可通过 `KanaTutor.setTimeoutMs` 调至 20–120000ms），POST `{model, messages, temperature: 0.5, max_tokens: 700}`，可带 `Authorization: Bearer <apiKey>`；兼容 `choices[0].message.content` 字符串或 parts 数组，并针对 401/403/404/429/400/502/504/5xx/CORS 给出中文错误提示。
2. **浏览器内置 Prompt API（`prompt`）**：检测 `LanguageModel`（新版）或 `window.ai.languageModel`（旧版），`availability()` 为 `available` / `checking` / `downloadable` 时可用；`LanguageModel.create({initialPrompts:[{role:'system', content}]})`（旧版用 `systemPrompt`），`session.prompt(augmentUserText(...))`；失败时降级到离线答疑并在回复前注明。
3. **内置离线答疑（`offline`）**：不发起网络请求。`offlineAnswer(question, context)` 先检查显式引用并尝试 `answerReferences` 直答；再按 `FAQ_RULES` 评分（阈值 ≥ 8，含当前课程 `course-current`、当前题目、错题、进度、易混假名等规则）命中回答并补充引用提示；再查 `lookupKana`；有引用时按引用兜底；仍无匹配返回 null 由调用方处理。

模型请求消息由 `buildApiMessages(context)` 构造：`system` 消息为 `buildSystemPrompt(context)`，历史最多保留最近 `MAX_HISTORY = 8` 条非错误 user/assistant 消息（每条截 2000 字符），最后一条用户消息若有引用会通过 `augmentUserText` 注入引用块。请求体大小限制在服务端为 1 MB / 最多 40 条 / 单条 8000 字符。

#### 系统提示与上下文

- `buildSystemPrompt(context)` 设定角色「かな助教」，要求简体中文、围绕五十音与入门课程（讲解 / 例句 / 词汇 / 易错点 / 小测解析）、回答简短（一般 ≤ 200 字）、假名附罗马音、结合当前状态与引用并明确回应引用、不编造、不提系统提示或具体模型。
- `getTutorContext()`（来自 `app.js`）提供：`view`、`practiceScreen`、当前 `quiz`（题目 / 选项 / 正确答案 / 是否已答）、`flash`、`memory`、`build`、`lesson`、课程 `course`（`getCourseTutorContext`：课程目录、当前课时全部 blocks、quiz 题目 / 答案 / 解析 / chosen / correct / activeQuestion）、`modalEntry`、`wrongItems`（前 5）、`wrongCount`、`stats`、`knownCount`、`totalKana`、`prefs`。`formatContext(context)` 将其格式化为中文文本附在系统提示末尾；`formatCourseContext` 单独格式化课程与当前课时。
- **框选引用**：`DRAG_SELECTOR` 覆盖 `[data-tutor-ref]`、题目卡、假名格、选项、模式卡、微课卡、配对卡、拼合块、段落、标题、表格、表单控件等。`enterPickMode` 进入框选，`onPickPointerDown/Move/Up` 处理悬停 / 点击多选 / 拖拽框选，`Esc` 取消；`createPageReference` 收集标签、文本（`REF_TEXT_LIMIT = 1500`）与关联假名 / 题目数据；最多同时 8 条引用（`MAX_REFS`）；引用 chip 可增删，退出框选后保留高亮框。`snapshotReferences` 与 `attachReferences` 把引用注入系统上下文和最后一条用户消息；自动高亮通过 `computeAutoAnchors` / `positionAutoBoxes` / `refreshAutoBoxes` 及 1 秒轮询更新，全部基于 DOM `getBoundingClientRect` 与 `fixed` overlay，不截屏。
- **离线引用答疑**：有引用时 `answerReferences` 可针对「这句什么意思 / 怎么读 / 这题怎么选」等直接回答，`answerCourseCurrent` 回答当前课程 / 当前小测题。

#### 语音输入与连续对话

- 使用 Web Speech API：`SpeechRecognition || webkitSpeechRecognition` 做语音识别，`speechSynthesis` 做回复朗读；需要安全上下文与麦克风权限。`voice` 设置含识别语言（`zh-CN` / `ja-JP`）、`autoSpeak`、`voiceURI`（仅筛选 zh / ja 语音并按 zh-CN > zh > ja-JP > ja > 本地 > 名称排序）、连续对话模式 `mode`。
- 识别启动有 5 秒超时，interim 结果实时写入输入框，错误映射中文提示与重试；朗读使用 token 防竞态，连续对话时在语音结束 260ms 后自动继续监听；不支持时给出降级提示。

#### Gemini Live 实时语音（`js/live.js`）

- 连接：浏览器直连 `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=<encodeURIComponent(apiKey)>`；`DEFAULT_MODEL = 'gemini-2.5-flash-native-audio-preview-09-2025'`，`VOICES` 8 个预置音色；`checkSupport(apiKey)` 检查 Key、安全上下文、WebSocket、AudioContext、`getUserMedia`，连接超时 15 秒。
- 握手 `setup`：`model: 'models/' + normalizeModelName(model)`、`generationConfig.responseModalities: ['AUDIO']`、`speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName`、`systemInstruction.parts[0].text`（由 `systemPromptForLive()` 在普通系统提示后追加实时口语要求：1–3 句、少用长列表 / Markdown）、输入 / 输出转写 `inputAudioTranscription: {}` 与 `outputAudioTranscription: {}`。收到 `setupComplete` 后才置 `listening` 并允许发送音频。
- 采集链路：`getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}, video:false})` → AudioContext（suspended 时 `resume()`）→ 优先 AudioWorklet（Blob 模块 `kana-capture`，`postMessage(input.slice())`，经 zero gain 接到 destination），不支持时回退 `ScriptProcessorNode(4096, 1, 1)`。
- 发送编码：`handleCapturedSamples` 将 PCM Float32 线性重采样到 16 kHz（`INPUT_RATE = 16000`）→ 每 `CAPTURE_CHUNK_FRAMES = 1600` 帧（约 100ms）转 PCM16 小端 → base64 → `{"realtimeInput":{"audio":{"data":"...","mimeType":"audio/pcm;rate=16000"}}}`；缓冲超过 4 倍分块仅保留最新一帧。
- 接收与播放：消息支持字符串 / Blob(`text()`) / ArrayBuffer(`TextDecoder`)；`serverContent.interrupted` 立即清空播放队列、停止当前 source 并回到 `listening`；`modelTurn.parts[].inlineData.data` 为音频（mime `audio/pcm` 或 `rate=24000`）时 base64 解码为 PCM16 → Float32，按 `OUTPUT_RATE = 24000` 创建单声道 `AudioBuffer`，用 `nextPlayTime` 无缝排队播放并置 `speaking`；`inputTranscription` / `interimInputTranscription` / `outputTranscription` 更新字幕；`turnComplete` 触发回调并在播放队列排空后回到 `listening`；`goAway` 通知面板。
- 清理：`stop()` 标记用户主动停止、递增 generation 防止竞态、清定时器与播放队列、断开 worklet / processor / source / gain、停止麦克风音轨、关闭 AudioContext、清空采集缓冲并以 code 1000 关闭 WebSocket；`closeMessage` 将 1000/1006/1007/1008/1011 映射为中文提示。`KanaLive` 还导出纯函数与调试接口（`buildUrl`、`buildSetupMessage`、`floatToPcm16Base64`、`pcm16Base64ToFloat32`、`resampleLinear`、`createController` 等）供测试使用。

### 3.10 后端架构、路由与数据表

#### 应用与配置

- `backend/app.py` 定义 `APP_VERSION = "1.4.0"`、`create_app(settings?)` 与模块级 `app = create_app()`；`backend/config.py` 在导入时 `load_dotenv(ROOT_DIR / ".env")`，`Settings.from_env()` 读取全部配置，未写死任何凭据。
- 环境变量与默认值：`DB_HOST=127.0.0.1`、`DB_PORT=3306`、`DB_USER=kanacho`、`DB_PASSWORD` 空、`DB_NAME=kanacho`、`DB_CONNECT_TIMEOUT=10`；`APP_HOST=127.0.0.1`、`APP_PORT=8000`、`STATIC_DIR` 空（项目根目录）；`CORS_ORIGINS=*`；`SESSION_TTL_DAYS=30`；`SYNC_MAX_BYTES=524288`；`SCORE_RATE_LIMIT=20`、`SCORE_RATE_WINDOW=60`；`AI_BASE_URL=https://api.openai.com/v1`、`AI_API_KEY` 空、`AI_TIMEOUT=45`。数值类环境变量解析失败或小于下限时回退默认值。
- 中间件：所有响应补 `X-Content-Type-Options: nosniff`；`/api/` 响应补 `Cache-Control: no-store`；若配置了 CORS 来源则启用 `CORSMiddleware`（方法 `GET/POST/PUT/DELETE/OPTIONS`，请求头 `Authorization/Content-Type`，`allow_credentials=False`，`max_age=600`）。
- 错误处理：自定义 `ApiError`、Pydantic 校验错误（422 `validation_error`）、Starlette 404/405（`http_error`，中文提示）、PyMySQL 异常（503 `database_unavailable`）、未捕获异常（500 `internal_error`），统一格式 `{"error":{"message":"中文提示","code":"..."}}`。
- 静态托管：仅 `GET /` 与 `/index.html`（`Cache-Control: no-cache`）、`/favicon.svg`、挂载 `/css` 与 `/js`（若目录存在）；`/api/docs` 与 `/api/openapi.json` 提供 OpenAPI，`redoc_url=None`。`.env`、`backend/`、`tests/`、`content/`、`tools/` 等不会被静态暴露。

#### 路由一览

| 方法与路径 | 鉴权 | 行为摘要 |
| --- | --- | --- |
| `GET /api/health` | 否 | 执行 `SELECT 1`，返回 `{"ok":true,"version":"1.4.0","database":"ok"}`；数据库异常走 503 |
| `POST /api/auth/register` | 否 | 校验用户名（2–20 位中文 / 字母 / 数字 / `_` / `-`）与密码（6–128 位）；重名 409 `username_taken`；创建用户并登录，201 返回 `token`、`user`、`expiresAt` |
| `POST /api/auth/login` | 否 | 校验用户名与密码，删除该用户过期会话后创建新会话；失败 401 `invalid_credentials` |
| `POST /api/auth/logout` | 是 | 删除当前会话，返回 `{"ok":true}` |
| `GET /api/auth/me` | 是 | 返回 `{"user": {id, username, createdAt}}` |
| `POST /api/auth/change-password` | 是 | 请求体 `{"oldPassword","newPassword"}`；旧密码错 400 `invalid_old_password`；新旧相同 400 `password_unchanged`；新密码规则同注册；成功后删除同用户其他会话（保留当前） |
| `DELETE /api/account` | 是 | 依次删除该用户的 `practice_records`、`sync_data`、`sessions`、`users` 记录，事务提交 |
| `GET /api/sync` | 是 | 无数据返回 `{data:null, updatedAt:null, bytes:0, version:0, maxBytes}`；有数据解析 JSON 返回；损坏 500 `sync_corrupted` |
| `PUT /api/sync` | 是 | 保存整份快照；支持包装体 `{data, baseVersion?, baseUpdatedAt?}` 或兼容旧版直接提交快照对象；返回 `{ok, updatedAt, bytes, version, maxBytes}` |
| `POST /api/scores` | 是 | 校验模式 / 正确率 / 用时并限频，写入 `practice_records`，201 返回记录（含 id、mode、timeMs、accuracy、detail、date、username） |
| `GET /api/leaderboard?mode=...` | 否 | 公开 Top 20；`mode` 省略或 `all` 为跨模式每用户最佳，其他值必须在白名单；返回 `{mode, limit, count, items:[{rank, username, mode, timeMs, accuracy, detail, date}]}` |
| `POST /api/chat` | 否 | OpenAI 兼容代理，可选 `?base=` 覆盖上游；校验后转发；其他方法返回 405 `method_not_allowed`（`Allow: POST`） |
| `GET /api/docs`、`/api/openapi.json` | 否 | FastAPI 自动生成的接口文档与 schema |

#### 数据库表结构

`backend/schema.sql` 共 4 张 InnoDB / `utf8mb4_unicode_ci` 表；`backend/db.py` 连接参数为 `charset=utf8mb4`、`connect_timeout=DB_CONNECT_TIMEOUT`、读写超时 20 秒、`autocommit=False`、`DictCursor`、`init_command="SET time_zone = '+00:00'"`。

| 表 | 字段与约束 |
| --- | --- |
| `users` | `id BIGINT UNSIGNED AUTO_INCREMENT PK`；`username VARCHAR(32) UNIQUE`；`password_hash VARCHAR(255)`；`created_at`、`updated_at DATETIME`（默认当前时间，`updated_at` 自动更新） |
| `sessions` | `id BIGINT UNSIGNED AUTO_INCREMENT PK`；`user_id` 外键 → `users.id` `ON DELETE CASCADE`；`token_hash CHAR(64) ascii_bin UNIQUE`；`created_at`；`expires_at`；索引 `idx_sessions_user(user_id)`、`idx_sessions_expires(expires_at)` |
| `sync_data` | `user_id BIGINT UNSIGNED PK` 外键 → `users.id` `ON DELETE CASCADE`；`payload LONGTEXT`；`payload_bytes INT UNSIGNED DEFAULT 0`；`version INT UNSIGNED DEFAULT 1`；`updated_at DATETIME`（`ON UPDATE CURRENT_TIMESTAMP`） |
| `practice_records` | `id BIGINT UNSIGNED AUTO_INCREMENT PK`；`user_id` 外键 → `users.id` `ON DELETE CASCADE`；`mode VARCHAR(32) ascii_bin`；`time_ms INT UNSIGNED`；`accuracy TINYINT UNSIGNED`；`detail VARCHAR(255) DEFAULT ''`；`created_at`；索引 `(user_id,mode,time_ms,accuracy)`、`(mode,time_ms,accuracy)`、`(created_at)` |

`backend/db.py:init_database(settings)` 先建库 `CREATE DATABASE IF NOT EXISTS ... CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci`，再按 `schema_statements()` 拆分执行 `schema.sql`（去掉以 `--` 开头的注释行后按 `;` 拆分），随后查询 `information_schema.COLUMNS` 判断 `sync_data.version` 是否存在，缺失时执行 `ALTER TABLE sync_data ADD COLUMN version INT UNSIGNED NOT NULL DEFAULT 1 AFTER payload_bytes`；`backend/init_db.py` 是命令行入口。

### 3.11 鉴权机制

- 密码：`backend/security.py` 使用 PBKDF2-HMAC-SHA256、`PBKDF2_ITERATIONS = 260_000`、16 字节 `secrets.token_bytes` 随机盐，存储格式 `pbkdf2_sha256$260000$<salt_hex>$<digest_hex>`；校验时解析迭代次数与盐（限制迭代次数 ≤ 2,000,000、盐 ≥ 8 字节）并用 `hmac.compare_digest` 比较。用户名正则 `^[A-Za-z0-9_\-\u4e00-\u9fff]{2,20}$`；密码长度 6–128。
- 会话：登录 / 注册调用 `_create_session` 生成 `secrets.token_urlsafe(32)` 令牌，TTL 为 `SESSION_TTL_DAYS` 天（固定过期，不滑动续期）；数据库 `sessions.token_hash` 只保存令牌的 SHA-256 hex。`require_user(request)` 从 `Authorization: Bearer <token>` 读取（缺失或 token > 256 返回 401），按摘要 join `sessions/users` 且要求 `expires_at > UTC_TIMESTAMP()`，返回 `sessionId`、用户信息与 `tokenDigest`。
- 登出删除当前会话；修改密码保留当前会话、删除该用户其他会话；注销账号手工级联清理 4 张表。登录成功会清理该用户的过期会话。数据库时间统一按 UTC（连接会话时区 `+00:00`，`utcnow()` 生成、`iso_utc()` 序列化）。

### 3.12 云同步与版本冲突

**服务端 `PUT /api/sync` 校验流程**

1. 先检查 `Content-Length` 与实读请求体是否超过 `maxBytes + 8192`（超限 413 `sync_too_large`）；空体 400 `empty_body`；非法 JSON 400 `invalid_json`；顶层不是对象 400 `invalid_sync`。
2. 若顶层包含 `"data"` 键，按包装体解析：`data` 必须是 JSON 对象；`baseVersion` 若提供必须是非负整数（拒绝 bool）；`baseUpdatedAt` 若提供必须是长度 ≤ 64 的字符串。否则整个请求体作为旧版直接快照对象处理。
3. 以 `json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)` 计算紧凑 UTF-8 字节数，超过 `maxBytes` 返回 413；包含 NaN / Infinity 等无法保存内容返回 400 `invalid_sync`。
4. `_save_sync` 在事务中 `SELECT version, updated_at FROM sync_data WHERE user_id = %s FOR UPDATE`：
   - 已有记录时，若 `baseVersion` 非空且不等于当前 version，或 `baseUpdatedAt` 非空且不等于当前 `updated_at`（ISO UTC 字符串），回滚并返回 409 `sync_conflict`，消息「云端进度已在其他设备更新，请先恢复云端进度，或确认覆盖后再上传。」；
   - 无记录但 `baseVersion` 非空且不为 0，返回 409 `sync_conflict`；
   - 新版本号 `current_version + 1`，用 `INSERT ... ON DUPLICATE KEY UPDATE payload, payload_bytes, version, updated_at` 保存。
5. 返回新 `updatedAt`、`bytes`、`version`、`maxBytes`。

**前端行为**

- `cloudUpload(force)` 构造 `{data: store, clientUpdatedAt: now}`；非强制上传附带 `baseVersion = cloud.syncVersion || 0`，若存在 `lastSyncAt` 再附带 `baseUpdatedAt`。成功后更新本地 `cloud.lastSyncAt` 与 `syncVersion`。
- 收到 409 `sync_conflict` 且非强制时 `window.confirm` 显示服务端中文消息，确认后调用 `cloudUpload(true)` 强制覆盖（不携带基准版本），取消则保留本地状态并提示可「从云端恢复」。
- `cloudRestore()` GET `/api/sync`，无数据提示；有数据时二次确认覆盖当前浏览器进度，然后 `applyRestoredStore(data, updatedAt, version)`：停止计时器、`loadStore(JSON.stringify(data))` 重新校验恢复、写回 `localStorage`、重置运行态与界面、应用主题、重新渲染图表 / 课程 / 目标 / 记录、更新 `syncVersion` 与 `lastSyncAt`；若当前在全站榜视图会重新拉取。
- 同步策略为**整份快照覆盖**，不做自动字段合并；`baseUpdatedAt` 与 `baseVersion` 任一不匹配即视为冲突。限制与后续合并思路见第 4 节。

### 3.13 成绩校验与限频

- 请求体 `ScoreBody {mode, timeMs, accuracy, detail}`；`POST /api/scores` 需登录：
  - `mode` 去空白后必须在 `ALLOWED_MODES` 13 项内，否则 400 `invalid_mode`；
  - `accuracy` 不能是 bool，必须在 0–100，否则 400 `invalid_accuracy`；
  - `timeMs` 不能是 bool，先要求 1–86,400,000 毫秒（24 小时），再要求 ≥ 500 毫秒，否则 400 `invalid_time`（过短消息提示完整完成一轮）；
  - `detail` 去首尾空白后截 160 字符并移除 NUL 字符。
- 限频 `_check_score_rate_limit`：在单个后端进程内存中维护 `app.state.score_rate_events[user_id]`（`threading.Lock` 保护），基于 `time.monotonic()` 的滑动窗口；默认 `SCORE_RATE_WINDOW=60` 秒内最多 `SCORE_RATE_LIMIT=20` 条，超限返回 429 `rate_limited`、`Retry-After: <秒>` 与中文提示。事件只在请求通过校验后记录；服务重启清零，多进程部署各自计数（已知限制）。
- 写入 `practice_records` 使用参数化 SQL 与事务提交，返回 201 及记录 JSON。
- 排行榜查询为公开接口：模式参数校验后，以子查询为每个用户选最佳记录（同用户排序 `time_ms ASC, accuracy DESC, created_at ASC, id ASC`），再按同样顺序全局排序并 `LIMIT 20`；`all` 不限制 `s.mode`，指定模式则同时限制用户最佳记录与结果记录均为该模式。用户名从 `users` join 得到。

### 3.14 `/api/chat` 代理与旧版 `server.py`

**FastAPI `POST /api/chat`**

- 请求体上限 `MAX_CHAT_BODY = 1_000_000` 字节（先看 `Content-Length` 再实读，超限 413 `body_too_large`）；空体 400；非法 JSON 400；顶层必须为对象；`model` 必须为非空字符串；`messages` 必须为非空数组。
- 消息清洗：最多取前 `MAX_CHAT_MESSAGES = 40` 条，仅保留 `role ∈ system/user/assistant` 且 `content` 为字符串的项，每条截 `MAX_CHAT_MESSAGE_CHARS = 8_000`；清洗后为空返回 400 `invalid_request`。
- 上游地址：优先 query 参数 `base`，否则 `settings.ai_base_url`；必须以 `http://` 或 `https://` 开头，去尾斜杠后若未以 `/chat/completions` 结尾则补上。
- 转发体：`{model, messages}`，可选 `temperature`（数值且非 bool，夹取 0–2）与 `max_tokens`（正整数且非 bool，最大 4096）。
- API Key：优先请求头 `Authorization: Bearer ...`，否则使用服务端 `settings.ai_api_key`（来自 `.env` 的 `AI_API_KEY`）；使用 `urllib.request` POST，超时 `AI_TIMEOUT`，读取上游响应最多 `MAX_UPSTREAM_RESPONSE = 2_000_000` 字节；响应 Content-Type 不含 `json` 时改为 `application/json`。
- 错误：上游 `HTTPError` 若错误体是 JSON 对象则按原状态码与 JSON 原样透传；其他上游错误由 `_ChatProxyError` 映射 502（连接失败）/ 504（超时）等 `proxy_error`；上游错误体最多读取 `MAX_UPSTREAM_ERROR_BODY = 65_536` 字节。
- 该代理无需登录（与旧 `server.py` 协议兼容），生产环境应配合反向代理限流与访问控制；除 `POST` 外的方法统一返回 405 与 `Allow: POST`。

**旧版 `server.py`**

- 仅使用 Python 标准库 `http.server.ThreadingHTTPServer` 与 `SimpleHTTPRequestHandler`，静态托管当前目录并处理 `/api/chat`。
- 命令行参数：`--host`（默认 127.0.0.1）、`--port`（默认 8765）、`--base-url`（默认环境 `AI_BASE_URL` / `OPENAI_BASE_URL` / `https://api.openai.com/v1`）、`--api-key`（默认环境 `AI_API_KEY`）、`--timeout`；`/api/chat?base=...` 可覆盖上游，同样支持 Bearer 请求头优先取 Key。
- GET `/api/chat` 返回 405（提示使用 POST），未知 `/api/*` 路径 POST 返回 404；不提供账号、同步与排行榜接口。

### 3.15 测试体系与运行方法

#### 前端回归：`tests/smoke.py`

- 使用 Python Playwright 驱动 `/usr/bin/chromium` headless（`--no-sandbox --disable-dev-shm-usage`），默认访问 `http://127.0.0.1:8765/index.html`；共 46 个测试段，覆盖：
  - 数据模型、五十音图、假名弹窗、打码自测、跟读评分纯函数、跟读录音与降级；
  - 练习设置、全部练习模式、输入默写（异体 / 归一化 / 错题本 / 排行榜）、闪卡与复习队列、假名拼合、单行微课、提示音、学习记录与重置、本地排行榜；
  - AI 助教离线答疑 / 上下文 / 页面框选与高亮 / 模拟模型接口 / Prompt API / 引用注入 / 本地代理 `server.py` / 语音输入朗读与连续对话 / 降级 / Gemini Live 模块与面板 / 移动端框选；
  - 云端账号与全站榜（模拟 API：注册登录、上传恢复、自动提交成绩、401 清会话、XSS 转义）、云端账号管理（改密校验、版本递增、409 冲突取消 / 确认覆盖、二次确认注销）、每日目标与 SRS、描红、主题与暗色模式、移动端 390px / 360px 与云端移动端；
  - 课程与课时（目录 / 筛选 / 搜索 / 全部块渲染 / 例句朗读 / 框选引用 / 词汇加入 SRS 与自评 / 小测解析结果 / 学完与上一课下一课 / 持久化）、课程移动端、`file://` 打开、零外部依赖扫描。
- v1.4.0 运行结果：46 个测试段，3,260 条断言，0 失败。

```bash
# 终端 1：在仓库根目录启动静态服务器
python3 -m http.server 8765

# 终端 2：运行完整回归
python3 tests/smoke.py
```

运行环境需预先安装 Python Playwright 包与系统 Chromium（脚本中路径为 `/usr/bin/chromium`）；`tests/artifacts/` 等测试输出已被 `.gitignore` 忽略。

#### 后端测试：`tests/test_backend.py`

- 脚本启动时设置 `os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME") or "kanacho_test"`，使用 FastAPI `TestClient` + 真实 MariaDB / MySQL；测试组包括：
  - 安全工具纯函数（用户名 / 密码 / 哈希 / token）、表结构与静态托管白名单、旧库 `version` 列迁移；
  - 注册 / 登录 / 登出 / 鉴权、修改密码（旧密码校验、规则、其他会话失效）与注销账号（级联清理）；
  - 参数校验与中文错误、云同步往返 / 用户隔离 / 大小上限 / `version` 递增 / `baseVersion` 与 `baseUpdatedAt` 冲突；
  - 成绩提交校验（模式 / 正确率 / 最短用时）与 429 限频 `Retry-After`、排行榜每用户最佳 / 并列 / 模式过滤 / Top 20；
  - `/api/chat` 模拟上游（`MockAIHandler`）成功、错误透传、超时 / 连接失败分支，以及数据库不可用 503。
- 连不上数据库时默认打印 `SKIP` 并只跑安全纯函数后以 0 退出；设置 `KANACHO_REQUIRE_DB=1` 后连库失败会失败退出。测试数据库账号需具备测试库建库 / 建表权限。

```bash
DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=kanacho DB_PASSWORD='你的测试库密码' \
  TEST_DB_NAME=kanacho_test KANACHO_REQUIRE_DB=1 python3 tests/test_backend.py
```

v1.4.0 运行结果：587 条断言，0 失败（真实 MariaDB）。v1.4.0 发布时另完成真实 FastAPI + MariaDB + Uvicorn + Mock AI 端到端联调 85 条断言（含健康检查 1.4.0、静态 `/js/content.js`、注册登录、含课程进度快照同步与版本冲突、成绩与排行榜、AI 代理课程上下文、用户隔离与注销），0 失败；该联调为发布验证记录，不在仓库测试脚本内。

#### 内容与静态检查

```bash
python3 tools/validate_content.py
python3 tools/build_content.py --check
```

v1.4.0 当前输出：`1 门课程，1 节课时，6 个内容块，5 道小测题`，内容块类型 `text / examples / vocab / pitfalls / quiz`，`js/content.js` 已同步。

## 4. 后续未开发功能点

以下按建议优先级排列；每项列出当前实现现状、可落地思路与大致改动位置、主要注意事项。优先级为建议值，实际排期需结合部署与用户需求调整。

### P0：部署上线与生产化

- **现状**：项目定位为本地静态站 + 可选后端，README 提供建库、`.env`、初始化、启动与 systemd 示例，但无在线托管站点、无自动化部署 / CI 配置、无监控告警与备份脚本；成绩限频在单进程内存中，重启清零，多进程各自计数；静态站与 API 默认由同一 Uvicorn 进程提供。
- **思路 / 大致改哪里**：
  - 部署层：Nginx / Caddy 反向代理 + HTTPS 证书；systemd 托管 `python3 backend/app.py`（或 Uvicorn 单 worker / 适当 worker 数）；静态资源可由反向代理直接托管或继续由 FastAPI 托管；MySQL 只监听本机 / 内网；`.env` 权限 600 并排除在版本控制外；补充部署脚本 / Dockerfile / 文档与 CI 流水线。
  - 生产加固：收紧 `CORS_ORIGINS` 为实际站点来源，`SESSION_TTL_DAYS` 按需调整；为 `/api/chat` 与 `/api/scores` 增加反向代理层限流；配置日志轮转、`/api/health` 探活、数据库定时备份与恢复演练。
  - 多实例扩展前，将 `backend/app.py` 中 `app.state.score_rate_events` 的进程内限频替换为 Redis / 数据库共享计数，否则多 worker 下限制不准确。
- **注意事项**：不要把 `.env`、数据库 3306 暴露到公网；HTTPS 也是语音 / 录音 / Live 所需安全上下文的前提；部署变更涉及真实凭据与共享基础设施，应单独授权并做好回滚；当前没有独立迁移框架，升级时仍需执行 `python3 backend/init_db.py` 触发内置的幂等补列迁移。

### P1：找回密码

- **现状**：`users` 表只有 `username` 与密码哈希，没有邮箱 / 手机等联系方式；`POST /api/auth/change-password` 需要已登录且知道旧密码；前端「云端账号」仅支持改密与注销，README 明确说明暂不提供找回密码。
- **思路 / 大致改哪里**：
  - 数据库：在 `users` 增加邮箱字段（或独立 `user_emails` 表）与验证状态；新增 `password_resets` 表保存哈希后的一次性重置 token、`user_id`、`expires_at`、`used_at`。
  - 后端：在 `backend/app.py` 增加 `POST /api/auth/forgot-password`（发送邮件 / 验证码）与 `POST /api/auth/reset-password`（校验 token 后更新密码哈希并删除该用户所有会话），在 `backend/security.py` 复用 token 生成与哈希；发送邮件配置走 `.env`。
  - 前端：登录表单旁增加「忘记密码」流程与状态提示，复用 `cloudRequest` 与统一错误提示。
- **注意事项**：防止账号枚举——无论账号是否存在都返回一致的提示并控制发送频率；token 只存摘要、短有效期、一次性使用；重置密码后使既有会话失效；邮件服务凭据只放服务端环境变量；如果当前用户名体系不要求邮箱，建议允许绑定 / 验证邮箱后再启用找回。

### P1：好友榜 / 班级榜

- **现状**：排行榜只有公开全站榜（`GET /api/leaderboard?mode=`，每用户取最好成绩 Top 20）与本地个人榜；`practice_records` 已含 `user_id/mode/time_ms/accuracy` 与索引，但没有好友关系、班级 / 群组或邀请机制。
- **思路 / 大致改哪里**：
  - 数据库：新增 `groups`（班级 / 小组）、`group_members`、`friendships`（或 `follows`）与邀请码表；为 `group_members(user_id, group_id)` 建索引。
  - 后端：增加创建 / 加入 / 退出群组、邀请码、好友申请与同意 / 删除等接口；新增按范围过滤的排行榜查询（复用每用户最佳成绩子查询，额外 join 成员关系表），可扩展 `GET /api/leaderboard?mode=...&scope=group&groupId=...` 或独立 `/api/groups/{id}/leaderboard`。
  - 前端：在记录页排行榜切换「个人 / 全站 / 好友 / 班级」，增加群组管理入口与邀请码展示。
- **注意事项**：所有群组 / 好友查询都必须校验当前用户成员身份，防止越权查看（IDOR）；用户名在榜内公开的隐私边界要明示；群组规模增长时排行榜查询需依赖索引并考虑分页；邀请码应可撤销、限次并使用随机值；注意退出 / 解散 / 转让群主与删除成员后的历史成绩归属。

### P1：内容管理后台

- **现状**：课程内容以 `content/course.json` 与 `content/lessons/*.json` 存放于仓库，必须通过 `tools/validate_content.py` 校验并运行 `tools/build_content.py` 生成 `js/content.js` 后再提交发版；没有在线编辑、预览、审核或发布接口，前端 `file://` 也只能读取打包好的 `window.KANA_COURSE`。
- **思路 / 大致改哪里**：
  - 保留「JSON 源文件 + 校验 + 生成静态 bundle」作为离线与发布基线，先补充一套以 Git 分支 / PR 为基础的内容工作流；如果要在线运营，可在后端增加 `courses` / `lessons` / `content_versions` 表与 `/api/admin/content/*` 管理接口，把内容存为结构化 JSON（仍遵循 `content/README.md` 的 block 格式）。
  - 抽取 `tools/validate_content.py` 的校验规则，供前端编辑器与后端发布前共同复用（Python 校验可作为发布步骤，或在 JS 中实现等价规则）；发布时生成版本化 bundle 供静态站点更新与离线包导出。
  - 前端增加管理员登录后的内容列表、预览与发布 / 回滚视图。
- **注意事项**：内容必须继续兼容 `file://` 离线模式，在线内容不可用时应能回退到随站点打包的内容；严格校验文件路径与字段，禁止引入任意脚本 / HTML；前端渲染时继续使用 `esc` / `escAttr` 防 XSS；发布 / 回滚需保留历史版本与缓存更新策略；管理员权限与审计另见下方条目。

### P2：发音音素级评测

- **现状**：跟读功能通过 `MediaRecorder` 录音回放 + 浏览器 `SpeechRecognition` 的文本候选与 `KanaScore` 文本相似度启发式打分；音频 Blob 只生成本地对象 URL 回放，不上传；没有音素 / 浊音 / 促音 / 长短音或声调级反馈。
- **思路 / 大致改哪里**：
  - 采集侧已有 Web Audio / MediaRecorder，可在用户明确同意后把一段短音频（限制时长与大小）上传到新后端接口；后端调用具备发音评测能力的云服务或自建声学模型，返回假名 / 音素级得分、漏读 / 多读与置信度；`.env` 保存第三方 Key，服务端代理请求。
  - 前端在 `js/app.js` 跟读模块展示音素 / 假名柱状评分与改进建议，保留本地降级评分与回放。
- **注意事项**：音频属于敏感数据，需明确授权、尽量不落盘或短时清理、传输必须 HTTPS，并说明第三方处理方；控制时长、大小、请求频率与费用；不同浏览器录音格式不一致需转码或统一采集 PCM；保持离线 / 不支持麦克风环境下的降级体验；不要把第三方 API Key 下发到浏览器。

### P2：云同步合并

- **现状**：`PUT /api/sync` 保存整份 `kanacho:v1` 快照，冲突检测基于 `baseVersion` / `baseUpdatedAt`；冲突时前端只提供「确认强制覆盖」或「取消后从云端恢复」，不做字段级自动合并；最后一次上传覆盖全部旧数据。
- **思路 / 大致改哪里**：
  - 明确定义各字段合并语义：集合类（`known`、`mastery`、`wrong`、`course.completed`、`lessons`）按规则取并集或取较新；`stats` / `goal.days` 不能简单相加，需要按会话 / 日期增量或去重后重算；`records` 与 `course.quiz.answers` 按 id / 题目去重合并；`srs` 取更晚复习时间或更高 stage 并保留更大 lapses；`recent` 与 `prefs` 可按时间戳取最新。
  - 可保存上次同步基线（或客户端变更日志 / 每字段 `updatedAt`），在冲突时由前端或后端计算三方合并结果；`_save_sync` 继续用 `SELECT ... FOR UPDATE` 与 `version` 做乐观锁，返回冲突时附带云端版本与合并所需信息（或新增合并接口）。
- **注意事项**：避免重复累计 `stats.total`、每日目标答题数与印章；注意 `goal.days` 使用本机自然日 `YYYY-MM-DD`，跨时区设备可能产生日期差异；`course` / 课程词汇 SRS 与内容版本相关；合并逻辑需大量覆盖多设备并发、离线修改、旧快照兼容与大小上限（默认 512 KiB）的测试；永不在用户未确认时静默丢弃数据。

### P2：管理员与内容审核

- **现状**：`users` 表无 `role` / `status` / 封禁字段，所有登录用户权限相同；没有管理后台与审计日志；全站榜公开显示用户名与用户填写的 `detail`（≤160 字符）；`/api/scores` 有基础校验与进程内限频，`/api/chat` 无需登录也没有服务端限频。
- **思路 / 大致改哪里**：
  - 数据库迁移：为 `users` 增加 `role`（如 user / admin）与 `status`（active / banned），新增 `audit_logs`（管理员操作、时间、目标对象）与可选举报 / 审核记录表；`require_user` 增加封禁状态检查。
  - 后端：增加管理员鉴权依赖（校验 role），提供用户查询 / 封禁 / 解封 / 删除会话、成绩或内容下架 / 举报处理等接口；对 `/api/chat` 增加登录或服务端限流 / 配额；评分 `detail` 做敏感词 / 长度与展示转义。
  - 前端：单独的管理入口与只读 / 操作审计视图。
- **注意事项**：最小权限与防提权（普通接口不能接受 `role` 字段修改）；管理员初始化不要硬编码默认密码，可用受控命令行或环境变量一次性初始化；审计日志不记录密码、token、API Key 等敏感数据；封禁用户后让其会话立即失效；管理操作需二次确认并保留可追溯记录；若公开榜涉及个人信息，应提供隐藏 / 改名校验。

### P2 / P3：在线课时编辑

- **现状**：课时由仓库内 JSON 文件定义，修改后必须本地运行 `tools/build_content.py` 生成 `js/content.js` 并重新发版；没有浏览器端表单编辑、实时预览、草稿或协同编辑。
- **思路 / 大致改哪里**：
  - 与「内容管理后台」共享后端存储与权限；在其上增加结构化编辑器（按 `text / examples / vocab / pitfalls / quiz` 分块表单），提供与前台一致的预览、校验错误定位、草稿 / 发布 / 回滚与版本历史。
  - 发布时仍生成离线 bundle 或快照版本，前端在线可加载最新版本，`file://` 可使用内置回退；并发编辑使用版本号（可参照 `sync_data.version` 的乐观锁思路）避免覆盖。
- **注意事项**：编辑器不要开放任意 HTML / JS，保持纯结构化字段与统一转义；前后端需保持与 `tools/validate_content.py` 一致的规则（题量 ≥ 3、选项 ≥ 2 且不重复、`answer` 合法、必填字段、唯一 id 等）；发布影响 SRS 词汇键 `v:<lessonId>:<index>`，调整已有词汇顺序可能改变复习记录对应词条；草稿 / 发布 / 回滚都要有备份与权限控制。

### P3：其他可做的工程化补强

- **共享限频与配额**：将成绩提交限频改为 Redis / MySQL 共享窗口，并为 `/api/chat`、登录 / 注册增加按 IP 与账号的限频。
- **自动化测试与发布流水线**：把内容校验、Python 编译、后端真实 MySQL 测试、Playwright 回归与 zip 校验接入 CI，减少手工发版遗漏。
- **可观测性与备份**：结构化日志、错误上报、健康检查监控、数据库定时备份与恢复演练、发布包校验和公告。

## 5. 开发指南

### 5.1 本地开发环境

- **只改前端 / 内容**：任意现代浏览器 + Python 3 即可；静态服务器 `python3 -m http.server 8765` 后在浏览器调试。注意 `file://` 下不能使用 `fetch` 读取本地 JSON，所以课程内容必须经构建写入 `js/content.js`。
- **跑前端回归**：需要 Python Playwright 包与系统 Chromium（`tests/smoke.py` 固定使用 `/usr/bin/chromium`）；先启动 8765 静态服务器，再运行 `python3 tests/smoke.py`。
- **跑后端**：`python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`；准备 MySQL / MariaDB 与测试库账号，复制 `.env.example` 为 `.env` 并修改；不要提交 `.env`。

### 5.2 如何新增课时 JSON

1. **阅读格式约定**：以 `content/README.md` 为准。课时文件顶层需包含与索引一致的 `id`、`order`、`title`、`date`、`tags`、`summary` 与 `blocks`；`id` 使用小写字母、数字、短横线（校验正则为 `^[a-z0-9][a-z0-9-]*$`），`date` 为 `YYYY-MM-DD`，`tags` 为非空字符串数组，`order` 为正整数且不可重复。
2. **新建课时文件**：在 `content/lessons/` 下创建如 `002-k-row.json`（路径必须位于 `content/` 内，索引中 `file` 字段相对 `content/` 且不得使用绝对路径或 `..`）。
3. **编写 blocks**：每个 block 有唯一 `id`、`type`、`title`，`type` 仅可为：
   - `text`：`paragraphs` 非空字符串数组；
   - `examples`：`items`，每项 `ja`、`kana`、`romaji`、`zh` 必填非空，`note` 可选；
   - `vocab`：`items`，每项 `word`、`kana`、`romaji`、`meaning` 必填非空；
   - `pitfalls`：`items`，每项 `title`、`text` 必填；
   - `quiz`：`questions` 至少 3 题，每题 `id` 在课时内唯一，`prompt`、`options`（至少 2 项且不重复）、`answer`（从 0 开始的合法选项下标）、`explanation` 必填。
   可用上述五种 block 任意组合；解析会校验未在 `course.json` 引用的课时文件并报错。
4. **更新课程索引**：编辑 `content/course.json`，在 `lessons` 数组加入对应条目（`id`、`order`、`title`、`date`、`tags`、`summary`、`file: "lessons/002-k-row.json"`）；上一课 / 下一课按 `order` 排序，目录标签来自所有课时的 `tags` 汇总。
5. **校验并生成**：

   ```bash
   python3 tools/build_content.py          # 校验通过后重写 js/content.js
   python3 tools/validate_content.py       # 校验 JSON、索引与 js/content.js 同步
   python3 tools/build_content.py --check  # CI / 提交前只读检查
   ```

   `js/content.js` 带生成头注释，**不要手工修改**；页面通过普通 `<script>` 加载它，`file://` 离线可用。
6. **同步测试与文档**：运行 `python3 tests/smoke.py`（如课程测试对数量 / 文案有断言则相应更新或新增断言），检查 AI 助教课程上下文、课程小测、词汇加入 SRS 与云同步行为。若新增词汇，注意 SRS 键按 `courseVocabList` 的展平下标生成 `v:<lessonId>:<index>`：调整已有课时中 vocab 的插入位置或顺序会让既有复习记录指向不同词条，建议尽量在末尾追加，或在确认需要时处理旧数据兼容。

### 5.3 如何新增练习模式

1. **确定 id 与分类**：分类字符串会用于本地记录、统计、全站榜与后端白名单，避免使用会与现有分类冲突的名字；带难度的模式可仿照 `memory:<level>`。
2. **注册前端元数据**（`js/app.js`）：
   - 在 `MODES` 增加模式条目（`label`、`desc`、`icon`、`tone`），供练习场卡片与 `categoryLabel` 使用；
   - 在 `CATEGORY_ORDER` 加入分类顺序（若一个模式拆多个分类，如 `memory:4x3`，需分别列出），否则记录页 / 全站榜筛选不会显示；
   - 若新增用户设置项，扩展 `defaultStore().prefs`、`loadStore` 校验和 `renderPracticeSettings`、`prefs` 界面。
3. **实现流程**（`js/app.js`）：
   - 复用四选一可接入 `startQuiz` / `pickFresh` / `buildOptions` / `renderQuestion` / `commitAnswer` / `finishQuiz`；自定义玩法可仿照 `startFlash`、`startMemory`、`startBuild`、`openLesson` 的结构，管理 `app.<mode>` 状态与 `app.practiceScreen`，并在 `syncPracticeScreen`、`renderPracticeSettings`、`init` 的事件绑定中加入新屏幕与按钮处理；
   - 每次作答调用 `recordDailyAnswer(correct)`，需要 SRS 的假名调用 `srsRecord(id, correct)`，答错维护 `store.wrong`，全局 `stats` 与 `stats.byMode` 按现有模式口径更新；
   - 完成时停止计时器，计算 `timeMs ≥ 1` 与 `accuracy ∈ [0, 100]`，调用 `addRecord(category, { timeMs, accuracy, detail })`，本地排行榜与登录后的云端成绩提交会自动生效；
   - 若需要 AI 助教理解新模式，扩展 `getTutorContext()` 与 `js/tutor.js` 的 `formatContext()` / 离线 FAQ（或最少在上下文中给出当前题目与状态）。若使用新 DOM 容器，更新 `index.html` 与 `css/style.css`（含暗色与 360px 移动端）。
4. **后端与文档同步**：
   - 在 `backend/app.py` 的 `ALLOWED_MODES` 加入新的分类字符串（必须与前端 `CATEGORY_ORDER` / `record.category` 完全一致），否则 `/api/scores` 会返回 400 `invalid_mode`，全站榜也无法筛选；
   - 更新 `tests/test_backend.py` 中涉及模式列表 / 排行榜的断言，并在 `tests/smoke.py` 增加模式交互、计分、记录与移动端测试；同步更新 README 与本文件。
5. **兼容性注意**：旧 `kanacho:v1` 与云端快照没有新模式字段时应安全缺省；`loadStore` 对新 `byMode` 键自动保留，但新状态若放顶层字段需在 `defaultStore`、`loadStore` 中加校验并保持向后兼容；`file://` 下不得依赖网络。

### 5.4 如何修改数据库与迁移

- **表结构源文件**：`backend/schema.sql` 是唯一建表脚本，使用 `CREATE TABLE IF NOT EXISTS`、InnoDB、`utf8mb4` / `utf8mb4_unicode_ci`，保持 MySQL 5.7 / 8.0 与 MariaDB 兼容。
- **新库与旧库**：
  1. 先在 `schema.sql` 写入最终的建表 / 列定义（含合理默认值，避免 NOT NULL 无默认值导致旧数据迁移失败），确保新库直接执行即可得到最新结构。
  2. 对已存在表的增量变更，在 `backend/db.py:init_database()` 中按现有 `sync_data.version` 迁移的写法增加幂等检查：查询 `information_schema.COLUMNS`（或 `STATISTICS` / `TABLES`）→ 缺少时执行 `ALTER TABLE ... ADD COLUMN ...` / 建索引。不要使用破坏性 `DROP`，也不要假设用户已重建库。
  3. `schema_statements()` 会去掉以 `--` 开头的行并按分号 `;` 切分 SQL，避免在 `schema.sql` 中加入包含内部分号的存储过程 / 触发器；如确需复杂语句，先调整该解析逻辑并补测试。
- **查询与安全**：`backend/db.py:connect()` 使用 PyMySQL 参数化查询（`%s`）、`DictCursor`、事务（默认 `autocommit=False`）、UTC 会话时区；动态库名走 `validate_db_name`；所有新增 SQL 必须参数化，写操作注意 `commit` / `rollback` 与 `finally: conn.close()`（可参考 `_save_sync`、`delete_account`）。
- **云同步快照的“软 schema”**：`sync_data.payload` 是 `LONGTEXT` JSON 快照，前端 `kanacho:v1` 新增 `course`、`goal`、`srs` 等字段不需要数据库迁移（v1.4.0 即如此）；只需更新 `defaultStore()`、`loadStore()` 的缺省与校验，确保旧快照、缺少字段或损坏字段能安全回退默认值。
- **测试与验证**：
  - 更新 `tests/test_backend.py` 的表结构断言，为新列 / 迁移逻辑增加测试（可使用临时测试库或信息模式断言），运行真实数据库测试；
  - 手工验证旧库升级：先以旧 schema 建库并写入一条数据，再运行 `python3 backend/init_db.py`，确认列已补充且旧数据保留；同时验证新库从零执行成功。
  - 如果需要测试数据库无建库权限，文档中的手工导入方式为：先创建数据库，再 `mysql -u <用户> -p <库名> < backend/schema.sql`，并运行 `python3 backend/init_db.py` 时按报错调整权限或仅执行迁移语句。

### 5.5 如何发布新版本

以下流程按当前 v1.0.0–v1.4.0 的实际做法整理；发布涉及推送与创建 GitHub Release，需在获得对应授权后执行。

1. **更新版本号与文档**
   - 修改 `backend/app.py` 的 `APP_VERSION`（及文件头 docstring 中的版本说明）、`tests/test_backend.py` 中健康检查期望的版本号与测试文件说明；查看旧版本字符串引用：`grep -rn "1\.4\.0" --exclude-dir=.git --exclude=kanacho-site.zip .`（按实际版本替换），更新 README 中版本相关说明与本节开发记录时间线 / 测试数字。
   - 若课程内容有变化，先完成 `python3 tools/build_content.py` 并确认 `python3 tools/build_content.py --check` 通过。
2. **静态检查与测试**
   - 语法与内容检查：

     ```bash
     python3 -m py_compile backend/app.py backend/config.py backend/db.py backend/security.py backend/init_db.py server.py tools/validate_content.py tools/build_content.py tests/smoke.py tests/test_backend.py
     python3 tools/validate_content.py
     python3 tools/build_content.py --check
     ```

   - 接入真实数据库运行后端测试（连接信息用本地测试库，勿写入仓库）：

     ```bash
     DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=kanacho DB_PASSWORD='你的测试库密码' \
       TEST_DB_NAME=kanacho_test KANACHO_REQUIRE_DB=1 python3 tests/test_backend.py
     ```

   - 前端回归：终端 1 启动 `python3 -m http.server 8765`，终端 2 运行 `python3 tests/smoke.py`；如改动了后端 / 云同步 / AI 代理，再以真实 FastAPI + 测试库 + 模拟 AI 上游做一轮端到端冒烟（健康检查版本、静态托管、注册登录、同步冲突、成绩排行榜、AI 代理与用户隔离）。
   - 检查 `git status` 与 `git diff`，确认没有 `.env`、密钥、测试日志或 `__pycache__` 混入。
3. **打包发布资产**
   - 在干净工作树构造 `kanacho-site.zip`（该文件已被 `.gitignore` 忽略，**作为 Release 资产上传，不提交到 Git**）。当前 v1.4.0 资产清单为 27 个文件：`index.html`、`favicon.svg`、`css/`、`js/`、`content/`、`tools/`、`backend/`（含 `__init__.py` 与 `schema.sql`，不含 `__pycache__`）、`server.py`、`requirements.txt`、`.env.example`、`README.md`、`tests/smoke.py`、`tests/test_backend.py`。后续文档加入后建议把 `docs/` 一并打入，使 README 内相对链接在压缩包中也可用。
   - 示例命令（按需增删，务必排除敏感文件与缓存）：

     ```bash
     rm -f kanacho-site.zip
     zip -r kanacho-site.zip index.html favicon.svg css js content tools backend docs server.py requirements.txt .env.example README.md tests \
       -x '*.pyc' '*__pycache__*' '.env' 'backend/.env' 'tests/artifacts/*' 'tests/*.log' 'tests/*.pid'
     unzip -l kanacho-site.zip
     sha256sum kanacho-site.zip
     stat -c '%s' kanacho-site.zip
     ```

   - 核对压缩包中不含 `.env`、真实密码 / token、`.git` 与 zip 自身；`.env.example` 只能保留占位值。
4. **提交、打标签与推送**
   - 按项目现有提交风格创建新提交（不要 amend 已有发布提交），例如 `发布 vX.Y.Z：<主要变更摘要>`；只暂存本任务相关文件。
   - 当前仓库标签为轻量标签，创建并推送标签：

     ```bash
     git add <本次改动文件>
     git commit -m "发布 vX.Y.Z：<主要变更摘要>"
     git tag vX.Y.Z
     git -c http.version=HTTP/1.1 push origin main
     git -c http.version=HTTP/1.1 push origin vX.Y.Z
     ```

   - 推送后核对远程分支与标签指向新提交（如 `git ls-remote --tags origin`）。
5. **创建 GitHub Release 与资产**
   - 使用与历史一致的标题格式 `vX.Y.Z · <主题>` 创建 Release，并上传 `kanacho-site.zip`；Release 说明包含新增功能、关键修复 / 兼容说明、测试与验证数字、压缩包大小与 SHA-256、`file://` / 本地服务器 / 后端运行入口，以及指向仓库 README 的链接。示例：

     ```bash
     gh release create vX.Y.Z kanacho-site.zip \
       --title "vX.Y.Z · <主题>" \
       --notes-file <发布说明文件>
     ```

   - 发布后检查 `gh release view vX.Y.Z`、资产文件与远程提交哈希；按需下载资产复算大小 / SHA-256。
6. **发布检查清单**
   - [ ] 版本号在 `APP_VERSION`、后端测试期望、README / 文档中一致；
   - [ ] `validate_content.py`、`build_content.py --check`、`py_compile`、后端真实库测试、前端 Playwright 回归全部通过；
   - [ ] 课程 / 云同步旧数据兼容（旧库迁移与旧快照加载）已验证；
   - [ ] zip 清单不含 `.env`、密钥、`.git`、缓存，大小与哈希记录在 Release；
   - [ ] 提交与标签已推送，Release 标题、说明、资产与仓库链接完整；未授权时不推送、不创建 Release、不启用 GitHub Pages。
