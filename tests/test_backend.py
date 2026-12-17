#!/usr/bin/env python3
"""かな帖 v1.6.0 后端 API 测试（FastAPI TestClient + 真实 MariaDB/MySQL）。

默认使用独立的测试数据库（kanacho_test），不会改动正式库数据。
数据库连接沿用环境变量 / .env：
    DB_HOST DB_PORT DB_USER DB_PASSWORD
也可用 TEST_DB_NAME 指定测试库名。

运行：
    DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=kanacho DB_PASSWORD=... python3 tests/test_backend.py

数据库账号需要具备测试库的建库/建表权限；连接失败时会明确输出 SKIP 并以 0 退出，
若设置 KANACHO_REQUIRE_DB=1 则改为失败退出。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME") or "kanacho_test"

try:
    import pymysql
    from fastapi.testclient import TestClient
except Exception as exc:  # pragma: no cover - 依赖缺失时给出明确提示
    print("缺少后端测试依赖：%s" % exc)
    print("请先运行：python3 -m pip install -r requirements.txt")
    sys.exit(1)

from backend.app import ALLOWED_MODES, create_app
from backend.config import Settings
from backend.db import connect as db_connect
from backend.db import init_database, schema_statements
from backend.security import (
    hash_password,
    hash_token,
    validate_password,
    validate_username,
    verify_password,
)


class Checker:
    def __init__(self):
        self.total = 0
        self.failed = []

    def check(self, cond, msg):
        self.total += 1
        if cond:
            print("  ok   " + msg)
        else:
            print("  FAIL " + msg)
            self.failed.append(msg)

    def eq(self, actual, expected, msg):
        if actual == expected:
            self.check(True, msg)
        else:
            self.check(False, "%s | actual=%r expected=%r" % (msg, actual, expected))


T = Checker()


def has_cjk(text):
    return isinstance(text, str) and bool(re.search(r"[\u4e00-\u9fff]", text))


def error_message(response):
    try:
        data = response.json()
        return data["error"]["message"], data["error"].get("code", "")
    except Exception:
        return "", ""


def check_error(response, status, code=None, msg_label=""):
    T.eq(response.status_code, status, msg_label + "：HTTP %d" % status)
    message, actual_code = error_message(response)
    T.check(has_cjk(message), msg_label + "：中文错误提示")
    if code:
        T.eq(actual_code, code, msg_label + "：错误码 " + code)
    return message


def bearer(token):
    return {"Authorization": "Bearer " + token}


CAPTCHA_QUESTION_RE = re.compile(r"^(\d+)\s*([+-])\s*(\d+)\s*=\s*\?$")


def solve_captcha(client, headers=None):
    res = client.get("/api/auth/captcha", headers=headers or {})
    if res.status_code != 200:
        raise AssertionError("获取验证码失败：%s %s" % (res.status_code, res.text))
    data = res.json()
    match = CAPTCHA_QUESTION_RE.match(str(data.get("question", "")).strip())
    if not match:
        raise AssertionError("验证码题面格式异常：%r" % data.get("question"))
    a = int(match.group(1))
    b = int(match.group(3))
    answer = a + b if match.group(2) == "+" else a - b
    return data, str(answer)


def captcha_fields(client, headers=None):
    data, answer = solve_captcha(client, headers=headers)
    return {"captchaId": data["captchaId"], "captchaAnswer": answer}


def post_register(client, username, password="secret123", headers=None, **extra):
    payload = {"username": username, "password": password}
    payload.update(captcha_fields(client, headers=headers))
    payload.update(extra)
    return client.post("/api/auth/register", json=payload, headers=headers or {})


def post_login(client, username, password="secret123", headers=None, **extra):
    payload = {"username": username, "password": password}
    payload.update(captcha_fields(client, headers=headers))
    payload.update(extra)
    return client.post("/api/auth/login", json=payload, headers=headers or {})


def clean_db(settings):
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in (
                "class_members",
                "classes",
                "friendships",
                "lessons",
                "practice_records",
                "sync_data",
                "sessions",
                "users",
            ):
                cur.execute("TRUNCATE TABLE `%s`" % table)
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()
    finally:
        conn.close()


def test_security_unit():
    print("\n== 安全工具纯函数 ==")
    T.eq(validate_username("  测试用户_01  "), "测试用户_01", "用户名去除首尾空白")
    T.eq(validate_password("secret1"), "secret1", "合法密码通过")
    for raw, label in [
        ("a", "用户名过短"),
        ("a" * 21, "用户名过长"),
        ("bad name", "用户名含空格"),
        ("bad!name", "用户名含非法字符"),
        ("   ", "空白用户名"),
    ]:
        try:
            validate_username(raw)
            T.check(False, label + "应被拒绝")
        except ValueError as exc:
            T.check(has_cjk(str(exc)), label + "给出中文提示")
    for raw, label in [("12345", "密码过短"), ("x" * 129, "密码过长")]:
        try:
            validate_password(raw)
            T.check(False, label + "应被拒绝")
        except ValueError as exc:
            T.check(has_cjk(str(exc)), label + "给出中文提示")
    for raw, label in [("123456", "常见弱密码"), ("password", "常见英文弱密码"), ("aaaaaaa", "重复字符密码")]:
        try:
            validate_password(raw)
            T.check(False, label + "应被拒绝")
        except ValueError as exc:
            T.check(has_cjk(str(exc)), label + "给出中文提示")
    T.eq(validate_password("kana2026"), "kana2026", "易用强度规则的正常密码通过")

    hashed = hash_password("secret123")
    parts = hashed.split("$")
    T.eq(parts[0], "pbkdf2_sha256", "密码哈希算法为 PBKDF2-SHA256")
    T.check(int(parts[1]) >= 100000, "PBKDF2 迭代次数足够高")
    T.check(len(bytes.fromhex(parts[2])) == 16, "随机盐 16 字节")
    T.check(len(bytes.fromhex(parts[3])) == 32, "摘要 32 字节")
    T.check("secret123" not in hashed, "哈希结果不含明文密码")
    T.check(verify_password("secret123", hashed), "正确密码校验通过")
    T.check(not verify_password("secret124", hashed), "错误密码校验失败")
    T.check(hash_password("secret123") != hashed, "相同密码两次哈希结果不同（独立随机盐）")
    T.check(not verify_password("secret123", "bad-format"), "损坏哈希格式校验失败")
    T.check(not verify_password("secret123", "pbkdf2_sha256$0$00$00"), "非法迭代次数校验失败")
    T.check(not verify_password("secret123", "pbkdf2_sha256$1000$abcd$ef"), "过短盐值校验失败")


def test_schema_and_static(client, settings):
    print("\n== 初始化、表结构与静态托管 ==")
    init_database(settings)
    init_database(settings)
    T.check(True, "初始化脚本可重复执行不报错")

    clean_db(settings)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM sync_data LIKE 'version'")
            has_col = cur.fetchone() is not None
            cur.execute("ALTER TABLE sync_data DROP COLUMN version")
            cur.execute("SHOW COLUMNS FROM sync_data LIKE 'version'")
            dropped = cur.fetchone() is None
            cur.execute("ALTER TABLE users DROP COLUMN is_admin")
            cur.execute("SHOW COLUMNS FROM users LIKE 'is_admin'")
            dropped_admin = cur.fetchone() is None
            cur.execute("DROP TABLE IF EXISTS lessons")
            cur.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                ("迁移测试", "legacy-hash"),
            )
            mig_user_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO sync_data (user_id, payload, payload_bytes, updated_at) "
                "VALUES (%s, %s, %s, UTC_TIMESTAMP())",
                (mig_user_id, '{"migrate":true}', 16),
            )
        conn.commit()
    finally:
        conn.close()
    T.check(has_col and dropped, "模拟旧版 sync_data 表缺少 version 列")
    T.check(dropped_admin, "模拟旧版 users 表缺少 is_admin 列")
    init_database(settings)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM sync_data LIKE 'version'")
            version_col = cur.fetchone()
            cur.execute("SHOW COLUMNS FROM users LIKE 'is_admin'")
            admin_col = cur.fetchone()
            cur.execute("SHOW TABLES LIKE 'lessons'")
            lessons_table = cur.fetchone()
            cur.execute(
                "SELECT sync_data.version, sync_data.payload, users.is_admin FROM sync_data JOIN users ON users.id = sync_data.user_id WHERE sync_data.user_id = %s",
                (mig_user_id,),
            )
            mig_row = cur.fetchone()
    finally:
        conn.close()
    T.check(
        version_col is not None
        and "int" in str(version_col.get("Type", "")).lower()
        and "unsigned" in str(version_col.get("Type", "")).lower(),
        "init_database 自动为旧表补齐 version 无符号整数列",
    )
    T.eq(str(version_col.get("Default")) if version_col else "", "1", "version 列默认值为 1")
    T.check(
        mig_row is not None and int(mig_row["version"]) == 1 and mig_row["payload"] == '{"migrate":true}',
        "旧同步记录保留并回填 version=1",
    )
    T.check(
        admin_col is not None and "tinyint" in str(admin_col.get("Type", "")).lower(),
        "init_database 自动为旧表补齐 is_admin 列",
    )
    T.eq(str(admin_col.get("Default")) if admin_col else "", "0", "is_admin 列默认值为 0")
    T.check(lessons_table is not None, "init_database 自动创建在线课时表")
    clean_db(settings)
    statements = schema_statements()
    T.check(len(statements) == 8, "schema.sql 拆分出 8 条建表语句")
    schema_text = (ROOT / "backend" / "schema.sql").read_text(encoding="utf-8")
    T.check("utf8mb4" in schema_text and "utf8mb4_unicode_ci" in schema_text, "schema.sql 使用 utf8mb4")
    T.check("ENGINE=InnoDB" in schema_text, "schema.sql 使用 InnoDB")
    T.check("OVER (" not in schema_text.upper() and "JSON_" not in schema_text.upper(), "schema.sql 未使用 MySQL 8 专属特性")
    T.check("DEFAULT (UUID())" not in schema_text.upper(), "schema.sql 未使用 MySQL 8 专属默认值")

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES")
            tables = sorted(list(row.values())[0] for row in cur.fetchall())
            cur.execute(
                "SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = %s",
                (settings.db_name,),
            )
            collations = {row["TABLE_NAME"]: row["TABLE_COLLATION"] for row in cur.fetchall()}
            cur.execute(
                "SELECT COUNT(*) AS n FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND CHARACTER_SET_NAME IS NOT NULL "
                "AND CHARACTER_SET_NAME NOT IN ('utf8mb4', 'ascii')",
                (settings.db_name,),
            )
            non_utf8 = int(cur.fetchone()["n"])
            cur.execute(
                "SELECT COUNT(*) AS n FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND CHARACTER_SET_NAME = 'ascii'",
                (settings.db_name,),
            )
            ascii_cols = int(cur.fetchone()["n"])
            cur.execute(
                "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN "
                "('friendships','classes','class_members','lessons')",
                (settings.db_name,),
            )
            new_columns = {}
            for item in cur.fetchall():
                new_columns.setdefault(item["TABLE_NAME"], set()).add(item["COLUMN_NAME"])
    finally:
        conn.close()
    T.eq(
        tables,
        [
            "class_members",
            "classes",
            "friendships",
            "lessons",
            "practice_records",
            "sessions",
            "sync_data",
            "users",
        ],
        "初始化后存在 8 张表",
    )
    T.check(all(str(c).startswith("utf8mb4") for c in collations.values()), "所有表默认排序规则为 utf8mb4")
    T.check(non_utf8 == 0, "除显式 ASCII 编码列外所有文本列均为 utf8mb4")
    T.check(ascii_cols >= 2, "token_hash/mode 使用 ASCII 定长列提升索引效率")
    T.check(
        {"requester_id", "addressee_id", "status", "created_at", "accepted_at"}
        <= new_columns.get("friendships", set()),
        "friendships 表包含申请人、接收人、状态与时间字段",
    )
    T.check(
        {"id", "name", "invite_code", "owner_id", "created_at"}
        <= new_columns.get("classes", set()),
        "classes 表包含名称、唯一邀请码、创建者与时间字段",
    )
    T.check(
        {"class_id", "user_id", "joined_at"} <= new_columns.get("class_members", set()),
        "class_members 表包含班级、成员与加入时间字段",
    )
    T.check(
        {"id", "sort_order", "title", "lesson_date", "tags", "summary", "blocks", "published", "created_at", "updated_at"}
        <= new_columns.get("lessons", set()),
        "lessons 表包含课时内容、发布状态与时间戳字段",
    )

    res = client.get("/api/health")
    T.eq(res.status_code, 200, "健康检查返回 200")
    T.eq(
        res.json(),
        {"ok": True, "version": "1.6.0", "database": "ok"},
        "健康检查 JSON 包含版本与数据库状态",
    )
    T.eq(res.headers.get("cache-control"), "no-store", "API 响应禁止缓存")
    T.eq(res.headers.get("x-content-type-options"), "nosniff", "API 响应带 nosniff")

    res = client.get("/")
    T.eq(res.status_code, 200, "根路径返回静态首页")
    T.check("text/html" in res.headers.get("content-type", ""), "首页 Content-Type 为 HTML")
    html = res.text
    T.check("かな帖" in html and "js/app.js" in html and "js/tutor.js" in html and "js/content.js" in html, "首页包含完整前端脚本引用")
    T.check("window.KANACHO_BACKEND = true" in html, "后端托管首页注入后端可用标记")
    T.eq(res.headers.get("cache-control"), "no-cache", "首页缓存策略为 no-cache")
    T.eq(client.get("/index.html").status_code, 200, "/index.html 返回 200")
    T.eq(client.get("/favicon.svg").status_code, 200, "/favicon.svg 返回 200")
    for asset in ("/css/style.css", "/js/app.js", "/js/data.js", "/js/content.js", "/js/score.js", "/js/live.js", "/js/tutor.js"):
        res = client.get(asset)
        T.eq(res.status_code, 200, "静态资源 %s 返回 200" % asset)
        T.check(len(res.content) > 100, "静态资源 %s 内容非空" % asset)

    T.check('rel="manifest"' in html and "manifest.webmanifest" in html, "首页声明 PWA manifest")
    T.check("apple-touch-icon" in html and "icons/icon-192.png" in html, "首页声明本地 PWA 图标")
    res = client.get("/manifest.webmanifest")
    T.eq(res.status_code, 200, "PWA manifest 返回 200")
    T.check("manifest+json" in res.headers.get("content-type", ""), "manifest Content-Type 正确")
    T.eq(res.headers.get("cache-control"), "no-cache", "manifest 使用 no-cache")
    manifest = res.json()
    T.eq(manifest.get("display"), "standalone", "manifest 使用 standalone 显示模式")
    T.eq(manifest.get("start_url"), "./index.html", "manifest start_url 使用相对路径")
    icon_srcs = [item.get("src") for item in manifest.get("icons", [])]
    T.check(
        "icons/icon-192.png" in icon_srcs and "icons/icon-512.png" in icon_srcs and "icons/icon-maskable-512.png" in icon_srcs,
        "manifest 包含本地 192/512/maskable 图标",
    )
    T.check(all(not str(src).startswith(("http:", "https:", "//")) for src in icon_srcs), "manifest 图标无外链")
    res = client.get("/sw.js")
    T.eq(res.status_code, 200, "Service Worker 脚本返回 200")
    T.check("javascript" in res.headers.get("content-type", ""), "sw.js Content-Type 正确")
    T.eq(res.headers.get("cache-control"), "no-cache", "sw.js 使用 no-cache")
    T.eq(res.headers.get("service-worker-allowed"), "/", "sw.js 允许根作用域")
    sw_text = res.text
    T.check("kanacho-static-" in sw_text and "caches.open" in sw_text and "skipWaiting" in sw_text, "sw.js 包含版本缓存与更新策略")
    T.check("/api/" in sw_text and "authorization" in sw_text.lower(), "sw.js 明确跳过 API 与鉴权请求")
    T.check("http://" not in sw_text and "https://" not in sw_text, "sw.js 不包含外部链接")
    for icon in ("/icons/icon-192.png", "/icons/icon-512.png", "/icons/icon-maskable-512.png", "/icons/apple-touch-icon.png"):
        res = client.get(icon)
        T.eq(res.status_code, 200, "PWA 图标 %s 返回 200" % icon)
        T.check(res.content[:8] == b"\x89PNG\r\n\x1a\n", "PWA 图标 %s 是 PNG 图片" % icon)
        T.check(len(res.content) > 500, "PWA 图标 %s 内容有效" % icon)
    T.check("manifest.webmanifest" in (ROOT / "index.html").read_text(encoding="utf-8"), "静态首页引用 manifest")
    for rel in ("manifest.webmanifest", "sw.js", "icons/icon-192.png", "icons/icon-512.png"):
        T.check("http://" not in (ROOT / rel).read_bytes().decode("utf-8", "ignore") and "https://" not in (ROOT / rel).read_bytes().decode("utf-8", "ignore"), "PWA 资源 %s 无外链" % rel)
    for forbidden in (
        "/backend/app.py",
        "/backend/schema.sql",
        "/backend/__init__.py",
        "/requirements.txt",
        "/.env.example",
        "/.env",
        "/server.py",
        "/README.md",
        "/tests/smoke.py",
        "/backend/config.py",
        "/backend/db.py",
        "/js/../.env",
        "/js/%2e%2e/.env",
        "/css/..%2fbackend/app.py",
    ):
        res = client.get(forbidden)
        T.check(res.status_code in (404, 400), "不暴露内部路径 %s（HTTP %d）" % (forbidden, res.status_code))
    T.eq(client.post("/api/health").status_code, 405, "POST /api/health 返回 405")

    res = client.get("/api/not-exist")
    check_error(res, 404, "http_error", "未知接口")
    res = client.get("/api/auth/login")
    check_error(res, 405, "http_error", "登录接口错误方法")

    res = client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    T.eq(res.status_code, 200, "CORS 预检返回 200")
    T.check(res.headers.get("access-control-allow-origin") in ("*", "http://example.com"), "CORS 允许配置来源")
    T.check("POST" in res.headers.get("access-control-allow-methods", ""), "CORS 允许 POST")


def test_auth(client, settings):
    print("\n== 账号注册 / 登录 / 登出 / 鉴权 ==")
    clean_db(settings)

    res = client.post("/api/auth/register", json={"username": "a", "password": "secret123"})
    check_error(res, 400, "invalid_input", "注册用户名过短")
    res = client.post("/api/auth/register", json={"username": "gooduser", "password": "12345"})
    check_error(res, 400, "invalid_input", "注册密码过短")
    res = client.post("/api/auth/register", json={"username": "bad name", "password": "secret123"})
    check_error(res, 400, "invalid_input", "注册用户名非法字符")
    res = client.post("/api/auth/register", json={"username": "测试用户", "password": "x" * 129})
    check_error(res, 400, "invalid_input", "注册密码过长")
    res = client.post("/api/auth/register", json={})
    check_error(res, 400, "invalid_input", "注册缺少字段")
    res = client.post("/api/auth/register", json={"username": 123, "password": "secret123"})
    check_error(res, 422, "validation_error", "注册字段类型错误")
    res = client.post(
        "/api/auth/register",
        content=b"{bad json",
        headers={"Content-Type": "application/json"},
    )
    check_error(res, 422, "validation_error", "注册非法 JSON")

    res = post_register(client, "测试用户_01", "secret123")
    T.eq(res.status_code, 201, "注册成功返回 201")
    reg = res.json()
    token_reg = reg.get("token", "")
    T.check(isinstance(token_reg, str) and len(token_reg) >= 32, "注册返回高熵会话 token")
    T.eq(reg["user"]["username"], "测试用户_01", "注册返回用户名")
    T.check(isinstance(reg["user"].get("id"), int) and reg["user"]["id"] > 0, "注册返回用户 ID")
    T.check(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", reg.get("expiresAt", "")), "注册返回过期时间")
    T.check("password" not in json.dumps(reg).lower() and "hash" not in json.dumps(reg).lower(), "注册响应不泄露密码哈希")

    res = post_register(client, "测试用户_01", "other123")
    check_error(res, 409, "username_taken", "重复用户名注册")
    res = post_register(client, " 测试用户_01 ", "other123")
    check_error(res, 409, "username_taken", "用户名去空白后重复注册")

    res = post_register(client, "alice", "secret123")
    T.eq(res.status_code, 201, "注册第二个用户（相同密码）成功")
    token_alice = res.json()["token"]
    alice_id = res.json()["user"]["id"]
    uid = reg["user"]["id"]

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT username, password_hash FROM users ORDER BY id")
            rows = cur.fetchall()
            cur.execute("SELECT user_id, token_hash FROM sessions ORDER BY id")
            sessions = cur.fetchall()
    finally:
        conn.close()
    T.eq(len(rows), 2, "数据库写入 2 个用户")
    hash1 = next(r["password_hash"] for r in rows if r["username"] == "测试用户_01")
    hash2 = next(r["password_hash"] for r in rows if r["username"] == "alice")
    T.check(hash1.startswith("pbkdf2_sha256$") and "secret123" not in hash1, "数据库只存加盐哈希，不存明文")
    T.check(hash1 != hash2, "相同密码的两个用户哈希不同（盐不同）")
    T.check(all("secret123" not in (r["password_hash"] or "") for r in rows), "所有用户均无明文密码")
    token_hashes = [s["token_hash"] for s in sessions]
    T.eq(len(token_hashes), 2, "注册时为两个用户各建一条会话")
    T.check(all(len(h) == 64 and re.fullmatch(r"[0-9a-f]{64}", h) for h in token_hashes), "会话表只存 64 位 SHA-256 摘要")
    T.check(token_reg not in token_hashes and hash_token(token_reg) in token_hashes, "会话 token 以哈希形式落库")
    T.check(token_alice not in token_hashes, "第二个 token 同样未明文落库")

    res = client.post("/api/auth/login", json={"username": "测试用户_01", "password": ""})
    check_error(res, 400, "invalid_input", "登录缺少密码")
    res = client.post("/api/auth/login", json={})
    check_error(res, 400, "invalid_input", "登录缺少字段")
    res = post_login(client, "nobody", "secret123")
    check_error(res, 401, "invalid_credentials", "登录不存在用户")
    res = post_login(client, "测试用户_01", "wrongpass")
    check_error(res, 401, "invalid_credentials", "登录密码错误")
    res = post_login(client, " 测试用户_01 ", "secret123")
    T.eq(res.status_code, 200, "正确账号密码登录成功")
    login = res.json()
    token_login = login["token"]
    T.check(token_login and token_login != token_reg, "登录签发新会话 token")
    T.eq(login["user"]["username"], "测试用户_01", "登录返回用户信息")

    res = client.get("/api/auth/me")
    check_error(res, 401, "unauthorized", "无 token 获取当前用户")
    res = client.get("/api/auth/me", headers={"Authorization": "Basic abc"})
    check_error(res, 401, "unauthorized", "非 Bearer 认证头")
    res = client.get("/api/auth/me", headers={"Authorization": "Bearer "})
    check_error(res, 401, "unauthorized", "空 Bearer token")
    res = client.get("/api/auth/me", headers=bearer("not-a-real-token"))
    check_error(res, 401, "unauthorized", "无效 token")
    res = client.get("/api/auth/me", headers=bearer("x" * 300))
    check_error(res, 401, "unauthorized", "超长 token")
    res = client.get("/api/auth/me", headers=bearer("wrong-alice-token"))
    check_error(res, 401, "unauthorized", "伪造 token")

    res = client.get("/api/auth/me", headers=bearer(token_login))
    T.eq(res.status_code, 200, "有效 token 获取当前用户成功")
    me = res.json()
    T.eq(me["user"]["username"], "测试用户_01", "当前用户信息正确")
    T.eq(me["user"]["id"], uid, "当前用户 ID 正确")
    T.check("password" not in json.dumps(me).lower() and "token" not in json.dumps(me).lower(), "me 响应不泄露敏感字段")
    res = client.get("/api/auth/me", headers={"Authorization": "bearer " + token_login})
    T.eq(res.status_code, 200, "小写 bearer 前缀同样被接受")

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE sessions SET expires_at = UTC_TIMESTAMP() - INTERVAL 1 MINUTE WHERE token_hash = %s",
                (hash_token(token_login),),
            )
        conn.commit()
    finally:
        conn.close()
    res = client.get("/api/auth/me", headers=bearer(token_login))
    check_error(res, 401, "unauthorized", "过期 token 被拒绝")
    res = client.get("/api/auth/me", headers=bearer(token_reg))
    T.eq(res.status_code, 200, "另一条未过期会话仍有效")
    res = post_login(client, "测试用户_01", "secret123")
    T.eq(res.status_code, 200, "过期后重新登录成功")
    token_login2 = res.json()["token"]

    res = client.post("/api/auth/logout")
    check_error(res, 401, "unauthorized", "未登录调用登出")
    res = client.post("/api/auth/logout", headers=bearer(token_login2))
    T.eq(res.status_code, 200, "登出成功返回 200")
    T.eq(res.json(), {"ok": True}, "登出响应体正确")
    res = client.get("/api/auth/me", headers=bearer(token_login2))
    check_error(res, 401, "unauthorized", "登出后 token 失效")
    res = client.post("/api/auth/logout", headers=bearer(token_login2))
    check_error(res, 401, "unauthorized", "重复登出被拒绝")
    res = client.get("/api/auth/me", headers=bearer(token_reg))
    T.eq(res.status_code, 200, "登出仅失效当前会话，不影响其他会话")
    res = client.get("/api/auth/me", headers=bearer(token_alice))
    T.eq(res.status_code, 200, "其他用户会话不受影响")

    return {"uid": uid, "token": token_reg, "username": "测试用户_01", "alice_id": alice_id, "token_alice": token_alice}


def test_account_management(client, settings):
    print("\n== 修改密码 / 注销账号 ==")
    res = client.post("/api/auth/change-password", json={"oldPassword": "oldpass123", "newPassword": "newpass123"})
    check_error(res, 401, "unauthorized", "未登录修改密码")
    res = client.delete("/api/account")
    check_error(res, 401, "unauthorized", "未登录注销账号")

    res = post_register(client, "pwduser", "oldpass123")
    T.eq(res.status_code, 201, "注册修改密码测试用户")
    pwd_uid = res.json()["user"]["id"]
    token_a = res.json()["token"]
    res = post_login(client, "pwduser", "oldpass123")
    T.eq(res.status_code, 200, "同一用户第二次登录")
    token_b = res.json()["token"]

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (pwd_uid,))
            old_hash = cur.fetchone()["password_hash"]
    finally:
        conn.close()

    for payload, code, label in [
        ({"oldPassword": "", "newPassword": "newpass123"}, 400, "缺少当前密码"),
        ({"oldPassword": "oldpass123", "newPassword": "12345"}, 400, "新密码过短"),
        ({"oldPassword": "oldpass123", "newPassword": "x" * 129}, 400, "新密码过长"),
        ({"oldPassword": "oldpass123", "newPassword": "oldpass123"}, 400, "新密码与原密码相同"),
        ({"oldPassword": "wrongpass123", "newPassword": "newpass123"}, 400, "当前密码错误"),
        ({"newPassword": "newpass123"}, 400, "缺少旧密码字段"),
        ({"oldPassword": "oldpass123"}, 400, "缺少新密码字段"),
    ]:
        res = client.post("/api/auth/change-password", headers=bearer(token_a), json=payload)
        message = check_error(res, code, None, "修改密码校验：" + label)
        T.check(has_cjk(message), "修改密码校验中文提示：" + label)
    res = client.get("/api/auth/me", headers=bearer(token_b))
    T.eq(res.status_code, 200, "校验失败不会使其他会话失效")

    res = client.post(
        "/api/auth/change-password",
        headers=bearer(token_a),
        json={"oldPassword": "oldpass123", "newPassword": "newpass123"},
    )
    T.eq(res.status_code, 200, "修改密码成功返回 200")
    changed = res.json()
    T.eq(changed.get("ok"), True, "修改密码响应 ok")
    T.check(has_cjk(changed.get("message")), "修改密码返回中文提示")
    T.check("newpass123" not in res.text and "oldpass123" not in res.text, "修改密码响应不泄露密码")

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (pwd_uid,))
            new_hash = cur.fetchone()["password_hash"]
            cur.execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id = %s", (pwd_uid,))
            session_count = int(cur.fetchone()["n"])
    finally:
        conn.close()
    T.check(new_hash != old_hash and new_hash.startswith("pbkdf2_sha256$"), "修改密码写入新的加盐哈希")
    T.check("newpass123" not in new_hash, "数据库不保存新密码明文")
    T.eq(session_count, 1, "修改密码后仅保留当前会话")

    res = client.get("/api/auth/me", headers=bearer(token_a))
    T.eq(res.status_code, 200, "修改密码的当前会话保持有效")
    res = client.get("/api/auth/me", headers=bearer(token_b))
    check_error(res, 401, "unauthorized", "其他设备会话已退出")
    res = post_login(client, "pwduser", "oldpass123")
    check_error(res, 401, "invalid_credentials", "旧密码不能再登录")
    res = post_login(client, "pwduser", "newpass123")
    T.eq(res.status_code, 200, "新密码可以登录")
    token_new = res.json()["token"]

    res = post_register(client, "deluser", "secret123")
    T.eq(res.status_code, 201, "注册待注销测试用户")
    del_uid = res.json()["user"]["id"]
    del_token_a = res.json()["token"]
    res = post_login(client, "deluser", "secret123")
    T.eq(res.status_code, 200, "待注销用户第二次登录")
    del_token_b = res.json()["token"]
    res = client.put("/api/sync", headers=bearer(del_token_a), json={"data": {"progress": {"total": 1}}})
    T.eq(res.status_code, 200, "待注销用户写入同步数据")
    res = client.post(
        "/api/scores",
        headers=bearer(del_token_a),
        json={"mode": "kana2romaji", "timeMs": 3000, "accuracy": 100, "detail": "delete-me"},
    )
    T.eq(res.status_code, 201, "待注销用户写入成绩")

    res = client.delete("/api/account", headers=bearer(del_token_a))
    T.eq(res.status_code, 200, "注销账号成功返回 200")
    T.eq(res.json(), {"ok": True}, "注销账号响应体正确")
    for label, tok in [("当前会话", del_token_a), ("其他会话", del_token_b)]:
        res = client.get("/api/auth/me", headers=bearer(tok))
        check_error(res, 401, "unauthorized", "注销后%s失效" % label)
    res = client.get("/api/sync", headers=bearer(del_token_a))
    check_error(res, 401, "unauthorized", "注销后无法访问同步数据")
    res = post_login(client, "deluser", "secret123")
    check_error(res, 401, "invalid_credentials", "注销后账号无法登录")
    res = client.delete("/api/account", headers=bearer(del_token_a))
    check_error(res, 401, "unauthorized", "注销后重复注销被拒绝")

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            counts = {}
            for table in ("users", "sessions", "sync_data", "practice_records"):
                col = "id" if table == "users" else "user_id"
                cur.execute("SELECT COUNT(*) AS n FROM `%s` WHERE `%s` = %%s" % (table, col), (del_uid,))
                counts[table] = int(cur.fetchone()["n"])
    finally:
        conn.close()
    T.eq(counts, {"users": 0, "sessions": 0, "sync_data": 0, "practice_records": 0}, "注销后清除用户及全部关联数据")
    res = client.get("/api/auth/me", headers=bearer(token_a))
    T.eq(res.status_code, 200, "注销账号不影响其他用户")
    res = client.get("/api/auth/me", headers=bearer(token_new))
    T.eq(res.status_code, 200, "已改密用户的其他会话不受注销操作影响")


def test_sync(client, settings, alice_token):
    print("\n== 云同步 ==")
    res = post_login(client, "测试用户_01", "secret123")
    token = res.json()["token"]

    res = client.get("/api/sync")
    check_error(res, 401, "unauthorized", "未登录读取同步数据")
    res = client.put("/api/sync", json={"data": {"x": 1}})
    check_error(res, 401, "unauthorized", "未登录写入同步数据")
    res = client.put("/api/sync", headers={"Authorization": "Bearer invalid"}, json={"data": {"x": 1}})
    check_error(res, 401, "unauthorized", "无效 token 写入同步数据")

    res = client.get("/api/sync", headers=bearer(token))
    T.eq(res.status_code, 200, "首次读取同步数据成功")
    body = res.json()
    T.eq(body["data"], None, "首次同步数据为空")
    T.eq(body["bytes"], 0, "首次同步字节数为 0")
    T.eq(body["updatedAt"], None, "首次同步无更新时间")
    T.eq(body["version"], 0, "首次同步版本号为 0")
    T.eq(body["maxBytes"], settings.sync_max_bytes, "返回同步大小上限")

    payload = {
        "stats": {"total": 208, "correct": 200, "bestStreak": 42},
        "known": {"h:あ": True, "k:ア": True},
        "records": [{"category": "kana2romaji", "timeMs": 12345, "accuracy": 96, "detail": "中文·日本語·😀"}],
        "prefs": {"sound": False, "note": "テスト"},
        "nested": {"list": [1, 2.5, None, False, "x"], "empty": {}},
    }
    res = client.put("/api/sync", headers=bearer(token), json={"data": payload})
    T.eq(res.status_code, 200, "上传同步数据返回 200")
    put_body = res.json()
    T.eq(put_body["ok"], True, "上传响应 ok")
    expected_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    T.eq(put_body["bytes"], expected_bytes, "上传返回 UTF-8 字节数正确")
    T.check(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", put_body.get("updatedAt", "")), "上传返回 ISO 时间")
    T.eq(put_body["maxBytes"], settings.sync_max_bytes, "上传响应含上限")
    T.eq(put_body["version"], 1, "首次上传版本号递增为 1")

    res = client.get("/api/sync", headers=bearer(token))
    T.eq(res.status_code, 200, "上传后读取成功")
    got = res.json()
    T.eq(got["data"], payload, "同步数据往返完全一致（含中文/日文/emoji/浮点/布尔）")
    T.eq(got["bytes"], expected_bytes, "读取字节数与写入一致")
    T.eq(got["updatedAt"], put_body["updatedAt"], "读取更新时间与写入一致")
    T.eq(got["version"], 1, "读取版本号与写入一致")

    direct = {"progress": {"kana2romaji": {"best": 999}}, "version": 2}
    res = client.put("/api/sync", headers=bearer(token), json=direct)
    T.eq(res.status_code, 200, "PUT 直接传进度对象兼容成功")
    T.eq(res.json()["version"], 2, "旧格式上传同样递增版本号")
    res = client.get("/api/sync", headers=bearer(token))
    T.eq(res.json()["data"], direct, "直接传对象原样保存并可读取")
    T.eq(res.json()["version"], 2, "直接传对象后读取版本号为 2")

    res = client.get("/api/sync", headers=bearer(alice_token))
    T.eq(res.status_code, 200, "其他用户读取同步数据成功")
    T.eq(res.json()["data"], None, "用户间同步数据互相隔离")
    T.eq(res.json()["version"], 0, "其他用户同步版本号独立为 0")
    res = client.put(
        "/api/sync",
        headers=bearer(alice_token),
        json={"data": {"alice": 1}, "baseVersion": 5},
    )
    check_error(res, 409, "sync_conflict", "无云端数据但基准版本过期")
    res = client.put(
        "/api/sync",
        headers=bearer(alice_token),
        json={"data": {"alice": 1}, "baseVersion": 0},
    )
    T.eq(res.status_code, 200, "基准版本 0 可创建首份云端数据")
    T.eq(res.json()["version"], 1, "其他用户首份数据版本号为 1")

    res = client.put("/api/sync", headers=bearer(token), content=b"")
    check_error(res, 400, "empty_body", "空请求体上传")
    res = client.put("/api/sync", headers=bearer(token), content=b"{not json")
    check_error(res, 400, "invalid_json", "非法 JSON 上传")
    res = client.put("/api/sync", headers=bearer(token), json=[1, 2, 3])
    check_error(res, 400, "invalid_sync", "数组请求体上传")
    res = client.put("/api/sync", headers=bearer(token), json={"data": "字符串"})
    check_error(res, 400, "invalid_sync", "data 非对象上传")
    res = client.put("/api/sync", headers=bearer(token), json={"data": [1, 2]})
    check_error(res, 400, "invalid_sync", "data 为数组上传")
    for bad_payload, label in [
        ({"data": {"a": 1}, "baseVersion": True}, "baseVersion 为布尔值"),
        ({"data": {"a": 1}, "baseVersion": -1}, "baseVersion 为负数"),
        ({"data": {"a": 1}, "baseVersion": "1"}, "baseVersion 为字符串"),
        ({"data": {"a": 1}, "baseVersion": 1.5}, "baseVersion 为小数"),
        ({"data": {"a": 1}, "baseUpdatedAt": 123}, "baseUpdatedAt 非字符串"),
        ({"data": {"a": 1}, "baseUpdatedAt": "x" * 65}, "baseUpdatedAt 过长"),
    ]:
        res = client.put("/api/sync", headers=bearer(token), json=bad_payload)
        check_error(res, 400, "invalid_sync", "同步版本字段校验：" + label)
    res = client.put(
        "/api/sync",
        headers={**bearer(token), "Content-Type": "application/json"},
        content=b'{"data":{"bad":NaN}}',
    )
    message = check_error(res, 400, "invalid_sync", "含 NaN 的 JSON 上传")
    T.check("无法保存" in message, "NaN 错误提示说明原因")
    res = client.put("/api/sync", headers=bearer(token), json={"data": {"big": "a" * (settings.sync_max_bytes + 1)}})
    message = check_error(res, 413, "sync_too_large", "超过同步上限上传")
    T.check("512 KB" in message, "超限提示包含大小上限")
    res = client.put(
        "/api/sync",
        headers={**bearer(token), "Content-Type": "application/json"},
        content=b'{"data":{"big":"' + b"a" * (settings.sync_max_bytes + 9000) + b'"}}',
    )
    check_error(res, 413, "sync_too_large", "远超上限的请求被提前拒绝")
    res = client.get("/api/sync", headers=bearer(token))
    T.eq(res.json()["data"], direct, "失败的上传不会破坏已有同步数据")
    T.eq(res.json()["version"], 2, "失败的上传不会改变版本号")

    res = client.put(
        "/api/sync",
        headers=bearer(token),
        json={"data": {"stale": True}, "baseVersion": 1},
    )
    conflict_msg = check_error(res, 409, "sync_conflict", "旧版本号上传触发冲突")
    T.check("其他设备" in conflict_msg, "版本冲突提示说明其他设备已更新")
    res = client.put(
        "/api/sync",
        headers=bearer(token),
        json={"data": {"stale": True}, "baseUpdatedAt": "2000-01-01T00:00:00Z"},
    )
    check_error(res, 409, "sync_conflict", "旧更新时间上传触发冲突")
    after_conflict = client.get("/api/sync", headers=bearer(token)).json()
    T.eq(after_conflict["data"], direct, "版本/时间冲突不会覆盖云端数据")
    T.eq(after_conflict["version"], 2, "冲突请求不会改变版本号")

    latest = {"progress": {"kana2romaji": {"best": 1000}}, "version": 3, "conflict": "resolved"}
    res = client.put(
        "/api/sync",
        headers=bearer(token),
        json={
            "data": latest,
            "baseVersion": after_conflict["version"],
            "baseUpdatedAt": after_conflict["updatedAt"],
        },
    )
    T.eq(res.status_code, 200, "携带最新版本与时间上传成功")
    T.eq(res.json()["version"], 3, "确认版本一致后版本号递增为 3")
    synced = client.get("/api/sync", headers=bearer(token)).json()
    T.eq(synced["data"], latest, "版本匹配时新数据成功写入")
    T.eq(synced["version"], 3, "读取到最新版本号 3")

    small = replace(settings, sync_max_bytes=1024)
    small_app = create_app(small)
    small_client = TestClient(small_app, raise_server_exceptions=False)
    res = small_client.put("/api/sync", headers=bearer(token), json={"data": {"a": "b" * 1020}})
    T.eq(res.status_code, 413, "自定义上限（1024 字节）生效")
    res = small_client.put("/api/sync", headers=bearer(token), json={"data": {"a": "b" * 10}})
    T.eq(res.status_code, 200, "自定义上限内数据可上传")
    T.eq(res.json()["maxBytes"], 1024, "自定义上限在响应中返回")
    T.eq(res.json()["version"], 4, "小上限实例继续递增共享版本号")


def test_scores_and_leaderboard(client, settings, token):
    print("\n== 练习成绩与全站排行榜 ==")
    clean_db(settings)

    res = client.post("/api/scores", json={"mode": "kana2romaji", "timeMs": 1000, "accuracy": 80})
    check_error(res, 401, "unauthorized", "未登录提交成绩")
    res = client.post("/api/scores", headers=bearer("bad"), json={"mode": "kana2romaji", "timeMs": 1000, "accuracy": 80})
    check_error(res, 401, "unauthorized", "无效 token 提交成绩")

    def fresh_user(name, password="secret123"):
        r = post_register(client, name, password)
        assert r.status_code == 201, (name, r.status_code, r.text)
        return r.json()["token"]

    u1_name = "小明"
    u2_name = "alice"
    u3_name = "bob"
    t1 = fresh_user(u1_name)
    t2 = fresh_user(u2_name)
    t3 = fresh_user(u3_name)

    for payload, code, label in [
        ({"mode": "unknown-mode", "timeMs": 1000, "accuracy": 80}, 400, "非法模式"),
        ({"mode": "memory:9x9", "timeMs": 1000, "accuracy": 80}, 400, "非法配对关卡模式"),
        ({"mode": "", "timeMs": 1000, "accuracy": 80}, 400, "空模式"),
        ({"mode": "flash", "timeMs": 0, "accuracy": 80}, 400, "用时为 0"),
        ({"mode": "flash", "timeMs": -5, "accuracy": 80}, 400, "用时为负数"),
        ({"mode": "flash", "timeMs": 86400001, "accuracy": 80}, 400, "用时超过上限"),
        ({"mode": "flash", "timeMs": 100, "accuracy": -1}, 400, "正确率负数"),
        ({"mode": "flash", "timeMs": 100, "accuracy": 101}, 400, "正确率超过 100"),
        ({"mode": "flash", "timeMs": "abc", "accuracy": 80}, 422, "用时分非数字"),
        ({"mode": "flash", "timeMs": 100.5, "accuracy": 80}, 422, "用时为非整数小数"),
        ({"mode": "flash", "timeMs": 100, "accuracy": "x"}, 422, "正确率非数字"),
        ({"timeMs": 100, "accuracy": 80}, 400, "缺少模式"),
        ({"mode": "kana2romaji", "timeMs": 1000, "accuracy": 80, "detail": 123}, 422, "detail 非字符串"),
    ]:
        res = client.post("/api/scores", headers=bearer(t1), json=payload)
        check_error(res, code, None, label)

    res = client.post(
        "/api/scores",
        headers=bearer(t1),
        json={"mode": "kana2romaji", "timeMs": 5000, "accuracy": 80, "detail": "slow"},
    )
    T.eq(res.status_code, 201, "提交成绩返回 201")
    created = res.json()
    T.eq(created["ok"], True, "提交成绩响应 ok")
    T.eq(created["record"]["mode"], "kana2romaji", "提交成绩返回模式")
    T.eq(created["record"]["timeMs"], 5000, "提交成绩返回用时")
    T.eq(created["record"]["accuracy"], 80, "提交成绩返回正确率")
    T.eq(created["record"]["detail"], "slow", "提交成绩返回说明")
    T.eq(created["record"]["username"], u1_name, "提交成绩返回用户名")
    T.check(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", created["record"].get("date", "")), "提交成绩返回日期")
    T.check("user_id" not in json.dumps(created) and "token" not in json.dumps(created).lower(), "提交成绩不泄露内部字段")

    def submit(token, mode, time_ms, accuracy, detail=""):
        r = client.post(
            "/api/scores",
            headers=bearer(token),
            json={"mode": mode, "timeMs": time_ms, "accuracy": accuracy, "detail": detail},
        )
        T.eq(r.status_code, 201, "提交 %s %dms %d%%" % (mode, time_ms, accuracy))
        return r

    submit(t1, "kana2romaji", 3000, 90, "u1-a")
    submit(t1, "kana2romaji", 3000, 100, "u1-b-best")
    submit(t1, "listening", 2000, 95, "u1-listen")
    submit(t2, "kana2romaji", 2500, 70, "u2-fast")
    submit(t2, "kana2romaji", 3500, 100, "u2-slow")
    submit(t2, "flash", 4000, 100, "u2-flash")
    submit(t3, "kana2romaji", 3000, 100, "u3-tie")
    submit(t3, "listening", 2000, 95, "u3-listen-tie")

    long_detail = "长" * 200
    res = client.post(
        "/api/scores",
        headers=bearer(t2),
        json={"mode": "mix", "timeMs": 1000, "accuracy": 100, "detail": long_detail},
    )
    T.eq(res.status_code, 201, "超长 detail 提交成功")
    T.eq(len(res.json()["record"]["detail"]), 160, "detail 截断为 160 字符")
    res = client.post(
        "/api/scores",
        headers=bearer(t2),
        json={"mode": "mix", "timeMs": 1000, "accuracy": 100, "detail": "a\x00b"},
    )
    T.eq(res.status_code, 201, "detail 含 NUL 字符提交成功")
    T.eq(res.json()["record"]["detail"], "ab", "detail 移除 NUL 字符（MySQL 兼容）")

    res = client.get("/api/leaderboard")
    T.eq(res.status_code, 200, "未登录可公开查看排行榜")
    body = res.json()
    T.eq(body["mode"], "all", "默认排行榜模式为 all")
    T.eq(body["limit"], 20, "排行榜上限 20")
    T.check("items" in body and "count" in body, "排行榜包含 items/count")
    T.check(True, "排行榜公开可访问，无需 token")

    res = client.get("/api/leaderboard?mode=invalid-mode")
    check_error(res, 400, "invalid_mode", "排行榜非法模式")

    res = client.get("/api/leaderboard?mode=kana2romaji")
    body = res.json()
    T.eq(body["mode"], "kana2romaji", "指定模式回显正确")
    items = body["items"]
    T.eq(len(items), 3, "指定模式每个用户只保留一条最好成绩")
    T.eq([i["username"] for i in items], [u2_name, u1_name, u3_name], "按用时升序，同用时按正确率降序、再按提交时间排序")
    T.eq([i["rank"] for i in items], [1, 2, 3], "排行榜名次连续")
    T.eq(items[0]["timeMs"], 2500, "第一名取该用户最快成绩")
    T.eq(items[0]["detail"], "u2-fast", "第一名说明来自最好成绩")
    T.eq(items[1]["accuracy"], 100, "同用时正确率更高者在前")
    T.eq(items[1]["detail"], "u1-b-best", "取正确率更高的并列最快成绩")
    T.eq(items[2]["detail"], "u3-tie", "同分同用时后提交者排后")
    T.check(all("password" not in json.dumps(i).lower() for i in items), "排行榜不泄露密码字段")
    T.check(all(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", i["date"]) for i in items), "排行榜日期为 ISO UTC")

    res = client.get("/api/leaderboard?mode=all")
    body = res.json()
    items = body["items"]
    T.eq(len(items), 3, "全部模式每用户只保留一条最好成绩")
    T.eq([i["username"] for i in items], [u2_name, u1_name, u3_name], "全部模式取每用户跨模式最快成绩排序")
    T.eq(items[0]["timeMs"], 1000, "u2 全部模式最好成绩为 mix 1000ms")
    T.eq(items[0]["mode"], "mix", "全部模式返回最好成绩所属模式")
    T.eq(items[1]["timeMs"], 2000, "u1 全部模式最好成绩为 listening 2000ms")
    T.eq(items[1]["mode"], "listening", "u1 全部模式最好成绩模式正确")
    T.eq(items[2]["mode"], "listening", "u3 全部模式最好成绩模式正确")
    res = client.get("/api/leaderboard?mode=")
    T.eq(res.json()["mode"], "all", "空 mode 等同于 all")

    res = client.get("/api/leaderboard?mode=listening")
    items = res.json()["items"]
    T.eq([i["username"] for i in items], [u1_name, u3_name], "listening 榜仅含对应模式成绩且顺序正确")
    res = client.get("/api/leaderboard?mode=flash")
    items = res.json()["items"]
    T.eq(len(items), 1, "flash 榜仅 1 条")
    T.eq(items[0]["timeMs"], 4000, "flash 榜成绩正确")
    T.eq(items[0]["detail"], "u2-flash", "flash 榜说明正确")

    bulk_tokens = []
    for index in range(21):
        bulk_tokens.append(fresh_user("bulk%02d" % index))
    for index, bulk_token in enumerate(bulk_tokens, start=1):
        submit(bulk_token, "flash", 1000 + index * 100, 90, "bulk-%d" % index)

    res = client.get("/api/leaderboard?mode=flash")
    body = res.json()
    T.eq(body["count"], 20, "超过 20 人时只返回 20 条")
    T.eq(len(body["items"]), 20, "返回数组长度 20")
    T.eq([i["rank"] for i in body["items"]], list(range(1, 21)), "名次 1..20 连续")
    T.eq(len({i["username"] for i in body["items"]}), 20, "Top 20 用户名不重复")
    T.eq(body["items"][0]["timeMs"], 1100, "Top 20 第一名用时最小")
    T.eq(body["items"][-1]["timeMs"], 3000, "Top 20 最后一名为第 20 快")
    T.eq(body["items"][-1]["username"], "bulk19", "Top 20 截断掉更慢的用户")
    T.check(all(i["timeMs"] <= 3000 for i in body["items"]), "被截断的慢成绩不在榜单中")

    modes_token = fresh_user("modes")
    for mode in ALLOWED_MODES:
        res = client.post(
            "/api/scores",
            headers=bearer(modes_token),
            json={"mode": mode, "timeMs": 60000, "accuracy": 50, "detail": mode},
        )
        T.eq(res.status_code, 201, "允许的模式可提交：%s" % mode)
    T.eq(len(ALLOWED_MODES), 13, "允许提交的模式共 13 个")

    boundary_token = fresh_user("boundary")
    res = client.post(
        "/api/scores",
        headers=bearer(boundary_token),
        json={"mode": "kana2romaji", "timeMs": 499, "accuracy": 80},
    )
    short_msg = check_error(res, 400, "invalid_time", "过短用时被基本校验拒绝")
    T.check("过短" in short_msg, "过短用时提示说明原因")
    res = client.post(
        "/api/scores",
        headers=bearer(boundary_token),
        json={"mode": "kana2romaji", "timeMs": 100, "accuracy": -1},
    )
    check_error(res, 400, "invalid_accuracy", "正确率校验优先于最短用时校验")
    res = client.post(
        "/api/scores",
        headers=bearer(boundary_token),
        json={"mode": "kana2romaji", "timeMs": 500, "accuracy": 80},
    )
    T.eq(res.status_code, 201, "用时 500ms 边界值可正常提交")

    T.eq(
        (settings.score_rate_limit, settings.score_rate_window),
        (20, 60),
        "成绩限频默认配置为 60 秒 20 次",
    )
    limited_settings = replace(settings, score_rate_limit=2, score_rate_window=1)
    limited_app = create_app(limited_settings)
    limited_client = TestClient(limited_app, raise_server_exceptions=False)
    rl_token = fresh_user("ratelimit")
    rl_other_token = fresh_user("ratelimit_other")
    for index in range(2):
        res = limited_client.post(
            "/api/scores",
            headers=bearer(rl_token),
            json={"mode": "kana2romaji", "timeMs": 3000 + index, "accuracy": 90},
        )
        T.eq(res.status_code, 201, "限频窗口内第 %d 次提交成功" % (index + 1))
    res = limited_client.post(
        "/api/scores",
        headers=bearer(rl_token),
        json={"mode": "kana2romaji", "timeMs": 3100, "accuracy": 90},
    )
    limited_msg = check_error(res, 429, "rate_limited", "超出成绩限频返回 429")
    T.check("频繁" in limited_msg, "限频提示说明提交过于频繁")
    retry_after = res.headers.get("retry-after", "")
    T.check(retry_after.isdigit() and int(retry_after) >= 1, "限频响应包含 Retry-After 秒数")
    res = limited_client.post(
        "/api/scores",
        headers=bearer(rl_other_token),
        json={"mode": "kana2romaji", "timeMs": 3200, "accuracy": 90},
    )
    T.eq(res.status_code, 201, "限频按用户隔离，不影响其他用户")
    res = limited_client.post(
        "/api/scores",
        headers=bearer(rl_token),
        json={"mode": "kana2romaji", "timeMs": 100, "accuracy": 90},
    )
    check_error(res, 400, "invalid_time", "限频状态下非法成绩仍先返回参数校验错误")
    time.sleep(1.15)
    res = limited_client.post(
        "/api/scores",
        headers=bearer(rl_token),
        json={"mode": "kana2romaji", "timeMs": 3300, "accuracy": 90},
    )
    T.eq(res.status_code, 201, "限频时间窗口过后可继续提交")


def _sample_lesson_payload(**overrides):
    payload = {
        "order": 2,
        "title": "第 2 课：在线课时测试",
        "date": "2026-12-17",
        "tags": ["在线", "测试"],
        "summary": "用于验证在线课时增删改查与静态课时合并。",
        "published": False,
        "blocks": [
            {"id": "text-1", "type": "text", "title": "讲解", "paragraphs": ["第一段讲解。", "第二段讲解。"]},
            {
                "id": "examples-1",
                "type": "examples",
                "title": "例句",
                "items": [
                    {
                        "ja": "こんにちは。",
                        "kana": "こんにちは。",
                        "romaji": "konnichiwa",
                        "zh": "你好。",
                        "note": "常用问候",
                    }
                ],
            },
            {
                "id": "vocab-1",
                "type": "vocab",
                "title": "词汇",
                "items": [{"word": "猫", "kana": "ねこ", "romaji": "neko", "meaning": "猫"}],
            },
            {
                "id": "pitfalls-1",
                "type": "pitfalls",
                "title": "易错点",
                "items": [{"title": "长音", "text": "注意长音要拖长一拍。"}],
            },
            {
                "id": "quiz-1",
                "type": "quiz",
                "title": "小测",
                "questions": [
                    {
                        "id": "q1",
                        "prompt": "「猫」怎么读？",
                        "options": ["ねこ", "いぬ", "とり"],
                        "answer": 0,
                        "explanation": "猫读作ねこ。",
                    },
                    {
                        "id": "q2",
                        "prompt": "「こんにちは」是什么意思？",
                        "options": ["早上好", "你好", "晚安"],
                        "answer": 1,
                        "explanation": "こんにちは表示你好。",
                    },
                    {
                        "id": "q3",
                        "prompt": "「ねこ」的罗马音是？",
                        "options": ["neko", "niko", "naku"],
                        "answer": 0,
                        "explanation": "ねこ的罗马音是 neko。",
                    },
                ],
            },
        ],
    }
    payload.update(overrides)
    return payload


def test_admin_lessons(client, settings):
    print("\n== 在线课时与管理员权限 ==")
    clean_db(settings)
    admin_settings = replace(settings, admin_usernames=("lessonadmin",))
    admin_client = TestClient(create_app(admin_settings), raise_server_exceptions=False)

    res = post_register(admin_client, "lessonadmin", "secret123")
    T.eq(res.status_code, 201, "注册管理员配置中的用户")
    admin_token = res.json()["token"]
    T.eq(res.json()["user"].get("isAdmin"), True, "注册时按 ADMIN_USERNAMES 标记 isAdmin")
    admin_id = res.json()["user"]["id"]
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT is_admin FROM users WHERE id = %s", (admin_id,))
            T.eq(int(cur.fetchone()["is_admin"]), 1, "管理员标记写入 users.is_admin")
    finally:
        conn.close()

    res = post_register(client, "normaluser", "secret123")
    T.eq(res.status_code, 201, "注册普通用户")
    normal_token = res.json()["token"]
    T.eq(res.json()["user"].get("isAdmin"), False, "普通用户 isAdmin 为 false")
    res = post_login(client, "lessonadmin", "secret123")
    T.eq(res.status_code, 200, "管理员登录成功")
    T.eq(res.json()["user"].get("isAdmin"), True, "管理员登录响应保留 isAdmin")
    admin_login_token = res.json()["token"]
    res = client.get("/api/auth/me", headers=bearer(admin_login_token))
    T.eq(res.status_code, 200, "管理员获取当前用户")
    T.eq(res.json()["user"].get("isAdmin"), True, "/api/auth/me 返回 isAdmin")

    res = client.get("/api/lessons")
    T.eq(res.status_code, 200, "公开课时接口无需登录")
    public = res.json()
    T.check(public.get("course", {}).get("title") == "かな帖日语入门课", "公开课时包含静态课程元信息")
    T.eq(public.get("sources"), {"static": 1, "online": 0}, "初始公开课时仅含 1 节静态课时")
    T.eq(public.get("count"), 1, "初始公开课时数量为 1")
    static_lesson = public["lessons"][0]
    T.eq(static_lesson.get("source"), "static", "静态课时带 source=static")
    T.eq(static_lesson.get("id"), "001-a-row-greetings", "公开课时保留静态课时 id")
    T.check(isinstance(static_lesson.get("blocks"), list) and len(static_lesson["blocks"]) >= 5, "静态课时内容块完整")

    res = client.get("/api/admin/lessons")
    check_error(res, 401, "unauthorized", "未登录访问管理员课时列表")
    res = client.get("/api/admin/lessons", headers=bearer(normal_token))
    check_error(res, 403, "admin_required", "普通用户访问管理员课时列表")
    res = client.post("/api/admin/lessons", headers=bearer(normal_token), json=_sample_lesson_payload())
    check_error(res, 403, "admin_required", "普通用户新增课时被拒绝")
    res = client.put("/api/admin/lessons/abc", headers=bearer(normal_token), json=_sample_lesson_payload())
    check_error(res, 403, "admin_required", "普通用户修改课时被拒绝")
    res = client.delete("/api/admin/lessons/abc", headers=bearer(normal_token))
    check_error(res, 403, "admin_required", "普通用户删除课时被拒绝")
    res = client.get("/api/admin/lessons")
    check_error(res, 401, "unauthorized", "未登录访问管理接口始终为 401")

    res = client.get("/api/admin/lessons", headers=bearer(admin_login_token))
    T.eq(res.status_code, 200, "管理员可读取在线课时列表")
    admin_list = res.json()
    T.eq(admin_list.get("items"), [], "初始在线课时列表为空")
    T.eq(admin_list.get("count"), 0, "初始在线课时计数为 0")
    T.check(any(item.get("id") == "001-a-row-greetings" for item in admin_list.get("static", [])), "管理列表附带静态课时索引")

    invalid_cases = [
        (_sample_lesson_payload(title=""), "缺少标题"),
        (_sample_lesson_payload(date="2026/12/17"), "日期格式错误"),
        (_sample_lesson_payload(tags=[]), "标签为空"),
        (_sample_lesson_payload(blocks=[]), "内容块为空"),
        (_sample_lesson_payload(blocks=[{"id": "b1", "type": "unknown", "title": "x"}]), "未知内容块类型"),
        (
            _sample_lesson_payload(
                blocks=[{"id": "b1", "type": "text", "title": "讲解", "paragraphs": [""]}]
            ),
            "讲解段落为空",
        ),
        (
            _sample_lesson_payload(
                blocks=[
                    {
                        "id": "quiz-1",
                        "type": "quiz",
                        "title": "小测",
                        "questions": [
                            {"id": "q1", "prompt": "a", "options": ["x", "y"], "answer": 0, "explanation": "e"}
                        ],
                    }
                ]
            ),
            "小测少于 3 题",
        ),
        (
            _sample_lesson_payload(
                blocks=[
                    {
                        "id": "quiz-1",
                        "type": "quiz",
                        "title": "小测",
                        "questions": [
                            {"id": "q1", "prompt": "a", "options": ["x", "y"], "answer": 0, "explanation": "e"},
                            {"id": "q1", "prompt": "b", "options": ["x", "y"], "answer": 1, "explanation": "e"},
                            {"id": "q3", "prompt": "c", "options": ["x", "y"], "answer": 0, "explanation": "e"},
                        ],
                    }
                ]
            ),
            "小测题 id 重复",
        ),
        (
            _sample_lesson_payload(
                blocks=[
                    {"id": "dup", "type": "text", "title": "讲解", "paragraphs": ["x"]},
                    {"id": "dup", "type": "text", "title": "讲解 2", "paragraphs": ["y"]},
                ]
            ),
            "内容块 id 重复",
        ),
        (_sample_lesson_payload(published="yes"), "published 非布尔值"),
        (_sample_lesson_payload(order=0), "order 非正数"),
        (_sample_lesson_payload(id="Bad ID"), "显式 id 非法"),
    ]
    for payload, label in invalid_cases:
        res = client.post("/api/admin/lessons", headers=bearer(admin_login_token), json=payload)
        message = check_error(res, 400, "invalid_lesson", "课时校验：" + label)
        T.check(has_cjk(message), "课时校验中文提示：" + label)

    payload = _sample_lesson_payload()
    res = client.post("/api/admin/lessons", headers=bearer(admin_login_token), json=payload)
    T.eq(res.status_code, 201, "管理员新增草稿课时成功")
    created = res.json()["lesson"]
    lesson_id = created["id"]
    T.check(lesson_id.startswith("lesson-") and len(lesson_id) > 8, "未提供 id 时自动生成合法课时 id")
    T.eq(created["source"], "online", "新增课时 source=online")
    T.eq(created["published"], False, "新增课时默认/指定为草稿")
    T.eq(created["order"], 2, "新增课时序号正确")
    T.eq([b["type"] for b in created["blocks"]], ["text", "examples", "vocab", "pitfalls", "quiz"], "五种内容块均保留")
    T.check(created.get("createdAt") and created.get("updatedAt"), "新增课时返回创建与更新时间")

    res = client.post(
        "/api/admin/lessons",
        headers=bearer(admin_login_token),
        json=_sample_lesson_payload(id=lesson_id),
    )
    check_error(res, 409, "lesson_exists", "重复课时 id 被拒绝")
    res = client.post(
        "/api/admin/lessons",
        headers=bearer(admin_login_token),
        json=_sample_lesson_payload(id="001-a-row-greetings"),
    )
    check_error(res, 409, "lesson_exists", "与静态课时 id 冲突被拒绝")

    res = client.get("/api/lessons")
    T.eq(res.json()["sources"], {"static": 1, "online": 0}, "草稿课时不出现在公开列表")
    T.eq(res.json()["count"], 1, "草稿不增加公开课时数量")

    res = client.get("/api/admin/lessons", headers=bearer(admin_login_token))
    T.eq(res.json()["count"], 1, "管理员列表包含草稿课时")
    T.eq(res.json()["items"][0]["id"], lesson_id, "管理员列表返回草稿 id")

    update_payload = _sample_lesson_payload(
        id=lesson_id,
        published=True,
        title="第 2 课：已发布在线课时",
        order=2,
    )
    res = client.put(
        "/api/admin/lessons/%s" % lesson_id,
        headers=bearer(admin_login_token),
        json=update_payload,
    )
    T.eq(res.status_code, 200, "管理员编辑并发布课时成功")
    updated = res.json()["lesson"]
    T.eq(updated["title"], "第 2 课：已发布在线课时", "更新后的标题生效")
    T.eq(updated["published"], True, "更新后课时为已发布状态")
    T.check(updated["updatedAt"], "更新后返回 updatedAt")

    res = client.get("/api/lessons")
    merged = res.json()
    T.eq(merged["count"], 2, "合并公开列表包含静态与在线课时")
    T.eq(merged["sources"], {"static": 1, "online": 1}, "合并来源计数正确")
    T.eq([item["order"] for item in merged["lessons"]], [1, 2], "合并课时按序号排序")
    T.eq([item["source"] for item in merged["lessons"]], ["static", "online"], "合并课时逐项带来源")
    T.eq(merged["lessons"][1]["title"], "第 2 课：已发布在线课时", "公开列表显示在线课时更新内容")
    T.eq(merged["lessons"][1]["blocks"][4]["questions"][1]["answer"], 1, "小测答案索引正确保存")

    res = client.put(
        "/api/admin/lessons/missing-lesson",
        headers=bearer(admin_login_token),
        json=_sample_lesson_payload(id="missing-lesson"),
    )
    check_error(res, 404, "lesson_not_found", "编辑不存在的课时返回 404")
    res = client.put(
        "/api/admin/lessons/%s" % lesson_id,
        headers=bearer(admin_login_token),
        json=_sample_lesson_payload(id="other-id", published=True),
    )
    check_error(res, 400, "invalid_lesson", "请求体 id 与路径不一致被拒绝")

    res = client.delete("/api/admin/lessons/%s" % lesson_id, headers=bearer(normal_token))
    check_error(res, 403, "admin_required", "普通用户删除在线课时被拒绝")
    res = client.delete("/api/admin/lessons/%s" % lesson_id, headers=bearer(admin_login_token))
    T.eq(res.status_code, 200, "管理员删除在线课时成功")
    T.eq(res.json(), {"ok": True}, "删除课时响应正确")
    res = client.delete("/api/admin/lessons/%s" % lesson_id, headers=bearer(admin_login_token))
    check_error(res, 404, "lesson_not_found", "重复删除不存在的课时返回 404")
    res = client.get("/api/lessons")
    T.eq(res.json()["count"], 1, "删除在线课时后公开列表恢复静态课时")
    T.eq(res.json()["sources"], {"static": 1, "online": 0}, "删除后在线来源计数为 0")


def test_friends_classes(client, settings):
    print("\n== 好友、班级与好友/班级排行榜 ==")
    clean_db(settings)
    client.app.state.score_rate_events.clear()

    def make_user(username):
        res = post_register(client, username, "secret123")
        assert res.status_code == 201, (username, res.status_code, res.text)
        data = res.json()
        return data["user"]["id"], data["token"]

    alice_id, alice_token = make_user("class_alice")
    bob_id, bob_token = make_user("class_bob")
    carol_id, carol_token = make_user("class_carol")

    res = client.get("/api/users/search", params={"q": "class"})
    check_error(res, 401, "unauthorized", "未登录搜索用户")
    res = client.get("/api/users/search", params={"q": "class"}, headers=bearer(alice_token))
    T.eq(res.status_code, 200, "登录后可搜索用户")
    items = res.json()["items"]
    T.eq({item["username"] for item in items}, {"class_bob", "class_carol"}, "搜索排除自己并返回匹配用户")
    T.check(all(item["relation"] == "none" for item in items), "初始搜索关系为 none")
    res = client.get("/api/users/search", params={"q": "class_alice"}, headers=bearer(alice_token))
    T.eq(res.json()["count"], 0, "搜索不返回当前用户自己")
    res = client.get("/api/users/search", params={"q": "%"}, headers=bearer(alice_token))
    T.eq(res.json()["count"], 0, "搜索关键词中的通配符按字面处理")
    res = client.get("/api/users/search", params={"q": ""}, headers=bearer(alice_token))
    T.eq(res.json()["count"], 0, "空关键词返回空结果")
    res = client.get("/api/users/search", params={"q": "x" * 40}, headers=bearer(alice_token))
    check_error(res, 400, "invalid_query", "超长搜索关键词被拒绝")

    res = client.post("/api/friends/requests", json={"username": "class_bob"})
    check_error(res, 401, "unauthorized", "未登录发送好友申请")
    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": ""})
    check_error(res, 400, "invalid_input", "好友申请缺少用户名")
    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": "class_alice"})
    check_error(res, 400, "self_friend", "不能添加自己为好友")
    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": "ghost_user"})
    check_error(res, 404, "user_not_found", "向不存在用户发送好友申请")

    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": "class_bob"})
    T.eq(res.status_code, 201, "发送好友申请成功")
    request_data = res.json()
    request_id = request_data["request"]["id"]
    T.eq(request_data["request"]["status"], "pending", "好友申请状态为 pending")
    T.eq(request_data["request"]["to"]["username"], "class_bob", "好友申请返回目标用户名")
    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": "class_bob"})
    check_error(res, 409, "request_pending", "重复发送好友申请被拒绝")
    res = client.post("/api/friends/requests", headers=bearer(bob_token), json={"username": "class_alice"})
    check_error(res, 409, "incoming_pending", "对方已申请时反向申请被提示")

    res = client.get("/api/users/search", params={"q": "class_alice"}, headers=bearer(bob_token))
    T.eq(res.json()["items"][0]["relation"], "pending_in", "收到申请方搜索显示 pending_in")
    res = client.get("/api/users/search", params={"q": "class_bob"}, headers=bearer(alice_token))
    T.eq(res.json()["items"][0]["relation"], "pending_out", "发出申请方搜索显示 pending_out")

    res = client.get("/api/friends/requests", headers=bearer(bob_token))
    T.eq(res.json()["count"], 1, "收到 1 条好友申请")
    received = res.json()["requests"][0]
    T.eq(received["id"], request_id, "好友申请列表返回申请 id")
    T.eq(received["from"]["username"], "class_alice", "好友申请列表返回申请人")
    res = client.get("/api/friends/requests", headers=bearer(alice_token))
    T.eq(res.json()["count"], 0, "发出申请方没有收到的申请")

    res = client.post("/api/friends/requests/%s/accept" % request_id, headers=bearer(carol_token))
    check_error(res, 403, "forbidden", "不能处理别人的好友申请")
    res = client.post("/api/friends/requests/999999/accept", headers=bearer(bob_token))
    check_error(res, 404, "request_not_found", "同意不存在的申请")
    res = client.post("/api/friends/requests/%s/accept" % request_id, headers=bearer(bob_token))
    T.eq(res.status_code, 200, "同意好友申请成功")
    accepted = res.json()
    T.eq(accepted["request"]["status"], "accepted", "同意后状态为 accepted")
    T.eq(accepted["friend"]["username"], "class_alice", "同意后返回好友用户名")
    res = client.post("/api/friends/requests/%s/accept" % request_id, headers=bearer(bob_token))
    check_error(res, 409, "request_processed", "重复处理好友申请被拒绝")
    res = client.post("/api/friends/requests/%s/reject" % request_id, headers=bearer(bob_token))
    check_error(res, 409, "request_processed", "已同意申请不可再拒绝")
    res = client.get("/api/friends/requests", headers=bearer(bob_token))
    T.eq(res.json()["count"], 0, "处理后收到的申请列表清空")

    res = client.get("/api/friends", headers=bearer(alice_token))
    T.eq(res.json()["count"], 1, "alice 好友列表有 1 人")
    T.eq(res.json()["friends"][0]["username"], "class_bob", "alice 好友列表返回 bob")
    T.check(res.json()["friends"][0].get("since"), "好友列表返回成为好友时间")
    res = client.get("/api/friends", headers=bearer(bob_token))
    T.eq(res.json()["friends"][0]["username"], "class_alice", "bob 好友列表返回 alice")
    res = client.get("/api/users/search", params={"q": "class_bob"}, headers=bearer(alice_token))
    T.eq(res.json()["items"][0]["relation"], "friend", "好友搜索关系为 friend")
    res = client.post("/api/friends/requests", headers=bearer(alice_token), json={"username": "class_bob"})
    check_error(res, 409, "already_friends", "已是好友时重复申请被拒绝")

    res = client.post("/api/friends/requests", headers=bearer(carol_token), json={"username": "class_alice"})
    T.eq(res.status_code, 201, "carol 向 alice 发送好友申请")
    reject_id = res.json()["request"]["id"]
    res = client.post("/api/friends/requests/%s/reject" % reject_id, headers=bearer(alice_token))
    T.eq(res.status_code, 200, "拒绝好友申请成功")
    T.eq(res.json(), {"ok": True}, "拒绝好友申请响应正确")
    res = client.get("/api/friends/requests", headers=bearer(alice_token))
    T.eq(res.json()["count"], 0, "拒绝后申请列表清空")
    res = client.post("/api/friends/requests", headers=bearer(carol_token), json={"username": "class_alice"})
    T.eq(res.status_code, 201, "被拒绝后可以重新发送好友申请")

    for token, time_ms in ((alice_token, 3000), (bob_token, 2000), (carol_token, 1000)):
        res = client.post(
            "/api/scores",
            headers=bearer(token),
            json={"mode": "kana2romaji", "timeMs": time_ms, "accuracy": 95, "detail": "social"},
        )
        T.eq(res.status_code, 201, "好友/班级测试提交成绩")

    res = client.get("/api/leaderboard", params={"scope": "friends"})
    check_error(res, 401, "unauthorized", "未登录查看好友榜被拒绝")
    res = client.get("/api/leaderboard", params={"scope": "bad", "mode": "all"})
    check_error(res, 400, "invalid_scope", "非法排行榜范围被拒绝")
    res = client.get("/api/leaderboard", params={"scope": "friends", "mode": "all"}, headers=bearer(alice_token))
    T.eq(res.status_code, 200, "登录后可查看好友榜")
    friends_board = res.json()
    T.eq(friends_board["scope"], "friends", "好友榜返回 scope=friends")
    T.eq([item["username"] for item in friends_board["items"]], ["class_bob", "class_alice"], "好友榜包含自己与好友，取最好成绩排序")
    T.check(all(item["username"] != "class_carol" for item in friends_board["items"]), "好友榜不包含非好友")
    res = client.get(
        "/api/leaderboard",
        params={"scope": "friends", "mode": "kana2romaji"},
        headers=bearer(alice_token),
    )
    T.eq(res.json()["mode"], "kana2romaji", "好友榜支持模式筛选")
    T.eq(res.json()["count"], 2, "好友榜按模式筛选数量正确")
    res = client.get("/api/leaderboard", params={"scope": "friends", "mode": "all"}, headers=bearer(carol_token))
    T.eq([item["username"] for item in res.json()["items"]], ["class_carol"], "无已接受好友时好友榜只含自己")

    res = client.delete("/api/friends/%s" % bob_id)
    check_error(res, 401, "unauthorized", "未登录删除好友被拒绝")
    res = client.delete("/api/friends/%s" % carol_id, headers=bearer(alice_token))
    check_error(res, 404, "friend_not_found", "删除非好友返回 404")
    res = client.delete("/api/friends/%s" % bob_id, headers=bearer(alice_token))
    T.eq(res.status_code, 200, "删除好友成功")
    T.eq(res.json(), {"ok": True}, "删除好友响应正确")
    res = client.delete("/api/friends/%s" % bob_id, headers=bearer(alice_token))
    check_error(res, 404, "friend_not_found", "重复删除好友返回 404")
    T.eq(client.get("/api/friends", headers=bearer(alice_token)).json()["count"], 0, "删除后 alice 好友列表为空")
    T.eq(client.get("/api/friends", headers=bearer(bob_token)).json()["count"], 0, "删除后 bob 好友列表为空")
    res = client.get("/api/leaderboard", params={"scope": "friends", "mode": "all"}, headers=bearer(alice_token))
    T.eq([item["username"] for item in res.json()["items"]], ["class_alice"], "删除好友后好友榜只剩自己")

    res = client.get("/api/classes")
    check_error(res, 401, "unauthorized", "未登录查看我的班级被拒绝")
    res = client.post("/api/classes", json={"name": "班级"})
    check_error(res, 401, "unauthorized", "未登录创建班级被拒绝")
    res = client.post("/api/classes/join", json={"inviteCode": "ABCDEFGH"})
    check_error(res, 401, "unauthorized", "未登录加入班级被拒绝")

    res = client.post("/api/classes", headers=bearer(alice_token), json={"name": ""})
    check_error(res, 400, "invalid_input", "班级名称为空被拒绝")
    res = client.post("/api/classes", headers=bearer(alice_token), json={"name": "班" * 41})
    check_error(res, 400, "invalid_input", "班级名称过长被拒绝")
    res = client.post("/api/classes", headers=bearer(alice_token), json={"name": "一年级A班"})
    T.eq(res.status_code, 201, "创建班级成功")
    alice_class = res.json()["class"]
    class_id = alice_class["id"]
    invite_code = alice_class["inviteCode"]
    T.eq(alice_class["name"], "一年级A班", "班级名称正确")
    T.check(re.match(r"^[A-Z2-9]{8}$", invite_code) is not None, "邀请码为 8 位大写字母数字")
    T.eq(alice_class["owner"]["username"], "class_alice", "班级返回创建者")
    T.eq(alice_class["isOwner"], True, "创建者 isOwner 为 true")
    T.eq(alice_class["memberCount"], 1, "创建后成员数为 1")
    T.check(alice_class.get("createdAt") and alice_class.get("joinedAt"), "班级返回创建与加入时间")
    res = client.post("/api/classes", headers=bearer(bob_token), json={"name": "二年级B班"})
    T.eq(res.status_code, 201, "另一个用户创建班级成功")
    bob_class = res.json()["class"]
    T.check(bob_class["inviteCode"] != invite_code, "不同班级邀请码唯一")

    res = client.get("/api/classes", headers=bearer(alice_token))
    T.eq(res.json()["count"], 1, "alice 的班级列表有 1 个班级")
    T.eq(res.json()["classes"][0]["id"], class_id, "班级列表返回创建的班级")

    res = client.post("/api/classes/join", headers=bearer(bob_token), json={"inviteCode": "ZZZZZZZZ"})
    check_error(res, 404, "class_not_found", "无效邀请码加入班级被拒绝")
    res = client.post("/api/classes/join", headers=bearer(bob_token), json={"inviteCode": ""})
    check_error(res, 400, "invalid_input", "空邀请码被拒绝")
    res = client.post(
        "/api/classes/join", headers=bearer(bob_token), json={"inviteCode": invite_code.lower()}
    )
    T.eq(res.status_code, 200, "有效邀请码可加入班级（大小写不敏感）")
    joined = res.json()
    T.eq(joined["alreadyMember"], False, "首次加入 alreadyMember=false")
    T.eq(joined["class"]["memberCount"], 2, "加入后班级成员数为 2")
    T.eq(joined["class"]["isOwner"], False, "加入者不是班级创建者")
    res = client.post("/api/classes/join", headers=bearer(bob_token), json={"inviteCode": invite_code})
    T.eq(res.status_code, 200, "重复加入班级幂等成功")
    T.eq(res.json()["alreadyMember"], True, "重复加入 alreadyMember=true")
    T.eq(res.json()["class"]["memberCount"], 2, "重复加入成员数不变")
    res = client.get("/api/classes", headers=bearer(bob_token))
    T.eq(res.json()["count"], 2, "bob 的班级列表包含自己创建和加入的班级")

    res = client.get("/api/leaderboard", params={"scope": "class"})
    check_error(res, 401, "unauthorized", "未登录查看班级榜被拒绝")
    res = client.get("/api/leaderboard", params={"scope": "class"}, headers=bearer(alice_token))
    check_error(res, 400, "class_required", "班级榜缺少 classId 被拒绝")
    res = client.get(
        "/api/leaderboard", params={"scope": "class", "classId": "abc"}, headers=bearer(alice_token)
    )
    check_error(res, 400, "invalid_class", "班级榜非法 classId 被拒绝")
    res = client.get(
        "/api/leaderboard", params={"scope": "class", "classId": "999999"}, headers=bearer(alice_token)
    )
    check_error(res, 403, "not_class_member", "非班级成员无法查看不存在的班级榜")
    res = client.get(
        "/api/leaderboard", params={"scope": "class", "classId": str(class_id)}, headers=bearer(carol_token)
    )
    check_error(res, 403, "not_class_member", "非班级成员无法查看班级榜")
    res = client.get(
        "/api/leaderboard",
        params={"scope": "class", "classId": str(class_id), "mode": "all"},
        headers=bearer(bob_token),
    )
    T.eq(res.status_code, 200, "班级成员可查看班级榜")
    class_board = res.json()
    T.eq(class_board["scope"], "class", "班级榜返回 scope=class")
    T.eq(class_board["classId"], class_id, "班级榜返回 classId")
    T.eq(class_board["className"], "一年级A班", "班级榜返回班级名称")
    T.eq([item["username"] for item in class_board["items"]], ["class_bob", "class_alice"], "班级榜包含全部成员且排除非成员")
    res = client.get(
        "/api/leaderboard",
        params={"scope": "class", "classId": str(class_id), "mode": "flash"},
        headers=bearer(alice_token),
    )
    T.eq(res.json()["count"], 0, "班级榜按无成绩模式筛选为空")

    res = client.post("/api/classes/%s/leave" % class_id, headers=bearer(carol_token))
    check_error(res, 404, "not_class_member", "非成员退出班级返回 404")
    res = client.post("/api/classes/%s/leave" % class_id, headers=bearer(bob_token))
    T.eq(res.status_code, 200, "普通成员退出班级成功")
    T.eq(res.json()["dissolved"], False, "普通成员退出不删除班级")
    res = client.get("/api/classes", headers=bearer(bob_token))
    T.check(all(item["id"] != class_id for item in res.json()["classes"]), "退出后班级列表不再包含该班级")
    res = client.get(
        "/api/leaderboard", params={"scope": "class", "classId": str(class_id)}, headers=bearer(bob_token)
    )
    check_error(res, 403, "not_class_member", "退出后无法查看原班级排行榜")
    res = client.post("/api/classes/%s/leave" % class_id, headers=bearer(alice_token))
    T.eq(res.status_code, 200, "创建者退出班级成功")
    T.eq(res.json()["dissolved"], True, "创建者退出即解散班级")
    res = client.post("/api/classes/join", headers=bearer(bob_token), json={"inviteCode": invite_code})
    check_error(res, 404, "class_not_found", "班级解散后邀请码失效")
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM classes WHERE id = %s", (class_id,))
            class_rows = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*) AS n FROM class_members WHERE class_id = %s", (class_id,))
            member_rows = int(cur.fetchone()["n"])
    finally:
        conn.close()
    T.check(class_rows == 0 and member_rows == 0, "解散班级会清理班级与成员记录")


class MockAIHandler(BaseHTTPRequestHandler):
    received = []

    def log_message(self, fmt, *args):
        pass

    def _reply(self, status, body, content_type="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            body = None
        record = {
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "body": body,
            "contentType": self.headers.get("Content-Type"),
        }
        MockAIHandler.received.append(record)
        model = body.get("model") if isinstance(body, dict) else None
        if model == "json-error":
            self._reply(429, json.dumps({"error": {"message": "上游限流，请稍后再试"}}, ensure_ascii=False))
            return
        if model == "text-error":
            self._reply(503, "upstream exploded", "text/plain; charset=utf-8")
            return
        if model == "slow":
            time.sleep(1.2)
        reply = {
            "ok": True,
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "body": body,
        }
        self._reply(200, json.dumps(reply, ensure_ascii=False))


def test_chat_proxy(settings):
    print("\n== /api/chat 代理 ==")
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockAIHandler)
    server.daemon_threads = True
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    chat_settings = replace(
        settings,
        ai_base_url="http://127.0.0.1:%d/v1" % port,
        ai_api_key="server-secret-key",
        ai_timeout=0.5,
    )
    app = create_app(chat_settings)
    client = TestClient(app, raise_server_exceptions=False)
    try:
        MockAIHandler.received.clear()
        res = client.post("/api/chat", json={"model": " m1 ", "messages": [{"role": "user", "content": "你好"}]})
        T.eq(res.status_code, 200, "POST /api/chat 代理成功返回 200")
        data = res.json()
        T.eq(data["path"], "/v1/chat/completions", "默认拼接 /chat/completions 路径")
        T.eq(data["auth"], "Bearer server-secret-key", "未传客户端 Key 时使用服务端 AI_API_KEY")
        T.eq(data["body"]["model"], "m1", "model 去除首尾空白后转发")
        T.eq(data["body"]["messages"], [{"role": "user", "content": "你好"}], "messages 正常转发")
        T.eq(MockAIHandler.received[0]["contentType"], "application/json", "上游请求 Content-Type 正确")

        res = client.post(
            "/api/chat",
            headers={"Authorization": "Bearer client-key"},
            json={
                "model": "m2",
                "messages": [
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "x" * 9000},
                    {"role": "invalid", "content": "drop"},
                    {"role": "assistant", "content": "ok"},
                    {"role": "user", "content": 123},
                    "not-a-dict",
                ],
                "temperature": 9,
                "max_tokens": 99999,
                "extra": "should-not-forward",
            },
        )
        T.eq(res.status_code, 200, "带客户端 Key 与多消息代理成功")
        data = res.json()
        T.eq(data["auth"], "Bearer client-key", "客户端 Authorization 优先于服务端 Key")
        out = data["body"]
        T.eq(len(out["messages"]), 3, "过滤非法消息角色与非对象项")
        T.eq(len(out["messages"][1]["content"]), 8000, "单条消息内容截断为 8000 字符")
        T.eq(out["temperature"], 2.0, "temperature 限制到最大值 2")
        T.eq(out["max_tokens"], 4096, "max_tokens 限制到最大值 4096")
        T.eq("extra" in out, False, "未识别字段不会转发给上游")
        T.eq(data["path"], "/v1/chat/completions", "未传 base 时使用服务端 AI_BASE_URL")

        many = [{"role": "user", "content": "m%d" % i} for i in range(45)]
        res = client.post("/api/chat", json={"model": "m3", "messages": many})
        T.eq(res.status_code, 200, "超过 40 条消息时仍可代理")
        T.eq(len(res.json()["body"]["messages"]), 40, "最多只转发 40 条消息")

        res = client.post(
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:%d/custom" % port, safe=""),
            json={"model": "m4", "messages": [{"role": "user", "content": "hi"}]},
        )
        T.eq(res.status_code, 200, "查询参数 base 可覆盖上游地址")
        T.eq(res.json()["path"], "/custom/chat/completions", "base 查询参数生效并补全路径")

        res = client.post(
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:%d/custom/chat/completions" % port, safe=""),
            json={"model": "m5", "messages": [{"role": "user", "content": "hi"}]},
        )
        T.eq(res.json()["path"], "/custom/chat/completions", "base 已含 /chat/completions 时不重复拼接")

        for payload, label in [
            ({}, "缺少 model"),
            ({"model": "m", "messages": []}, "messages 为空"),
            ({"model": "", "messages": [{"role": "user", "content": "x"}]}, "model 为空白"),
            ({"model": "m"}, "缺少 messages"),
            ({"model": "m", "messages": "x"}, "messages 非数组"),
            ({"model": "m", "messages": [{"role": "tool", "content": "x"}]}, "messages 全部非法"),
        ]:
            res = client.post("/api/chat", json=payload)
            check_error(res, 400, "invalid_request", "chat 参数校验：" + label)
        res = client.post("/api/chat", content=b"")
        check_error(res, 400, "empty_body", "chat 空请求体")
        res = client.post("/api/chat", content=b"{oops", headers={"Content-Type": "application/json"})
        check_error(res, 400, "invalid_json", "chat 非法 JSON")
        res = client.post("/api/chat", json=[1, 2])
        check_error(res, 400, "invalid_request", "chat 非对象请求体")
        res = client.post("/api/chat", content=b'{"x":"' + b"a" * 1_000_001 + b'"}')
        check_error(res, 413, "body_too_large", "chat 请求体过大")

        for method in ("get", "put", "patch", "delete"):
            res = getattr(client, method)("/api/chat")
            T.eq(res.status_code, 405, "chat %s 返回 405" % method.upper())
            T.eq(res.headers.get("allow"), "POST", "chat %s 响应 Allow: POST" % method.upper())
            T.check(has_cjk(error_message(res)[0]), "chat %s 中文错误提示" % method.upper())

        res = client.post("/api/chat?base=ftp%3A%2F%2Fexample.com", json={"model": "m", "messages": [{"role": "user", "content": "x"}]})
        check_error(res, 400, "invalid_upstream", "chat 非法上游协议")
        res = client.post("/api/chat?base=not-a-url", json={"model": "m", "messages": [{"role": "user", "content": "x"}]})
        check_error(res, 400, "invalid_upstream", "chat 上游地址缺少协议")

        res = client.post(
            "/api/chat",
            json={"model": "json-error", "messages": [{"role": "user", "content": "x"}]},
        )
        T.eq(res.status_code, 429, "上游 JSON 错误状态码透传")
        T.check("上游限流" in res.text, "上游 JSON 错误响应体透传")
        res = client.post(
            "/api/chat",
            json={"model": "text-error", "messages": [{"role": "user", "content": "x"}]},
        )
        message = check_error(res, 503, "proxy_error", "上游纯文本错误转为中文 JSON 错误")
        T.check("HTTP 503" in message and "upstream exploded" in message, "上游纯文本错误包含状态与摘要")
        res = client.post(
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:1/v1", safe=""),
            json={"model": "m", "messages": [{"role": "user", "content": "x"}]},
        )
        check_error(res, 502, "proxy_error", "上游无法连接返回 502 中文错误")
        res = client.post(
            "/api/chat",
            json={"model": "slow", "messages": [{"role": "user", "content": "x"}]},
        )
        message = check_error(res, 504, "proxy_error", "上游超时返回 504 中文错误")
        T.check("超时" in message, "超时提示说明原因")
    finally:
        server.shutdown()
        server.server_close()


def test_db_unavailable(settings):
    print("\n== 数据库不可用错误处理 ==")
    bad = replace(settings, db_host="127.0.0.1", db_port=1, db_connect_timeout=1)
    app = create_app(bad)
    client = TestClient(app, raise_server_exceptions=False)
    res = client.get("/api/health")
    message = check_error(res, 503, "database_unavailable", "数据库不可用健康检查")
    T.check("数据库" in message, "数据库错误提示中文说明")
    health = res.json()
    T.eq(health.get("ok"), False, "数据库不可用时健康检查 ok 为 false")
    T.eq(health.get("version"), "1.6.0", "数据库不可用时健康检查仍返回版本")
    T.eq(health.get("database"), "unavailable", "数据库不可用时健康检查 database 状态为 unavailable")
    res = post_register(client, "validname", "secret123")
    check_error(res, 503, "database_unavailable", "数据库不可用注册接口")
    res = client.get("/api/leaderboard")
    check_error(res, 503, "database_unavailable", "数据库不可用排行榜接口")
    res = client.post("/api/chat", json={"model": "m", "messages": [{"role": "user", "content": "x"}]})
    T.check(res.status_code in (400, 502), "chat 在数据库不可用不影响参数校验/代理逻辑")


def test_security_hardening(settings):
    print("\n== 安全防刷：验证码 / 限频 / 登录失败限制 / 密码强度 ==")
    clean_db(settings)
    app_settings = replace(
        settings,
        register_rate_limit=50,
        login_rate_limit=50,
        login_failure_limit=3,
        login_failure_window=300,
        auth_rate_window=60,
    )
    client = TestClient(create_app(app_settings), raise_server_exceptions=False)

    res = client.get("/api/auth/captcha")
    T.eq(res.status_code, 200, "验证码接口免登录返回 200")
    captcha = res.json()
    T.check(
        isinstance(captcha.get("captchaId"), str) and len(captcha["captchaId"]) >= 16,
        "验证码返回高熵 captchaId",
    )
    T.check(
        bool(re.match(r"^\d+\s*[+-]\s*\d+\s*=\s*\?$", captcha.get("question", ""))),
        "验证码返回算术题面",
    )
    T.check(isinstance(captcha.get("expiresAt"), str) and captcha.get("expiresIn", 0) > 0, "验证码返回有效期")
    T.eq(res.headers.get("cache-control"), "no-store", "验证码接口禁止缓存")

    cap_wrong, ans_wrong = solve_captcha(client)
    wrong_answer = str(int(ans_wrong) + 1)
    res = client.post(
        "/api/auth/register",
        json={
            "username": "secuser",
            "password": "secret123",
            "captchaId": cap_wrong["captchaId"],
            "captchaAnswer": wrong_answer,
        },
    )
    check_error(res, 400, "captcha_invalid", "注册验证码错误被拒绝")
    res = client.post(
        "/api/auth/register",
        json={
            "username": "secuser",
            "password": "secret123",
            "captchaId": cap_wrong["captchaId"],
            "captchaAnswer": ans_wrong,
        },
    )
    check_error(res, 400, "captcha_invalid", "验证码错误后立即作废不可复用")
    res = client.post("/api/auth/register", json={"username": "secuser", "password": "secret123"})
    check_error(res, 400, "captcha_invalid", "注册缺少验证码被拒绝")
    res = client.post(
        "/api/auth/register",
        json={"username": "secuser", "password": "secret123", "captchaId": "not-a-real-id", "captchaAnswer": "1"},
    )
    check_error(res, 400, "captcha_invalid", "无效验证码 ID 被拒绝")

    res = post_register(client, "secuser", "secret123")
    T.eq(res.status_code, 201, "携带有效验证码注册成功")
    sec_token = res.json()["token"]
    cap_once, ans_once = solve_captcha(client)
    res = client.post(
        "/api/auth/login",
        json={
            "username": "secuser",
            "password": "secret123",
            "captchaId": cap_once["captchaId"],
            "captchaAnswer": ans_once,
        },
    )
    T.eq(res.status_code, 200, "登录携带有效验证码成功")
    res = client.post(
        "/api/auth/login",
        json={
            "username": "secuser",
            "password": "secret123",
            "captchaId": cap_once["captchaId"],
            "captchaAnswer": ans_once,
        },
    )
    check_error(res, 400, "captcha_invalid", "同一验证码不能重复用于登录")
    res = client.post("/api/auth/login", json={"username": "secuser", "password": "secret123"})
    check_error(res, 400, "captcha_invalid", "登录缺少验证码被拒绝")

    res = post_register(client, "weakuser", "123456")
    message = check_error(res, 400, "invalid_input", "注册拒绝常见弱密码")
    T.check("密码" in message, "弱密码错误提示说明密码要求")
    res = post_register(client, "weakuser2", "aaaaaaa")
    check_error(res, 400, "invalid_input", "注册拒绝重复字符密码")

    # 登录失败次数限制（同用户名 + IP）
    res = post_register(client, "lockuser", "secret123")
    T.eq(res.status_code, 201, "注册登录失败测试用户")
    for attempt in range(3):
        res = post_login(client, "lockuser", "wrongpass")
        check_error(res, 401, "invalid_credentials", "登录失败计数第 %d 次" % (attempt + 1))
    res = post_login(client, "lockuser", "secret123")
    message = check_error(res, 429, "too_many_attempts", "登录失败达上限后即使密码正确也被临时锁定")
    T.check("登录失败" in message and "稍后" in message, "登录锁定提示中文说明原因")
    retry_after = res.headers.get("retry-after", "")
    T.check(retry_after.isdigit() and int(retry_after) > 0, "登录锁定返回 Retry-After")
    res = post_login(client, "lockuser", "secret123", headers={"X-Forwarded-For": "10.3.3.4"})
    T.eq(res.status_code, 200, "其他 IP 不受该用户名锁定影响")

    res = post_register(client, "clearuser", "secret123")
    T.eq(res.status_code, 201, "注册失败计数清零测试用户")
    for attempt in range(2):
        res = post_login(client, "clearuser", "wrongpass")
        check_error(res, 401, "invalid_credentials", "清零测试失败第 %d 次" % (attempt + 1))
    res = post_login(client, "clearuser", "secret123")
    T.eq(res.status_code, 200, "失败未达上限时正确密码登录成功")
    for attempt in range(2):
        res = post_login(client, "clearuser", "wrongpass")
        check_error(res, 401, "invalid_credentials", "登录成功清零后再次失败第 %d 次" % (attempt + 1))
    res = post_login(client, "clearuser", "secret123")
    T.eq(res.status_code, 200, "登录成功后失败计数已清零")

    # 注册 / 登录按 IP 限频（独立小阈值实例）
    rate_settings = replace(settings, register_rate_limit=2, login_rate_limit=2, auth_rate_window=60)
    rate_client = TestClient(create_app(rate_settings), raise_server_exceptions=False)
    ip_headers = {"X-Forwarded-For": "10.7.7.7"}
    for index in range(2):
        res = post_register(rate_client, "rateu%d" % index, headers=ip_headers)
        T.eq(res.status_code, 201, "限频阈值内第 %d 次注册成功" % (index + 1))
    res = post_register(rate_client, "rateu2", headers=ip_headers)
    message = check_error(res, 429, "rate_limited", "注册超过阈值返回 429")
    T.check("频繁" in message and "稍后" in message, "注册限频中文提示")
    T.check(res.headers.get("retry-after", "").isdigit(), "注册限频返回 Retry-After")
    res = post_register(rate_client, "rateu3", headers={"X-Forwarded-For": "10.7.7.8"})
    T.eq(res.status_code, 201, "不同 IP 的注册不受影响")

    login_ip = {"X-Forwarded-For": "10.7.7.9"}
    for index in range(2):
        res = post_login(rate_client, "rateu0", "wrongpass", headers=login_ip)
        check_error(res, 401, "invalid_credentials", "登录限频阈值内第 %d 次请求" % (index + 1))
    res = post_login(rate_client, "rateu0", "secret123", headers=login_ip)
    message = check_error(res, 429, "rate_limited", "登录超过阈值返回 429")
    T.check("频繁" in message and "稍后" in message, "登录限频中文提示")
    T.check(res.headers.get("retry-after", "").isdigit(), "登录限频返回 Retry-After")
    res = post_login(rate_client, "rateu0", "secret123", headers={"X-Forwarded-For": "10.7.7.10"})
    T.eq(res.status_code, 200, "不同 IP 的登录不受影响")

    # CORS 预检允许自定义会话头
    res = client.options(
        "/api/chat",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-kanacho-token,content-type",
        },
    )
    T.eq(res.status_code, 200, "CORS 预检允许 X-Kanacho-Token")
    T.check("x-kanacho-token" in res.headers.get("access-control-allow-headers", "").lower(), "CORS 允许头包含 X-Kanacho-Token")
    res = client.get("/api/auth/me", headers=bearer(sec_token))
    T.eq(res.status_code, 200, "已有会话不受后续限频/锁定测试影响")


def test_admin_users_and_reports(settings):
    print("\n== 管理员用户管理与学习报告 ==")
    clean_db(settings)
    admin_settings = replace(
        settings,
        admin_usernames=("hardadmin",),
        register_rate_limit=50,
        login_rate_limit=50,
        login_failure_limit=50,
        score_rate_limit=50,
    )
    client = TestClient(create_app(admin_settings), raise_server_exceptions=False)

    res = post_register(client, "hardadmin", "secret123")
    T.eq(res.status_code, 201, "注册管理员用户")
    admin_data = res.json()
    admin_token = admin_data["token"]
    admin_id = admin_data["user"]["id"]
    T.eq(admin_data["user"].get("isAdmin"), True, "管理员账号 isAdmin 为 true")

    res = post_register(client, "reportuser", "oldpass123")
    T.eq(res.status_code, 201, "注册普通用户")
    user_data = res.json()
    user_token = user_data["token"]
    user_id = user_data["user"]["id"]

    res = client.get("/api/reports/summary")
    check_error(res, 401, "unauthorized", "未登录无法查看学习报告")
    res = client.get("/api/reports/summary", headers=bearer(user_token))
    T.eq(res.status_code, 200, "无练习记录时报告接口返回 200")
    empty_report = res.json()
    T.eq(empty_report["totals"]["sessions"], 0, "无记录时报告总轮次为 0")
    T.eq(empty_report["days"], [], "无记录时报告每日列表为空")
    T.eq(empty_report["week"]["activeDays"], 0, "无记录时本周学习天数为 0")

    for mode, time_ms, accuracy in [
        ("kana2romaji", 3000, 80),
        ("kana2romaji", 4000, 100),
        ("flash", 2000, 50),
    ]:
        res = client.post(
            "/api/scores",
            headers=bearer(user_token),
            json={"mode": mode, "timeMs": time_ms, "accuracy": accuracy, "detail": "report"},
        )
        T.eq(res.status_code, 201, "提交报告测试成绩 %s" % mode)

    res = client.get("/api/reports/summary", headers=bearer(user_token))
    T.eq(res.status_code, 200, "登录后获取学习报告成功")
    report = res.json()
    T.eq(report.get("ok"), True, "报告接口 ok 为 true")
    T.eq(report["totals"], {"sessions": 3, "timeMs": 9000, "accuracy": 77, "bestAccuracy": 100}, "报告累计统计正确")
    T.eq(report["week"]["sessions"], 3, "报告本周轮次正确")
    T.eq(report["week"]["timeMs"], 9000, "报告本周用时正确")
    T.eq(report["week"]["accuracy"], 77, "报告本周平均正确率正确")
    T.eq(report["week"]["activeDays"], 1, "报告本周学习天数为 1")
    modes = {item["mode"]: item for item in report["byMode"]}
    T.eq(modes.get("kana2romaji", {}).get("sessions"), 2, "按模式统计 kana2romaji 轮次")
    T.eq(modes.get("kana2romaji", {}).get("timeMs"), 7000, "按模式统计 kana2romaji 用时")
    T.eq(modes.get("kana2romaji", {}).get("accuracy"), 90, "按模式统计 kana2romaji 正确率")
    T.eq(modes.get("flash", {}).get("accuracy"), 50, "按模式统计 flash 正确率")
    today = time.strftime("%Y-%m-%d", time.gmtime())
    T.check(any(day.get("date") == today and day.get("sessions") == 3 for day in report["days"]), "报告每日趋势包含今天记录")

    other_token = post_register(client, "noreport", "secret123").json()["token"]
    res = client.get("/api/reports/summary", headers=bearer(other_token))
    T.eq(res.json()["totals"]["sessions"], 0, "报告只统计当前用户自己的记录")

    res = client.get("/api/admin/users")
    check_error(res, 401, "unauthorized", "未登录无法访问管理员用户列表")
    res = client.get("/api/admin/users", headers=bearer(user_token))
    check_error(res, 403, "admin_required", "普通用户无法访问管理员用户列表")
    res = client.get("/api/admin/users", headers=bearer(admin_token))
    T.eq(res.status_code, 200, "管理员获取用户列表成功")
    users_body = res.json()
    T.eq(users_body.get("count"), 3, "管理员用户列表包含全部用户")
    T.check("password" not in json.dumps(users_body).lower() and "hash" not in json.dumps(users_body).lower(), "管理员用户列表不泄露密码哈希")
    by_name = {item["username"]: item for item in users_body["users"]}
    T.eq(by_name["hardadmin"].get("isAdmin"), True, "用户列表标记管理员")
    T.eq(by_name["reportuser"].get("practiceCount"), 3, "用户列表包含练习次数")
    T.check(isinstance(by_name["reportuser"].get("lastPracticeAt"), str), "用户列表包含最近练习时间")
    T.eq(by_name["noreport"].get("practiceCount"), 0, "无练习用户 practiceCount 为 0")
    T.check(all("password" not in item for item in users_body["users"]), "用户列表项不含密码字段")

    res = client.post("/api/admin/users/%d/reset-password" % admin_id, headers=bearer(admin_token), json={})
    check_error(res, 400, "cannot_reset_self", "管理员不能重置自己的密码")
    res = client.post("/api/admin/users/99999999/reset-password", headers=bearer(admin_token), json={})
    check_error(res, 404, "user_not_found", "重置不存在用户返回 404")
    res = client.post("/api/admin/users/%d/reset-password" % user_id, headers=bearer(user_token), json={})
    check_error(res, 403, "admin_required", "普通用户不能重置他人密码")

    res = client.post("/api/admin/users/%d/reset-password" % user_id, headers=bearer(admin_token), json={})
    T.eq(res.status_code, 200, "管理员重置用户密码成功")
    reset_body = res.json()
    temp_password = reset_body.get("temporaryPassword", "")
    T.check(reset_body.get("ok") is True, "重置密码响应 ok")
    T.check(isinstance(temp_password, str) and len(temp_password) >= 10, "重置返回随机临时密码")
    T.check(temp_password != "oldpass123", "临时密码不同于原密码")
    T.check(has_cjk(reset_body.get("message")), "重置密码返回中文提示")
    T.eq(reset_body.get("user", {}).get("username"), "reportuser", "重置响应包含目标用户")
    T.check("password_hash" not in json.dumps(reset_body).lower() and "hash" not in json.dumps(reset_body).lower(), "重置响应不泄露密码哈希")
    validate_password(temp_password)

    res = client.get("/api/auth/me", headers=bearer(user_token))
    check_error(res, 401, "unauthorized", "重置密码后目标用户旧会话失效")
    res = post_login(client, "reportuser", "oldpass123")
    check_error(res, 401, "invalid_credentials", "重置后旧密码不能登录")
    res = post_login(client, "reportuser", temp_password)
    T.eq(res.status_code, 200, "重置后可用临时密码登录")
    temp_token = res.json()["token"]
    res = client.post(
        "/api/auth/change-password",
        headers=bearer(temp_token),
        json={"oldPassword": temp_password, "newPassword": "newpass123"},
    )
    T.eq(res.status_code, 200, "临时密码登录后可修改为正式密码")
    res = post_login(client, "reportuser", "newpass123")
    T.eq(res.status_code, 200, "修改后的正式密码可登录")
    res = client.get("/api/admin/users", headers=bearer(admin_token))
    T.eq(res.json()["count"], 3, "重置密码不影响用户列表完整性")


def test_chat_rate_limit(settings):
    print("\n== /api/chat 按用户限频 ==")
    clean_db(settings)
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockAIHandler)
    server.daemon_threads = True
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app_settings = replace(
        settings,
        ai_base_url="http://127.0.0.1:%d/v1" % port,
        ai_api_key="chat-secret",
        ai_timeout=1.0,
        chat_rate_limit=2,
        chat_rate_window=60,
        register_rate_limit=50,
        login_rate_limit=50,
    )
    client = TestClient(create_app(app_settings), raise_server_exceptions=False)
    payload = {"model": "m", "messages": [{"role": "user", "content": "你好"}]}
    try:
        for index in range(2):
            res = client.post("/api/chat", json=payload)
            T.eq(res.status_code, 200, "匿名 IP 限频内第 %d 次 AI 请求成功" % (index + 1))
        res = client.post("/api/chat", json=payload)
        message = check_error(res, 429, "rate_limited", "匿名 IP 超过阈值返回 429")
        T.check("AI" in message and "频繁" in message and "稍后" in message, "AI 限频中文提示")
        T.check(res.headers.get("retry-after", "").isdigit(), "AI 限频返回 Retry-After")

        res = post_register(client, "chatuser1", "secret123")
        T.eq(res.status_code, 201, "注册 AI 限频测试用户 1")
        token1 = res.json()["token"]
        user_headers = {"X-Kanacho-Token": token1}
        for index in range(2):
            res = client.post("/api/chat", json=payload, headers=user_headers)
            T.eq(res.status_code, 200, "登录用户限频内第 %d 次 AI 请求成功" % (index + 1))
        res = client.post("/api/chat", json=payload, headers=user_headers)
        message = check_error(res, 429, "rate_limited", "登录用户超过阈值返回 429")
        T.check("频繁" in message, "登录用户 AI 限频中文提示")

        res = post_register(client, "chatuser2", "secret123")
        token2 = res.json()["token"]
        res = client.post("/api/chat", json=payload, headers={"X-Kanacho-Token": token2})
        T.eq(res.status_code, 200, "不同登录用户独立限频")

        res = client.post("/api/chat", json=payload, headers={"X-Kanacho-Token": "invalid-token"})
        check_error(res, 429, "rate_limited", "无效登录令牌降级为 IP 限频")
        res = client.post("/api/chat", json=payload, headers={"X-Forwarded-For": "10.4.4.4"})
        T.eq(res.status_code, 200, "不同匿名 IP 独立限频")
    finally:
        server.shutdown()
        server.server_close()


def main():
    print("かな帖 v1.6.0 后端 API 测试（测试库：%s）" % os.environ["DB_NAME"])
    settings = Settings.from_env()
    try:
        init_database(settings)
        conn = db_connect(settings)
        conn.close()
    except Exception as exc:
        if os.environ.get("KANACHO_REQUIRE_DB") == "1":
            print("FAIL: 无法连接测试数据库：%s" % exc)
            sys.exit(1)
        print("SKIP: 无法连接测试数据库（%s）。" % exc)
        print("提示：请配置 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD 并确保 MariaDB/MySQL 已启动。")
        print("纯函数部分仍会执行……")
        test_security_unit()
        print("\n断言总数：%d，失败：%d（数据库集成测试已跳过）" % (T.total, len(T.failed)))
        sys.exit(1 if T.failed else 0)

    app = create_app(
        replace(
            settings,
            register_rate_limit=1000,
            login_rate_limit=1000,
            login_failure_limit=1000,
            chat_rate_limit=1000,
        )
    )
    client = TestClient(app, raise_server_exceptions=False)
    tests = [
        ("安全工具", test_security_unit),
        ("表结构与静态托管", lambda: test_schema_and_static(client, settings)),
        ("账号", lambda: test_auth(client, settings)),
    ]
    auth_state = {}
    try:
        for name, fn in tests:
            print("\n== %s ==" % name)
            try:
                result = fn()
                if isinstance(result, dict):
                    auth_state = result
            except Exception as exc:
                traceback.print_exc()
                T.check(False, "%s 执行异常：%s" % (name, exc))
        try:
            print("\n== 修改密码 / 注销账号 ==")
            test_account_management(client, settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "修改密码 / 注销账号 执行异常：%s" % exc)
        try:
            print("\n== 云同步 ==")
            test_sync(client, settings, auth_state["token_alice"])
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "云同步 执行异常：%s" % exc)
        try:
            print("\n== 成绩与排行榜 ==")
            test_scores_and_leaderboard(client, settings, auth_state["token"])
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "成绩与排行榜 执行异常：%s" % exc)
        try:
            test_admin_lessons(client, settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "在线课时与管理员权限 执行异常：%s" % exc)
        try:
            test_friends_classes(client, settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "好友、班级与好友/班级排行榜 执行异常：%s" % exc)
        try:
            test_chat_proxy(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "AI 代理 执行异常：%s" % exc)
        try:
            test_db_unavailable(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "数据库不可用 执行异常：%s" % exc)
        try:
            test_security_hardening(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "安全防刷 执行异常：%s" % exc)
        try:
            test_admin_users_and_reports(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "管理员用户管理与学习报告 执行异常：%s" % exc)
        try:
            test_chat_rate_limit(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "AI 限频 执行异常：%s" % exc)
    finally:
        try:
            clean_db(settings)
        except Exception:
            pass

    print("\n" + "=" * 64)
    print("断言总数：%d，失败：%d" % (T.total, len(T.failed)))
    if T.failed:
        print("失败项：")
        for item in T.failed:
            print(" - " + item)
        sys.exit(1)
    print("全部后端测试通过。")


if __name__ == "__main__":
    main()
