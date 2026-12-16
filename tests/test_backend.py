#!/usr/bin/env python3
"""かな帖 v1.4.0 后端 API 测试（FastAPI TestClient + 真实 MariaDB/MySQL）。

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


def clean_db(settings):
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in ("practice_records", "sync_data", "sessions", "users"):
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
    init_database(settings)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM sync_data LIKE 'version'")
            version_col = cur.fetchone()
            cur.execute("SELECT version, payload FROM sync_data WHERE user_id = %s", (mig_user_id,))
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
    clean_db(settings)
    statements = schema_statements()
    T.check(len(statements) >= 4, "schema.sql 拆分出建表语句")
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
    finally:
        conn.close()
    T.eq(tables, ["practice_records", "sessions", "sync_data", "users"], "初始化后存在 4 张表")
    T.check(all(str(c).startswith("utf8mb4") for c in collations.values()), "所有表默认排序规则为 utf8mb4")
    T.check(non_utf8 == 0, "除显式 ASCII 编码列外所有文本列均为 utf8mb4")
    T.check(ascii_cols >= 2, "token_hash/mode 使用 ASCII 定长列提升索引效率")

    res = client.get("/api/health")
    T.eq(res.status_code, 200, "健康检查返回 200")
    T.eq(res.json(), {"ok": True, "version": "1.4.0", "database": "ok"}, "健康检查 JSON 正确")
    T.eq(res.headers.get("cache-control"), "no-store", "API 响应禁止缓存")
    T.eq(res.headers.get("x-content-type-options"), "nosniff", "API 响应带 nosniff")

    res = client.get("/")
    T.eq(res.status_code, 200, "根路径返回静态首页")
    T.check("text/html" in res.headers.get("content-type", ""), "首页 Content-Type 为 HTML")
    html = res.text
    T.check("かな帖" in html and "js/app.js" in html and "js/tutor.js" in html and "js/content.js" in html, "首页包含完整前端脚本引用")
    T.eq(res.headers.get("cache-control"), "no-cache", "首页缓存策略为 no-cache")
    T.eq(client.get("/index.html").status_code, 200, "/index.html 返回 200")
    T.eq(client.get("/favicon.svg").status_code, 200, "/favicon.svg 返回 200")
    for asset in ("/css/style.css", "/js/app.js", "/js/data.js", "/js/content.js", "/js/score.js", "/js/live.js", "/js/tutor.js"):
        res = client.get(asset)
        T.eq(res.status_code, 200, "静态资源 %s 返回 200" % asset)
        T.check(len(res.content) > 100, "静态资源 %s 内容非空" % asset)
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

    res = client.post("/api/auth/register", json={"username": "测试用户_01", "password": "secret123"})
    T.eq(res.status_code, 201, "注册成功返回 201")
    reg = res.json()
    token_reg = reg.get("token", "")
    T.check(isinstance(token_reg, str) and len(token_reg) >= 32, "注册返回高熵会话 token")
    T.eq(reg["user"]["username"], "测试用户_01", "注册返回用户名")
    T.check(isinstance(reg["user"].get("id"), int) and reg["user"]["id"] > 0, "注册返回用户 ID")
    T.check(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", reg.get("expiresAt", "")), "注册返回过期时间")
    T.check("password" not in json.dumps(reg).lower() and "hash" not in json.dumps(reg).lower(), "注册响应不泄露密码哈希")

    res = client.post("/api/auth/register", json={"username": "测试用户_01", "password": "other123"})
    check_error(res, 409, "username_taken", "重复用户名注册")
    res = client.post("/api/auth/register", json={"username": " 测试用户_01 ", "password": "other123"})
    check_error(res, 409, "username_taken", "用户名去空白后重复注册")

    res = client.post("/api/auth/register", json={"username": "alice", "password": "secret123"})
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
    res = client.post("/api/auth/login", json={"username": "nobody", "password": "secret123"})
    check_error(res, 401, "invalid_credentials", "登录不存在用户")
    res = client.post("/api/auth/login", json={"username": "测试用户_01", "password": "wrongpass"})
    check_error(res, 401, "invalid_credentials", "登录密码错误")
    res = client.post("/api/auth/login", json={"username": " 测试用户_01 ", "password": "secret123"})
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
    res = client.post("/api/auth/login", json={"username": "测试用户_01", "password": "secret123"})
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

    res = client.post("/api/auth/register", json={"username": "pwduser", "password": "oldpass123"})
    T.eq(res.status_code, 201, "注册修改密码测试用户")
    pwd_uid = res.json()["user"]["id"]
    token_a = res.json()["token"]
    res = client.post("/api/auth/login", json={"username": "pwduser", "password": "oldpass123"})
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
    res = client.post("/api/auth/login", json={"username": "pwduser", "password": "oldpass123"})
    check_error(res, 401, "invalid_credentials", "旧密码不能再登录")
    res = client.post("/api/auth/login", json={"username": "pwduser", "password": "newpass123"})
    T.eq(res.status_code, 200, "新密码可以登录")
    token_new = res.json()["token"]

    res = client.post("/api/auth/register", json={"username": "deluser", "password": "secret123"})
    T.eq(res.status_code, 201, "注册待注销测试用户")
    del_uid = res.json()["user"]["id"]
    del_token_a = res.json()["token"]
    res = client.post("/api/auth/login", json={"username": "deluser", "password": "secret123"})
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
    res = client.post("/api/auth/login", json={"username": "deluser", "password": "secret123"})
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
    res = client.post("/api/auth/login", json={"username": "测试用户_01", "password": "secret123"})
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
        r = client.post("/api/auth/register", json={"username": name, "password": password})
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
    res = client.post("/api/auth/register", json={"username": "validname", "password": "secret123"})
    check_error(res, 503, "database_unavailable", "数据库不可用注册接口")
    res = client.get("/api/leaderboard")
    check_error(res, 503, "database_unavailable", "数据库不可用排行榜接口")
    res = client.post("/api/chat", json={"model": "m", "messages": [{"role": "user", "content": "x"}]})
    T.check(res.status_code in (400, 502), "chat 在数据库不可用不影响参数校验/代理逻辑")


def main():
    print("かな帖 v1.4.0 后端 API 测试（测试库：%s）" % os.environ["DB_NAME"])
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

    app = create_app(settings)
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
            test_chat_proxy(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "AI 代理 执行异常：%s" % exc)
        try:
            test_db_unavailable(settings)
        except Exception as exc:
            traceback.print_exc()
            T.check(False, "数据库不可用 执行异常：%s" % exc)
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
