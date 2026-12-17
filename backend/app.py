"""かな帖 v1.6.0 云端后端（FastAPI + Uvicorn + PyMySQL）。

提供：
- 账号：注册 / 登录 / 登出 / 当前用户 / 修改密码 / 注销账号（PBKDF2 加盐哈希，会话存数据库）
- 云同步：GET / PUT /api/sync（每用户 JSON 快照，带大小上限与版本冲突检测）
- 排行榜：POST /api/scores 提交成绩，GET /api/leaderboard 公开 Top 20（支持全站/好友/班级）
- 好友与班级：搜索用户、好友申请与好友列表、创建/加入/退出班级
- 安全防刷：注册/登录验证码与限频、登录失败锁定、AI 代理按用户/IP 限频
- 管理员用户管理：GET /api/admin/users、POST /api/admin/users/{id}/reset-password
- 学习报告：GET /api/reports/summary 聚合练习记录
- 在线课时：GET /api/lessons 合并静态与在线课时，管理员可维护在线课时
- AI 代理：POST /api/chat（复用原 server.py 协议，API Key 可走服务端环境变量）
- 同进程托管静态站点（仅暴露 index.html、favicon.svg、manifest.webmanifest、sw.js、css/、js/、icons/）

启动：
    python3 backend/app.py
    # 或：python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql
import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.config import Settings
from backend.db import connect as db_connect
from backend.lessons import (
    LessonValidationError,
    encode_json_field,
    lesson_from_row,
    load_static_course,
    merge_lessons,
    normalize_lesson_payload,
    static_lessons,
)
from backend.security import (
    hash_password,
    hash_token,
    new_session_token,
    validate_password,
    validate_username,
    verify_password,
)

APP_VERSION = "1.6.0"
MAX_CHAT_BODY = 1_000_000
MAX_CHAT_MESSAGES = 40
MAX_CHAT_MESSAGE_CHARS = 8_000
MAX_UPSTREAM_RESPONSE = 2_000_000
MAX_UPSTREAM_ERROR_BODY = 65_536
LEADERBOARD_LIMIT = 20
USER_SEARCH_LIMIT = 20
INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
INVITE_CODE_LENGTH = 8
MAX_SCORE_TIME_MS = 86_400_000
MIN_SCORE_TIME_MS = 500
ALLOWED_MODES = (
    "kana2romaji",
    "listening",
    "romaji2kana",
    "dict-kana2romaji",
    "dict-romaji2kana",
    "mix",
    "flash",
    "memory:4x3",
    "memory:5x4",
    "memory:6x4",
    "build",
    "lesson",
    "review",
)
ALLOWED_MODE_SET = set(ALLOWED_MODES)
STATIC_SUBDIRS = ("css", "js", "icons")
STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "favicon.svg": "image/svg+xml",
    "manifest.webmanifest": "application/manifest+json",
    "sw.js": "application/javascript; charset=utf-8",
}
TEMP_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
TEMP_PASSWORD_LENGTH = 10

logger = logging.getLogger("kanacho.backend")


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        code: str = "error",
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code
        self.headers = headers


class CredentialsBody(BaseModel):
    username: str = ""
    password: str = ""
    captchaId: str = ""
    captchaAnswer: str = ""


class ChangePasswordBody(BaseModel):
    oldPassword: str = ""
    newPassword: str = ""


class ScoreBody(BaseModel):
    mode: str = ""
    timeMs: int = 0
    accuracy: int = 0
    detail: str = ""


class FriendRequestBody(BaseModel):
    username: str = ""


class ClassCreateBody(BaseModel):
    name: str = ""


class ClassJoinBody(BaseModel):
    inviteCode: str = ""


class _UpstreamPassThrough(Exception):
    def __init__(self, status_code: int, body: bytes) -> None:
        super().__init__("upstream pass-through")
        self.status_code = status_code
        self.body = body


class _ChatProxyError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def api_error(
    status_code: int,
    message: str,
    code: str = "error",
    headers: Optional[Dict[str, str]] = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "code": code}},
        headers=headers,
    )


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _is_configured_admin(settings: Settings, username: Any) -> bool:
    if not isinstance(username, str) or not username:
        return False
    folded = username.casefold()
    return any(folded == item.casefold() for item in settings.admin_usernames)


def _user_json(row: Dict[str, Any], settings: Optional[Settings] = None) -> Dict[str, Any]:
    username = row["username"]
    is_admin = bool(row.get("is_admin"))
    if settings is not None and _is_configured_admin(settings, username):
        is_admin = True
    return {
        "id": int(row["id"]),
        "username": username,
        "createdAt": iso_utc(row["created_at"]),
        "isAdmin": is_admin,
    }


def _extract_bearer_token(request: Request) -> str:
    auth = (request.headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def require_user(request: Request) -> Dict[str, Any]:
    token = _extract_bearer_token(request)
    if not token:
        raise ApiError(401, "请先登录。", "unauthorized")
    if len(token) > 256:
        raise ApiError(401, "登录已过期或无效，请重新登录。", "unauthorized")
    token_digest = hash_token(token)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT s.id AS session_id, s.expires_at, "
                "u.id AS user_id, u.username, u.created_at, u.is_admin "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > UTC_TIMESTAMP() LIMIT 1",
                (token_digest,),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        raise ApiError(401, "登录已过期或无效，请重新登录。", "unauthorized")
    is_admin = bool(row["is_admin"]) or _is_configured_admin(settings, row["username"])
    return {
        "sessionId": int(row["session_id"]),
        "id": int(row["user_id"]),
        "username": row["username"],
        "createdAt": iso_utc(row["created_at"]),
        "isAdmin": is_admin,
        "tokenDigest": token_digest,
    }


def _create_session(cur: Any, user_id: int, ttl_days: int) -> Tuple[str, datetime]:
    token = new_session_token()
    expires_at = utcnow() + timedelta(days=ttl_days)
    cur.execute(
        "INSERT INTO sessions (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
        (user_id, hash_token(token), expires_at),
    )
    return token, expires_at


def _public_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": user["id"],
        "username": user["username"],
        "createdAt": user["createdAt"],
        "isAdmin": bool(user.get("isAdmin")),
    }


def require_admin(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    if not user.get("isAdmin"):
        raise ApiError(403, "需要管理员权限。", "admin_required")
    return user


# ---------------------------------------------------------------------------
# 安全防刷：验证码、限频、登录失败限制
# ---------------------------------------------------------------------------


def _client_ip(request: Request) -> str:
    real = (request.headers.get("x-real-ip") or "").strip()
    if real:
        return real[:64]
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    client = request.client
    return (client.host if client and client.host else "unknown")[:64]


def _check_rate_limit(
    request: Request,
    bucket: str,
    key: str,
    limit: int,
    window: int,
    message_tpl: str,
    code: str = "rate_limited",
) -> None:
    limit = max(1, int(limit))
    window = max(1, int(window))
    now = time.monotonic()
    state = request.app.state
    full_key = bucket + ":" + key
    with state.rate_lock:
        events = state.rate_events.get(full_key)
        if events is None:
            events = []
            state.rate_events[full_key] = events
        cutoff = now - window
        while events and events[0] <= cutoff:
            events.pop(0)
        if len(events) >= limit:
            retry_after = max(1, int(events[0] + window - now + 0.999))
            raise ApiError(
                429,
                message_tpl % retry_after,
                code,
                {"Retry-After": str(retry_after)},
            )
        events.append(now)
        if len(state.rate_events) > 2000:
            for stale_key in list(state.rate_events.keys()):
                stale = state.rate_events.get(stale_key)
                if stale is None:
                    continue
                while stale and stale[0] <= cutoff:
                    stale.pop(0)
                if not stale and stale_key != full_key:
                    state.rate_events.pop(stale_key, None)


def issue_captcha(request: Request) -> Dict[str, Any]:
    settings = _settings(request)
    state = request.app.state
    now = time.monotonic()
    ttl = max(30, int(settings.captcha_ttl))
    a = secrets.randbelow(8) + 2
    b = secrets.randbelow(8) + 2
    if secrets.randbelow(2) == 0:
        question = "%d + %d = ?" % (a, b)
        answer = str(a + b)
    else:
        if b >= a:
            a, b = b + 1, a
        question = "%d - %d = ?" % (a, b)
        answer = str(a - b)
    captcha_id = secrets.token_urlsafe(18)
    with state.captcha_lock:
        cutoff = now - max(60, ttl * 2)
        for key in [k for k, v in state.captcha_items.items() if v.get("expires", 0) <= now]:
            state.captcha_items.pop(key, None)
        if len(state.captcha_items) > 2000:
            oldest = sorted(
                state.captcha_items, key=lambda k: state.captcha_items[k].get("created", 0)
            )[:500]
            for key in oldest:
                state.captcha_items.pop(key, None)
        state.captcha_items[captcha_id] = {
            "answer": answer,
            "expires": now + ttl,
            "created": now,
        }
    expires_at = utcnow() + timedelta(seconds=ttl)
    return {
        "captchaId": captcha_id,
        "question": question,
        "expiresIn": ttl,
        "expiresAt": iso_utc(expires_at),
    }


def _consume_captcha(request: Request, captcha_id: str, captcha_answer: str) -> None:
    cid = (captcha_id or "").strip()
    answer = (captcha_answer or "").strip()
    if len(cid) > 64 or len(answer) > 16:
        raise ApiError(400, "验证码不正确，请刷新后重试。", "captcha_invalid")
    state = request.app.state
    now = time.monotonic()
    item = None
    with state.captcha_lock:
        if cid:
            item = state.captcha_items.pop(cid, None)
    if not item or item.get("expires", 0) <= now:
        raise ApiError(400, "验证码已失效，请刷新后重试。", "captcha_invalid")
    if not answer or not secrets.compare_digest(str(item.get("answer", "")), answer):
        raise ApiError(400, "验证码不正确，请重新输入。", "captcha_invalid")


def _login_failure_key(request: Request, username: str) -> str:
    return username.casefold() + "|" + _client_ip(request)


def _check_login_failures(request: Request, username: str, settings: Settings) -> None:
    key = _login_failure_key(request, username)
    limit = max(1, int(settings.login_failure_limit))
    window = max(1, int(settings.login_failure_window))
    now = time.monotonic()
    state = request.app.state
    with state.login_fail_lock:
        events = state.login_failures.get(key)
        if events is None:
            return
        cutoff = now - window
        while events and events[0] <= cutoff:
            events.pop(0)
        if not events:
            state.login_failures.pop(key, None)
            return
        if len(events) >= limit:
            retry_after = max(1, int(events[0] + window - now + 0.999))
            raise ApiError(
                429,
                "登录失败次数过多，请稍后再试（%d 秒）。" % retry_after,
                "too_many_attempts",
                {"Retry-After": str(retry_after)},
            )


def _record_login_failure(request: Request, username: str, settings: Settings) -> None:
    key = _login_failure_key(request, username)
    window = max(1, int(settings.login_failure_window))
    now = time.monotonic()
    state = request.app.state
    cutoff = now - window
    with state.login_fail_lock:
        events = state.login_failures.get(key)
        if events is None:
            events = []
            state.login_failures[key] = events
        while events and events[0] <= cutoff:
            events.pop(0)
        events.append(now)
        if len(state.login_failures) > 2000:
            for stale_key in list(state.login_failures.keys()):
                stale = state.login_failures.get(stale_key)
                if stale is None:
                    continue
                while stale and stale[0] <= cutoff:
                    stale.pop(0)
                if not stale:
                    state.login_failures.pop(stale_key, None)


def _clear_login_failures(request: Request, username: str) -> None:
    key = _login_failure_key(request, username)
    state = request.app.state
    with state.login_fail_lock:
        state.login_failures.pop(key, None)


# ---------------------------------------------------------------------------
# 账号
# ---------------------------------------------------------------------------


def register_user(payload: CredentialsBody, request: Request) -> JSONResponse:
    settings = _settings(request)
    _check_rate_limit(
        request,
        "register",
        _client_ip(request),
        settings.register_rate_limit,
        settings.auth_rate_window,
        "注册过于频繁，请稍后再试（%d 秒）。",
    )
    try:
        username = validate_username(payload.username)
        password = validate_password(payload.password)
    except ValueError as exc:
        raise ApiError(400, str(exc), "invalid_input") from exc
    _consume_captcha(request, payload.captchaId, payload.captchaAnswer)

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s LIMIT 1", (username,))
            if cur.fetchone():
                conn.rollback()
                raise ApiError(409, "该用户名已被注册，请换一个。", "username_taken")
            password_hash = hash_password(password)
            is_admin = 1 if _is_configured_admin(settings, username) else 0
            try:
                cur.execute(
                    "INSERT INTO users (username, password_hash, is_admin) VALUES (%s, %s, %s)",
                    (username, password_hash, is_admin),
                )
            except pymysql.err.IntegrityError as exc:
                conn.rollback()
                raise ApiError(409, "该用户名已被注册，请换一个。", "username_taken") from exc
            user_id = int(cur.lastrowid)
            token, expires_at = _create_session(cur, user_id, settings.session_ttl_days)
            cur.execute(
                "SELECT id, username, created_at, is_admin FROM users WHERE id = %s", (user_id,)
            )
            user_row = cur.fetchone()
            user_payload = _user_json(user_row, settings)
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return JSONResponse(
        status_code=201,
        content={
            "token": token,
            "user": user_payload,
            "expiresAt": iso_utc(expires_at),
        },
    )


def login_user(payload: CredentialsBody, request: Request) -> JSONResponse:
    settings = _settings(request)
    _check_rate_limit(
        request,
        "login",
        _client_ip(request),
        settings.login_rate_limit,
        settings.auth_rate_window,
        "登录尝试过于频繁，请稍后再试（%d 秒）。",
    )
    username = (payload.username or "").strip()
    password = payload.password or ""
    if not username or not password:
        raise ApiError(400, "请输入用户名和密码。", "invalid_input")
    if len(username) > 64 or len(password) > 256:
        raise ApiError(401, "用户名或密码错误。", "invalid_credentials")
    _check_login_failures(request, username, settings)
    _consume_captcha(request, payload.captchaId, payload.captchaAnswer)

    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash, created_at, is_admin "
                "FROM users WHERE username = %s LIMIT 1",
                (username,),
            )
            row = cur.fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                conn.rollback()
                _record_login_failure(request, username, settings)
                raise ApiError(401, "用户名或密码错误。", "invalid_credentials")
            _clear_login_failures(request, username)
            if _is_configured_admin(settings, row["username"]) and not row["is_admin"]:
                cur.execute("UPDATE users SET is_admin = 1 WHERE id = %s", (row["id"],))
                row["is_admin"] = 1
            cur.execute(
                "DELETE FROM sessions WHERE user_id = %s AND expires_at <= UTC_TIMESTAMP()",
                (row["id"],),
            )
            token, expires_at = _create_session(cur, int(row["id"]), settings.session_ttl_days)
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return JSONResponse(
        content={
            "token": token,
            "user": _user_json(row, settings),
            "expiresAt": iso_utc(expires_at),
        }
    )


def logout_user(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE id = %s", (user["sessionId"],))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


def current_user(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    return {"user": _public_user(user)}


def change_password(payload: ChangePasswordBody, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    old_password = payload.oldPassword or ""
    if not old_password:
        raise ApiError(400, "请输入当前密码。", "invalid_input")
    if len(old_password) > 256:
        raise ApiError(400, "当前密码不正确。", "invalid_old_password")
    try:
        new_password = validate_password(payload.newPassword or "")
    except ValueError as exc:
        raise ApiError(400, str(exc), "invalid_input") from exc
    if new_password == old_password:
        raise ApiError(400, "新密码不能与当前密码相同。", "password_unchanged")

    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s LIMIT 1", (user["id"],))
            row = cur.fetchone()
            if not row or not verify_password(old_password, row["password_hash"]):
                conn.rollback()
                raise ApiError(400, "当前密码不正确。", "invalid_old_password")
            new_hash = hash_password(new_password)
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (new_hash, user["id"]),
            )
            cur.execute(
                "DELETE FROM sessions WHERE user_id = %s AND id <> %s",
                (user["id"], user["sessionId"]),
            )
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True, "message": "密码已修改，其他设备已退出登录。"}


def delete_account(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM practice_records WHERE user_id = %s", (user["id"],))
            cur.execute("DELETE FROM sync_data WHERE user_id = %s", (user["id"],))
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (user["id"],))
            cur.execute("DELETE FROM users WHERE id = %s", (user["id"],))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


# ---------------------------------------------------------------------------
# 管理员用户管理
# ---------------------------------------------------------------------------


def list_admin_users(request: Request) -> Dict[str, Any]:
    require_admin(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT u.id, u.username, u.created_at, u.is_admin, "
                "COUNT(p.id) AS practice_count, MAX(p.created_at) AS last_practice_at "
                "FROM users u LEFT JOIN practice_records p ON p.user_id = u.id "
                "GROUP BY u.id, u.username, u.created_at, u.is_admin "
                "ORDER BY u.id ASC"
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()
    items = []
    for row in rows:
        item = _user_json(row, settings)
        item["practiceCount"] = int(row.get("practice_count") or 0)
        item["lastPracticeAt"] = iso_utc(row.get("last_practice_at"))
        items.append(item)
    return {"count": len(items), "users": items}


def _generate_temp_password() -> str:
    body = "".join(
        secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(TEMP_PASSWORD_LENGTH)
    )
    return "Kana-" + body


def admin_reset_password(user_id: int, request: Request) -> Dict[str, Any]:
    admin = require_admin(request)
    if user_id <= 0:
        raise ApiError(404, "用户不存在。", "user_not_found")
    if int(user_id) == int(admin["id"]):
        raise ApiError(
            400, "不能在后台重置自己的密码，请使用修改密码功能。", "cannot_reset_self"
        )
    settings = _settings(request)
    temporary_password = _generate_temp_password()
    new_hash = hash_password(temporary_password)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, created_at, is_admin FROM users WHERE id = %s FOR UPDATE",
                (user_id,),
            )
            row = cur.fetchone()
            if not row:
                conn.rollback()
                raise ApiError(404, "用户不存在。", "user_not_found")
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (new_hash, user_id),
            )
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "ok": True,
        "temporaryPassword": temporary_password,
        "user": _user_json(row, settings),
        "message": "已重置该用户密码，请将临时密码告知用户并提醒登录后及时修改。",
    }


# ---------------------------------------------------------------------------
# 学习报告
# ---------------------------------------------------------------------------


def get_report_summary(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    today = utcnow().date()
    start_day = today - timedelta(days=6)
    start_dt = datetime(start_day.year, start_day.month, start_day.day)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS sessions, COALESCE(SUM(time_ms), 0) AS time_ms, "
                "COALESCE(ROUND(AVG(accuracy)), 0) AS accuracy, "
                "COALESCE(MAX(accuracy), 0) AS best_accuracy "
                "FROM practice_records WHERE user_id = %s",
                (user["id"],),
            )
            total_row = cur.fetchone() or {}
            cur.execute(
                "SELECT mode, COUNT(*) AS sessions, COALESCE(SUM(time_ms), 0) AS time_ms, "
                "COALESCE(ROUND(AVG(accuracy)), 0) AS accuracy "
                "FROM practice_records WHERE user_id = %s "
                "GROUP BY mode ORDER BY sessions DESC, mode ASC",
                (user["id"],),
            )
            mode_rows = cur.fetchall() or []
            cur.execute(
                "SELECT DATE(created_at) AS day, COUNT(*) AS sessions, "
                "COALESCE(SUM(time_ms), 0) AS time_ms, "
                "COALESCE(ROUND(AVG(accuracy)), 0) AS accuracy, "
                "COALESCE(SUM(accuracy), 0) AS accuracy_sum "
                "FROM practice_records WHERE user_id = %s AND created_at >= %s "
                "GROUP BY DATE(created_at) ORDER BY day ASC",
                (user["id"], start_dt),
            )
            day_rows = cur.fetchall() or []
    finally:
        conn.close()

    def _date_text(value: Any) -> str:
        if hasattr(value, "strftime"):
            return value.strftime("%Y-%m-%d")
        return str(value or "")[:10]

    days = []
    active_days = 0
    week_sessions = 0
    week_time_ms = 0
    week_accuracy_sum = 0
    for row in day_rows:
        sessions = int(row.get("sessions") or 0)
        if sessions <= 0:
            continue
        active_days += 1
        week_sessions += sessions
        week_time_ms += int(row.get("time_ms") or 0)
        week_accuracy_sum += int(row.get("accuracy_sum") or 0)
        days.append(
            {
                "date": _date_text(row.get("day")),
                "sessions": sessions,
                "timeMs": int(row.get("time_ms") or 0),
                "accuracy": int(row.get("accuracy") or 0),
            }
        )
    week_accuracy = (
        int(round(week_accuracy_sum / week_sessions)) if week_sessions else 0
    )
    by_mode = [
        {
            "mode": row["mode"],
            "sessions": int(row.get("sessions") or 0),
            "timeMs": int(row.get("time_ms") or 0),
            "accuracy": int(row.get("accuracy") or 0),
        }
        for row in mode_rows
    ]
    return {
        "ok": True,
        "generatedAt": iso_utc(utcnow()),
        "totals": {
            "sessions": int(total_row.get("sessions") or 0),
            "timeMs": int(total_row.get("time_ms") or 0),
            "accuracy": int(total_row.get("accuracy") or 0),
            "bestAccuracy": int(total_row.get("best_accuracy") or 0),
        },
        "week": {
            "days": 7,
            "activeDays": active_days,
            "sessions": week_sessions,
            "timeMs": week_time_ms,
            "accuracy": week_accuracy,
        },
        "byMode": by_mode,
        "days": days,
    }


# ---------------------------------------------------------------------------
# 云同步
# ---------------------------------------------------------------------------


def get_sync(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload, payload_bytes, version, updated_at FROM sync_data WHERE user_id = %s LIMIT 1",
                (user["id"],),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return {
            "data": None,
            "updatedAt": None,
            "bytes": 0,
            "version": 0,
            "maxBytes": settings.sync_max_bytes,
        }
    try:
        data = json.loads(row["payload"])
    except (TypeError, ValueError) as exc:
        raise ApiError(500, "云端进度数据损坏，无法读取。", "sync_corrupted") from exc
    return {
        "data": data,
        "updatedAt": iso_utc(row["updated_at"]),
        "bytes": int(row["payload_bytes"] or 0),
        "version": int(row["version"] or 0),
        "maxBytes": settings.sync_max_bytes,
    }


def _save_sync(
    settings: Settings,
    user_id: int,
    encoded: str,
    byte_count: int,
    base_version: Optional[int] = None,
    base_updated_at: Optional[str] = None,
) -> Tuple[str, int]:
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT version, updated_at FROM sync_data WHERE user_id = %s FOR UPDATE",
                (user_id,),
            )
            row = cur.fetchone()
            current_version = int(row["version"] or 0) if row else 0
            current_updated = iso_utc(row["updated_at"]) if row else None
            if row and (
                (base_version is not None and base_version != current_version)
                or (base_updated_at is not None and base_updated_at != current_updated)
            ):
                conn.rollback()
                raise ApiError(
                    409,
                    "云端进度已在其他设备更新，请先恢复云端进度，或确认覆盖后再上传。",
                    "sync_conflict",
                )
            if not row and base_version is not None and base_version != 0:
                conn.rollback()
                raise ApiError(
                    409,
                    "云端还没有保存的进度，版本信息已过期，请刷新后重试。",
                    "sync_conflict",
                )
            next_version = current_version + 1
            cur.execute(
                "INSERT INTO sync_data (user_id, payload, payload_bytes, version, updated_at) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE payload = VALUES(payload), payload_bytes = VALUES(payload_bytes), "
                "version = VALUES(version), updated_at = VALUES(updated_at)",
                (user_id, encoded, byte_count, next_version, now),
            )
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return iso_utc(now), next_version


async def put_sync(request: Request) -> JSONResponse:
    user = require_user(request)
    settings = _settings(request)
    max_bytes = settings.sync_max_bytes
    limit_label = "%d KB" % max(1, (max_bytes + 1023) // 1024)

    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > max_bytes + 8192:
        raise ApiError(413, "同步数据超过大小上限（%s）。" % limit_label, "sync_too_large")

    raw = await request.body()
    if not raw:
        raise ApiError(400, "请求体为空。", "empty_body")
    if len(raw) > max_bytes + 8192:
        raise ApiError(413, "同步数据超过大小上限（%s）。" % limit_label, "sync_too_large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError(400, "请求不是合法的 JSON。", "invalid_json") from exc
    if not isinstance(payload, dict):
        raise ApiError(400, "同步数据格式不正确。", "invalid_sync")
    wrapped = "data" in payload
    data = payload["data"] if wrapped else payload
    if not isinstance(data, dict):
        raise ApiError(400, "同步数据需为 JSON 对象。", "invalid_sync")
    base_version: Optional[int] = None
    base_updated_at: Optional[str] = None
    if wrapped:
        raw_version = payload.get("baseVersion")
        if raw_version is not None:
            if isinstance(raw_version, bool) or not isinstance(raw_version, int) or raw_version < 0:
                raise ApiError(400, "版本号需为非负整数。", "invalid_sync")
            base_version = raw_version
        raw_updated = payload.get("baseUpdatedAt")
        if raw_updated is not None:
            if not isinstance(raw_updated, str) or len(raw_updated) > 64:
                raise ApiError(400, "基准时间格式不正确。", "invalid_sync")
            base_updated_at = raw_updated
    try:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "同步数据包含无法保存的内容。", "invalid_sync") from exc
    byte_count = len(encoded.encode("utf-8"))
    if byte_count > max_bytes:
        raise ApiError(413, "同步数据超过大小上限（%s）。" % limit_label, "sync_too_large")

    updated_at, version = await run_in_threadpool(
        _save_sync,
        settings,
        user["id"],
        encoded,
        byte_count,
        base_version,
        base_updated_at,
    )
    return JSONResponse(
        content={
            "ok": True,
            "updatedAt": updated_at,
            "bytes": byte_count,
            "version": version,
            "maxBytes": max_bytes,
        }
    )


# ---------------------------------------------------------------------------
# 成绩与排行榜
# ---------------------------------------------------------------------------


def _check_score_rate_limit(request: Request, user_id: int, settings: Settings) -> None:
    now = time.monotonic()
    window = max(1, int(settings.score_rate_window))
    limit = max(1, int(settings.score_rate_limit))
    key = str(user_id)
    state = request.app.state
    with state.score_rate_lock:
        events = state.score_rate_events.get(key)
        if events is None:
            events = []
            state.score_rate_events[key] = events
        cutoff = now - window
        while events and events[0] <= cutoff:
            events.pop(0)
        if len(events) >= limit:
            retry_after = max(1, int(events[0] + window - now + 0.999))
            raise ApiError(
                429,
                "成绩提交过于频繁，请 %d 秒后再试。" % retry_after,
                "rate_limited",
                {"Retry-After": str(retry_after)},
            )
        events.append(now)


def submit_score(payload: ScoreBody, request: Request) -> JSONResponse:
    user = require_user(request)
    mode = (payload.mode or "").strip()
    if mode not in ALLOWED_MODE_SET:
        raise ApiError(400, "不支持的模式。", "invalid_mode")
    if isinstance(payload.accuracy, bool) or payload.accuracy < 0 or payload.accuracy > 100:
        raise ApiError(400, "正确率需为 0 到 100 之间的整数。", "invalid_accuracy")
    if (
        isinstance(payload.timeMs, bool)
        or payload.timeMs < 1
        or payload.timeMs > MAX_SCORE_TIME_MS
    ):
        raise ApiError(400, "用时需为 1 到 86400000 之间的整数（毫秒）。", "invalid_time")
    if payload.timeMs < MIN_SCORE_TIME_MS:
        raise ApiError(400, "用时过短，成绩看起来不正常，请完整完成一轮后再提交。", "invalid_time")
    detail = (payload.detail or "").strip()
    if len(detail) > 160:
        detail = detail[:160]
    if "\x00" in detail:
        detail = detail.replace("\x00", "")

    settings = _settings(request)
    _check_score_rate_limit(request, user["id"], settings)
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO practice_records (user_id, mode, time_ms, accuracy, detail, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (user["id"], mode, payload.timeMs, payload.accuracy, detail, now),
            )
            record_id = int(cur.lastrowid)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return JSONResponse(
        status_code=201,
        content={
            "ok": True,
            "record": {
                "id": record_id,
                "mode": mode,
                "timeMs": payload.timeMs,
                "accuracy": payload.accuracy,
                "detail": detail,
                "date": iso_utc(now),
                "username": user["username"],
            },
        },
    )


def _fetch_leaderboard_rows(
    settings: Settings, mode_key: str, allowed_user_ids: Optional[List[int]] = None
) -> List[Dict[str, Any]]:
    if mode_key == "all":
        where = (
            "s.id = (SELECT s2.id FROM practice_records s2 "
            "WHERE s2.user_id = s.user_id "
            "ORDER BY s2.time_ms ASC, s2.accuracy DESC, s2.created_at ASC, s2.id ASC LIMIT 1)"
        )
        params: List[Any] = []
    else:
        where = (
            "s.mode = %s AND s.id = (SELECT s2.id FROM practice_records s2 "
            "WHERE s2.user_id = s.user_id AND s2.mode = %s "
            "ORDER BY s2.time_ms ASC, s2.accuracy DESC, s2.created_at ASC, s2.id ASC LIMIT 1)"
        )
        params = [mode_key, mode_key]
    if allowed_user_ids is not None:
        if not allowed_user_ids:
            return []
        where += " AND s.user_id IN (" + ", ".join(["%s"] * len(allowed_user_ids)) + ")"
        params.extend(allowed_user_ids)
    sql = (
        "SELECT s.id, s.mode, s.time_ms, s.accuracy, s.detail, s.created_at, u.username "
        "FROM practice_records s JOIN users u ON u.id = s.user_id "
        "WHERE " + where + " "
        "ORDER BY s.time_ms ASC, s.accuracy DESC, s.created_at ASC, s.id ASC LIMIT %s"
    )
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params) + (LEADERBOARD_LIMIT,))
            rows = cur.fetchall() or []
    finally:
        conn.close()
    return rows


def get_leaderboard(
    request: Request,
    mode: Optional[str] = None,
    scope: Optional[str] = None,
    class_id: Optional[str] = None,
) -> Dict[str, Any]:
    raw_mode = (mode or "").strip()
    mode_key = "all" if not raw_mode or raw_mode == "all" else raw_mode
    if mode_key != "all" and mode_key not in ALLOWED_MODE_SET:
        raise ApiError(400, "不支持的模式。", "invalid_mode")
    raw_scope = (scope or "").strip().lower() or "global"
    if raw_scope not in ("global", "friends", "class"):
        raise ApiError(400, "不支持的排行榜范围。", "invalid_scope")

    settings = _settings(request)
    user: Optional[Dict[str, Any]] = None
    allowed_ids: Optional[List[int]] = None
    extra: Dict[str, Any] = {}
    if raw_scope in ("friends", "class"):
        user = require_user(request)

    if raw_scope == "friends":
        assert user is not None
        conn = db_connect(settings)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT CASE WHEN requester_id = %s THEN addressee_id ELSE requester_id END AS friend_id "
                    "FROM friendships WHERE status = 'accepted' "
                    "AND (requester_id = %s OR addressee_id = %s)",
                    (user["id"], user["id"], user["id"]),
                )
                friend_ids = [int(row["friend_id"]) for row in cur.fetchall() or []]
        finally:
            conn.close()
        allowed_ids = sorted(set([user["id"]] + friend_ids))
    elif raw_scope == "class":
        assert user is not None
        raw_class_id = (class_id or "").strip()
        if not raw_class_id:
            raise ApiError(400, "请先选择班级。", "class_required")
        if not raw_class_id.isdigit() or len(raw_class_id) > 20 or int(raw_class_id) <= 0:
            raise ApiError(400, "班级参数不正确。", "invalid_class")
        target_class_id = int(raw_class_id)
        conn = db_connect(settings)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT c.id, c.name FROM classes c "
                    "JOIN class_members cm ON cm.class_id = c.id AND cm.user_id = %s "
                    "WHERE c.id = %s LIMIT 1",
                    (user["id"], target_class_id),
                )
                class_row = cur.fetchone()
                if not class_row:
                    raise ApiError(403, "你不在这个班级中，无法查看班级排行榜。", "not_class_member")
                cur.execute(
                    "SELECT user_id FROM class_members WHERE class_id = %s",
                    (target_class_id,),
                )
                member_ids = [int(row["user_id"]) for row in cur.fetchall() or []]
        finally:
            conn.close()
        allowed_ids = sorted(set(member_ids))
        extra["classId"] = target_class_id
        extra["className"] = class_row["name"]

    rows = _fetch_leaderboard_rows(settings, mode_key, allowed_ids)
    items = []
    for index, row in enumerate(rows, start=1):
        items.append(
            {
                "rank": index,
                "username": row["username"],
                "mode": row["mode"],
                "timeMs": int(row["time_ms"]),
                "accuracy": int(row["accuracy"]),
                "detail": row["detail"] or "",
                "date": iso_utc(row["created_at"]),
            }
        )
    result = {
        "scope": raw_scope,
        "mode": mode_key,
        "limit": LEADERBOARD_LIMIT,
        "count": len(items),
        "items": items,
    }
    result.update(extra)
    return result


# ---------------------------------------------------------------------------
# 好友
# ---------------------------------------------------------------------------


def _relation_map(cur: Any, me_id: int, other_ids: List[int]) -> Dict[int, str]:
    if not other_ids:
        return {}
    placeholders = ", ".join(["%s"] * len(other_ids))
    cur.execute(
        "SELECT requester_id, addressee_id, status FROM friendships "
        "WHERE (requester_id = %s AND addressee_id IN (" + placeholders + ")) "
        "OR (addressee_id = %s AND requester_id IN (" + placeholders + "))",
        tuple([me_id] + other_ids + [me_id] + other_ids),
    )
    relations: Dict[int, str] = {}
    for row in cur.fetchall() or []:
        other = (
            int(row["addressee_id"])
            if int(row["requester_id"]) == me_id
            else int(row["requester_id"])
        )
        if row["status"] == "accepted":
            relations[other] = "friend"
        elif int(row["requester_id"]) == me_id:
            relations[other] = "pending_out"
        else:
            relations[other] = "pending_in"
    return relations


def search_users(request: Request, q: Optional[str] = None) -> Dict[str, Any]:
    user = require_user(request)
    keyword = (q or "").strip()
    if len(keyword) > 32:
        raise ApiError(400, "搜索关键词过长。", "invalid_query")
    if not keyword:
        return {"query": "", "count": 0, "items": []}
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, created_at FROM users "
                "WHERE id <> %s AND INSTR(username, %s) > 0 "
                "ORDER BY (username = %s) DESC, CHAR_LENGTH(username) ASC, username ASC LIMIT %s",
                (user["id"], keyword, keyword, USER_SEARCH_LIMIT),
            )
            rows = cur.fetchall() or []
            relations = _relation_map(cur, user["id"], [int(row["id"]) for row in rows])
    finally:
        conn.close()
    items = [
        {
            "id": int(row["id"]),
            "username": row["username"],
            "createdAt": iso_utc(row["created_at"]),
            "relation": relations.get(int(row["id"]), "none"),
        }
        for row in rows
    ]
    return {"query": keyword, "count": len(items), "items": items}


def send_friend_request(payload: FriendRequestBody, request: Request) -> JSONResponse:
    user = require_user(request)
    target_name = (payload.username or "").strip()
    if not target_name:
        raise ApiError(400, "请输入要添加的用户名。", "invalid_input")
    if len(target_name) > 64:
        raise ApiError(400, "用户名格式不正确。", "invalid_input")
    settings = _settings(request)
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username FROM users WHERE username = %s LIMIT 1", (target_name,)
            )
            target = cur.fetchone()
            if not target:
                conn.rollback()
                raise ApiError(404, "找不到该用户。", "user_not_found")
            target_id = int(target["id"])
            if target_id == user["id"]:
                conn.rollback()
                raise ApiError(400, "不能添加自己为好友。", "self_friend")
            cur.execute(
                "SELECT id FROM users WHERE id IN (%s, %s) ORDER BY id FOR UPDATE",
                (user["id"], target_id),
            )
            cur.fetchall()
            cur.execute(
                "SELECT id, requester_id, addressee_id, status FROM friendships "
                "WHERE (requester_id = %s AND addressee_id = %s) "
                "OR (requester_id = %s AND addressee_id = %s) LIMIT 1 FOR UPDATE",
                (user["id"], target_id, target_id, user["id"]),
            )
            existing = cur.fetchone()
            if existing:
                conn.rollback()
                if existing["status"] == "accepted":
                    raise ApiError(409, "你们已经是好友了。", "already_friends")
                if int(existing["requester_id"]) == user["id"]:
                    raise ApiError(409, "已发送过好友申请，请等待对方处理。", "request_pending")
                raise ApiError(
                    409, "对方已向你发送好友申请，请在收到的申请中处理。", "incoming_pending"
                )
            cur.execute(
                "INSERT INTO friendships (requester_id, addressee_id, status, created_at, updated_at) "
                "VALUES (%s, %s, 'pending', %s, %s)",
                (user["id"], target_id, now, now),
            )
            request_id = int(cur.lastrowid)
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return JSONResponse(
        status_code=201,
        content={
            "ok": True,
            "request": {
                "id": request_id,
                "status": "pending",
                "to": {"id": target_id, "username": target["username"]},
                "createdAt": iso_utc(now),
            },
        },
    )


def list_friend_requests(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT f.id, f.created_at, u.id AS user_id, u.username, u.created_at AS user_created_at "
                "FROM friendships f JOIN users u ON u.id = f.requester_id "
                "WHERE f.addressee_id = %s AND f.status = 'pending' "
                "ORDER BY f.created_at DESC, f.id DESC",
                (user["id"],),
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()
    items = [
        {
            "id": int(row["id"]),
            "from": {
                "id": int(row["user_id"]),
                "username": row["username"],
                "createdAt": iso_utc(row["user_created_at"]),
            },
            "createdAt": iso_utc(row["created_at"]),
        }
        for row in rows
    ]
    return {"count": len(items), "requests": items}


def accept_friend_request(request_id: int, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, requester_id, addressee_id, status FROM friendships WHERE id = %s FOR UPDATE",
                (request_id,),
            )
            row = cur.fetchone()
            if not row:
                conn.rollback()
                raise ApiError(404, "好友申请不存在。", "request_not_found")
            if int(row["addressee_id"]) != user["id"]:
                conn.rollback()
                raise ApiError(403, "只能处理发给自己的好友申请。", "forbidden")
            if row["status"] != "pending":
                conn.rollback()
                raise ApiError(409, "该好友申请已经处理过了。", "request_processed")
            cur.execute(
                "UPDATE friendships SET status = 'accepted', accepted_at = %s, updated_at = %s WHERE id = %s",
                (now, now, request_id),
            )
            cur.execute("SELECT id, username FROM users WHERE id = %s", (row["requester_id"],))
            friend_row = cur.fetchone()
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "ok": True,
        "request": {"id": request_id, "status": "accepted", "acceptedAt": iso_utc(now)},
        "friend": {
            "id": int(friend_row["id"]),
            "username": friend_row["username"],
            "since": iso_utc(now),
        },
    }


def reject_friend_request(request_id: int, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, addressee_id, status FROM friendships WHERE id = %s FOR UPDATE",
                (request_id,),
            )
            row = cur.fetchone()
            if not row:
                conn.rollback()
                raise ApiError(404, "好友申请不存在。", "request_not_found")
            if int(row["addressee_id"]) != user["id"]:
                conn.rollback()
                raise ApiError(403, "只能处理发给自己的好友申请。", "forbidden")
            if row["status"] != "pending":
                conn.rollback()
                raise ApiError(409, "该好友申请已经处理过了。", "request_processed")
            cur.execute("DELETE FROM friendships WHERE id = %s", (request_id,))
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


def list_friends(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT f.id AS friendship_id, f.accepted_at, f.updated_at, "
                "CASE WHEN f.requester_id = %s THEN f.addressee_id ELSE f.requester_id END AS friend_id, "
                "u.username, u.created_at "
                "FROM friendships f "
                "JOIN users u ON u.id = CASE WHEN f.requester_id = %s THEN f.addressee_id ELSE f.requester_id END "
                "WHERE f.status = 'accepted' AND (f.requester_id = %s OR f.addressee_id = %s) "
                "ORDER BY u.username ASC, f.id ASC",
                (user["id"], user["id"], user["id"], user["id"]),
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()
    items = [
        {
            "id": int(row["friend_id"]),
            "username": row["username"],
            "since": iso_utc(row["accepted_at"] or row["updated_at"]),
            "friendshipId": int(row["friendship_id"]),
        }
        for row in rows
    ]
    return {"count": len(items), "friends": items}


def delete_friend(friend_id: int, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM friendships WHERE status = 'accepted' AND "
                "((requester_id = %s AND addressee_id = %s) OR (requester_id = %s AND addressee_id = %s))",
                (user["id"], friend_id, friend_id, user["id"]),
            )
            removed = int(cur.rowcount or 0)
        if removed <= 0:
            conn.rollback()
            raise ApiError(404, "好友关系不存在。", "friend_not_found")
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


# ---------------------------------------------------------------------------
# 班级
# ---------------------------------------------------------------------------


def _class_json(row: Dict[str, Any], me_id: int) -> Dict[str, Any]:
    joined_at = row.get("joined_at")
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "inviteCode": row["invite_code"],
        "owner": {"id": int(row["owner_id"]), "username": row["owner_username"]},
        "isOwner": int(row["owner_id"]) == me_id,
        "memberCount": int(row.get("member_count") or 0),
        "createdAt": iso_utc(row["created_at"]),
        "joinedAt": iso_utc(joined_at) if joined_at else None,
    }


def _fetch_class_for_user(cur: Any, class_id: int, user_id: int) -> Optional[Dict[str, Any]]:
    cur.execute(
        "SELECT c.id, c.name, c.invite_code, c.owner_id, c.created_at, cm.joined_at, "
        "owner.username AS owner_username, "
        "(SELECT COUNT(*) FROM class_members cm2 WHERE cm2.class_id = c.id) AS member_count "
        "FROM classes c JOIN users owner ON owner.id = c.owner_id "
        "LEFT JOIN class_members cm ON cm.class_id = c.id AND cm.user_id = %s "
        "WHERE c.id = %s LIMIT 1",
        (user_id, class_id),
    )
    return cur.fetchone()


def list_classes(request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.id FROM class_members cm JOIN classes c ON c.id = cm.class_id "
                "WHERE cm.user_id = %s ORDER BY cm.joined_at DESC, c.id DESC",
                (user["id"],),
            )
            ids = [int(row["id"]) for row in cur.fetchall() or []]
            classes = []
            for class_id in ids:
                row = _fetch_class_for_user(cur, class_id, user["id"])
                if row:
                    classes.append(_class_json(row, user["id"]))
    finally:
        conn.close()
    return {"count": len(classes), "classes": classes}


def create_class(payload: ClassCreateBody, request: Request) -> JSONResponse:
    user = require_user(request)
    name = (payload.name or "").replace("\x00", "").strip()
    if len(name) < 1 or len(name) > 40:
        raise ApiError(400, "班级名称需为 1 到 40 个字符。", "invalid_input")
    settings = _settings(request)
    now = utcnow()
    conn = db_connect(settings)
    try:
        class_id = None
        invite_code = ""
        with conn.cursor() as cur:
            for _ in range(10):
                invite_code = "".join(
                    secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_CODE_LENGTH)
                )
                try:
                    cur.execute(
                        "INSERT INTO classes (name, invite_code, owner_id, created_at, updated_at) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (name, invite_code, user["id"], now, now),
                    )
                    class_id = int(cur.lastrowid)
                    break
                except pymysql.err.IntegrityError:
                    conn.rollback()
            if class_id is None:
                raise ApiError(500, "邀请码生成失败，请重试。", "invite_code_failed")
            cur.execute(
                "INSERT INTO class_members (class_id, user_id, joined_at) VALUES (%s, %s, %s)",
                (class_id, user["id"], now),
            )
            row = _fetch_class_for_user(cur, class_id, user["id"])
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return JSONResponse(status_code=201, content={"ok": True, "class": _class_json(row, user["id"])})


def join_class(payload: ClassJoinBody, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    code = (payload.inviteCode or "").strip().upper()
    if not code or len(code) > 16:
        raise ApiError(400, "请输入班级邀请码。", "invalid_input")
    settings = _settings(request)
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name FROM classes WHERE invite_code = %s LIMIT 1", (code,)
            )
            class_row = cur.fetchone()
            if not class_row:
                conn.rollback()
                raise ApiError(404, "邀请码无效，请检查后重试。", "class_not_found")
            class_id = int(class_row["id"])
            cur.execute(
                "INSERT IGNORE INTO class_members (class_id, user_id, joined_at) VALUES (%s, %s, %s)",
                (class_id, user["id"], now),
            )
            already_member = int(cur.rowcount or 0) == 0
            row = _fetch_class_for_user(cur, class_id, user["id"])
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "ok": True,
        "alreadyMember": already_member,
        "class": _class_json(row, user["id"]),
    }


def leave_class(class_id: int, request: Request) -> Dict[str, Any]:
    user = require_user(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, owner_id, name FROM classes WHERE id = %s FOR UPDATE", (class_id,)
            )
            class_row = cur.fetchone()
            if not class_row:
                conn.rollback()
                raise ApiError(404, "班级不存在。", "class_not_found")
            cur.execute(
                "SELECT user_id FROM class_members WHERE class_id = %s AND user_id = %s FOR UPDATE",
                (class_id, user["id"]),
            )
            if not cur.fetchone():
                conn.rollback()
                raise ApiError(404, "你不在这个班级中。", "not_class_member")
            dissolved = int(class_row["owner_id"]) == user["id"]
            if dissolved:
                cur.execute("DELETE FROM classes WHERE id = %s", (class_id,))
            else:
                cur.execute(
                    "DELETE FROM class_members WHERE class_id = %s AND user_id = %s",
                    (class_id, user["id"]),
                )
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True, "dissolved": dissolved, "classId": class_id}


# ---------------------------------------------------------------------------
# 在线课时
# ---------------------------------------------------------------------------


def _static_ids(settings: Settings) -> set:
    return {item["id"] for item in static_lessons(load_static_course(settings.static_dir))}


def list_public_lessons(request: Request) -> Dict[str, Any]:
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, sort_order, title, lesson_date, tags, summary, blocks, published, "
                "created_at, updated_at FROM lessons WHERE published = 1"
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()
    static_course = load_static_course(settings.static_dir)
    meta, lessons, sources = merge_lessons(static_course, rows)
    return {
        "course": meta,
        "count": len(lessons),
        "sources": sources,
        "lessons": lessons,
    }


def list_admin_lessons(request: Request) -> Dict[str, Any]:
    require_admin(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, sort_order, title, lesson_date, tags, summary, blocks, published, "
                "created_at, updated_at FROM lessons ORDER BY sort_order ASC, id ASC"
            )
            rows = cur.fetchall() or []
    finally:
        conn.close()
    items = [lesson_from_row(row, "online") for row in rows]
    static_items = [
        {
            "id": item["id"],
            "order": item["order"],
            "title": item["title"],
            "date": item["date"],
            "source": "static",
            "published": True,
        }
        for item in static_lessons(load_static_course(settings.static_dir))
    ]
    return {"count": len(items), "items": items, "static": static_items}


def _lesson_row_by_id(settings: Settings, lesson_id: str) -> Optional[Dict[str, Any]]:
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, sort_order, title, lesson_date, tags, summary, blocks, published, "
                "created_at, updated_at FROM lessons WHERE id = %s LIMIT 1",
                (lesson_id,),
            )
            return cur.fetchone()
    finally:
        conn.close()


def create_admin_lesson(payload: Dict[str, Any], request: Request) -> JSONResponse:
    require_admin(request)
    settings = _settings(request)
    if not isinstance(payload, dict):
        raise ApiError(400, "课时数据需为 JSON 对象。", "invalid_lesson")
    raw_id = payload.get("id")
    if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
        static_ids = _static_ids(settings)
        lesson_id = ""
        for _ in range(10):
            candidate = "lesson-" + secrets.token_hex(4)
            if candidate in static_ids or _lesson_row_by_id(settings, candidate):
                continue
            lesson_id = candidate
            break
        if not lesson_id:
            raise ApiError(500, "课时 ID 生成失败，请重试。", "lesson_id_failed")
        try:
            lesson = normalize_lesson_payload(payload, lesson_id=lesson_id)
        except LessonValidationError as exc:
            raise ApiError(400, str(exc), "invalid_lesson") from exc
    else:
        try:
            lesson = normalize_lesson_payload(payload)
        except LessonValidationError as exc:
            raise ApiError(400, str(exc), "invalid_lesson") from exc
        lesson_id = lesson["id"]

    if lesson_id in _static_ids(settings):
        raise ApiError(409, "该课时 ID 与静态课时冲突，请更换一个。", "lesson_exists")
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM lessons WHERE id = %s LIMIT 1", (lesson_id,))
            if cur.fetchone():
                conn.rollback()
                raise ApiError(409, "课时 ID 已存在，请更换一个。", "lesson_exists")
            try:
                cur.execute(
                    "INSERT INTO lessons (id, sort_order, title, lesson_date, tags, summary, blocks, "
                    "published, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        lesson_id,
                        lesson["order"],
                        lesson["title"],
                        lesson["date"],
                        encode_json_field(lesson["tags"]),
                        lesson["summary"],
                        encode_json_field(lesson["blocks"]),
                        1 if lesson["published"] else 0,
                        now,
                        now,
                    ),
                )
            except pymysql.err.IntegrityError as exc:
                conn.rollback()
                raise ApiError(409, "课时 ID 已存在，请更换一个。", "lesson_exists") from exc
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    row = _lesson_row_by_id(settings, lesson_id)
    return JSONResponse(
        status_code=201,
        content={"ok": True, "lesson": lesson_from_row(row, "online")},
    )


def update_admin_lesson(
    lesson_id: str, payload: Dict[str, Any], request: Request
) -> Dict[str, Any]:
    require_admin(request)
    settings = _settings(request)
    if not isinstance(payload, dict):
        raise ApiError(400, "课时数据需为 JSON 对象。", "invalid_lesson")
    try:
        lesson = normalize_lesson_payload(payload, lesson_id=lesson_id)
    except LessonValidationError as exc:
        raise ApiError(400, str(exc), "invalid_lesson") from exc
    existing = _lesson_row_by_id(settings, lesson_id)
    if not existing:
        raise ApiError(404, "课时不存在。", "lesson_not_found")
    now = utcnow()
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE lessons SET sort_order = %s, title = %s, lesson_date = %s, tags = %s, "
                "summary = %s, blocks = %s, published = %s, updated_at = %s WHERE id = %s",
                (
                    lesson["order"],
                    lesson["title"],
                    lesson["date"],
                    encode_json_field(lesson["tags"]),
                    lesson["summary"],
                    encode_json_field(lesson["blocks"]),
                    1 if lesson["published"] else 0,
                    now,
                    lesson_id,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    row = _lesson_row_by_id(settings, lesson_id)
    return {"ok": True, "lesson": lesson_from_row(row, "online")}


def delete_admin_lesson(lesson_id: str, request: Request) -> Dict[str, Any]:
    require_admin(request)
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM lessons WHERE id = %s", (lesson_id,))
            removed = int(cur.rowcount or 0)
        if removed <= 0:
            conn.rollback()
            raise ApiError(404, "课时不存在。", "lesson_not_found")
        conn.commit()
    except ApiError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


# ---------------------------------------------------------------------------
# AI 代理 /api/chat（兼容原 server.py 协议）
# ---------------------------------------------------------------------------


def _perform_upstream_request(
    target: str,
    out_payload: Dict[str, Any],
    api_key: str,
    timeout: float,
) -> Tuple[int, bytes, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "kanacho-local-proxy/1.3",
    }
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(
        target,
        data=json.dumps(out_payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_UPSTREAM_RESPONSE)
            content_type = response.headers.get("Content-Type") or "application/json"
            if "json" not in content_type.lower():
                content_type = "application/json"
            return int(response.status), body, content_type
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(MAX_UPSTREAM_ERROR_BODY)
        except Exception:
            body = b""
        text = body.decode("utf-8", "replace").strip()
        parsed_error = None
        try:
            parsed_error = json.loads(text) if text else None
        except Exception:
            parsed_error = None
        if isinstance(parsed_error, dict):
            raise _UpstreamPassThrough(int(exc.code), body) from exc
        message = "上游模型服务返回 HTTP %d" % exc.code
        if text and not text.startswith("<"):
            message += "：" + text[:200]
        raise _ChatProxyError(int(exc.code), message) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise _ChatProxyError(
            504, "代理请求上游超时（超过 %s 秒）。" % timeout
        ) from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise _ChatProxyError(
                504, "代理请求上游超时（超过 %s 秒）。" % timeout
            ) from exc
        raise _ChatProxyError(502, "无法连接上游模型服务：%s" % reason) from exc
    except Exception as exc:  # noqa: BLE001
        raise _ChatProxyError(502, "代理请求失败：%s" % exc) from exc


def _chat_user_from_request(request: Request) -> Optional[Dict[str, Any]]:
    token = (request.headers.get("x-kanacho-token") or "").strip()
    if not token or len(token) > 256:
        return None
    settings = _settings(request)
    try:
        conn = db_connect(settings)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT s.user_id, u.username FROM sessions s "
                    "JOIN users u ON u.id = s.user_id "
                    "WHERE s.token_hash = %s AND s.expires_at > UTC_TIMESTAMP() LIMIT 1",
                    (hash_token(token),),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return row
    except Exception as exc:  # noqa: BLE001 - 登录态校验失败时降级为匿名限频
        logger.warning("chat 登录态校验失败，按匿名限频处理：%s", exc)
        return None


async def chat_proxy(request: Request, base: Optional[str] = None) -> Response:
    settings = _settings(request)
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_CHAT_BODY:
        raise ApiError(413, "请求体过大。", "body_too_large")
    raw = await request.body()
    if not raw:
        raise ApiError(400, "请求体为空。", "empty_body")
    if len(raw) > MAX_CHAT_BODY:
        raise ApiError(413, "请求体过大。", "body_too_large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ApiError(400, "请求不是合法的 JSON。", "invalid_json") from exc
    if not isinstance(payload, dict):
        raise ApiError(400, "请求格式不正确。", "invalid_request")
    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ApiError(400, "请求缺少 model 字段。", "invalid_request")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ApiError(400, "请求缺少 messages 字段。", "invalid_request")

    clean_messages = []
    for item in messages[:MAX_CHAT_MESSAGES]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("system", "user", "assistant") or not isinstance(content, str):
            continue
        clean_messages.append({"role": role, "content": content[:MAX_CHAT_MESSAGE_CHARS]})
    if not clean_messages:
        raise ApiError(400, "messages 内容格式不正确。", "invalid_request")

    upstream = (base or settings.ai_base_url or "").strip()
    if not re.match(r"^https?://", upstream, re.I):
        raise ApiError(
            400,
            "上游地址无效：需要以 http 或 https 开头。",
            "invalid_upstream",
        )
    target = upstream.rstrip("/")
    if not target.lower().endswith("/chat/completions"):
        target += "/chat/completions"

    out_payload: Dict[str, Any] = {
        "model": model.strip(),
        "messages": clean_messages,
    }
    temperature = payload.get("temperature")
    if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
        out_payload["temperature"] = max(0.0, min(2.0, float(temperature)))
    max_tokens = payload.get("max_tokens")
    if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0:
        out_payload["max_tokens"] = min(max_tokens, 4096)

    chat_user = await run_in_threadpool(_chat_user_from_request, request)
    chat_rate_key = (
        "user:%d" % int(chat_user["user_id"])
        if chat_user
        else "ip:" + _client_ip(request)
    )
    _check_rate_limit(
        request,
        "chat",
        chat_rate_key,
        settings.chat_rate_limit,
        settings.chat_rate_window,
        "AI 请求过于频繁，请稍后再试（%d 秒）。",
    )

    auth = (request.headers.get("authorization") or "").strip()
    api_key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not api_key:
        api_key = settings.ai_api_key or ""

    try:
        status, body, content_type = await run_in_threadpool(
            _perform_upstream_request,
            target,
            out_payload,
            api_key,
            settings.ai_timeout,
        )
    except _UpstreamPassThrough as exc:
        return Response(
            content=exc.body,
            status_code=exc.status_code,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
    except _ChatProxyError as exc:
        raise ApiError(exc.status_code, exc.message, "proxy_error") from exc
    return Response(
        content=body,
        status_code=status,
        headers={"Content-Type": content_type},
    )


# ---------------------------------------------------------------------------
# 应用工厂
# ---------------------------------------------------------------------------


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    static_dir = Path(settings.static_dir)
    if not (static_dir / "index.html").is_file():
        raise RuntimeError("静态目录缺少 index.html：%s" % static_dir)

    app = FastAPI(
        title="かな帖 API",
        version=APP_VERSION,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.score_rate_lock = threading.Lock()
    app.state.score_rate_events = {}
    app.state.rate_lock = threading.Lock()
    app.state.rate_events = {}
    app.state.captcha_lock = threading.Lock()
    app.state.captcha_items = {}
    app.state.login_fail_lock = threading.Lock()
    app.state.login_failures = {}

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Kanacho-Token"],
            max_age=600,
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return api_error(exc.status_code, exc.message, exc.code, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return api_error(422, "请求参数格式不正确，请检查后重试。", "validation_error")

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        messages = {
            404: "接口不存在。",
            405: "请求方法不被允许。",
        }
        message = messages.get(exc.status_code)
        if message is None:
            detail = exc.detail if isinstance(exc.detail, str) and exc.detail else ""
            if detail and not detail.isascii():
                message = detail
            else:
                message = "请求失败（HTTP %d）。" % exc.status_code
        return api_error(exc.status_code, message, "http_error", getattr(exc, "headers", None))

    @app.exception_handler(pymysql.err.MySQLError)
    async def handle_db_error(request: Request, exc: pymysql.err.MySQLError) -> JSONResponse:
        logger.exception("数据库操作失败：%s", exc)
        return api_error(
            503,
            "数据库暂时不可用，请检查数据库配置或稍后重试。",
            "database_unavailable",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理的服务端异常：%s", exc)
        return api_error(500, "服务器内部错误，请稍后重试。", "internal_error")

    @app.get("/api/health")
    def health(request: Request) -> Any:
        try:
            conn = db_connect(_settings(request))
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()
            finally:
                conn.close()
        except pymysql.err.MySQLError as exc:
            logger.exception("健康检查数据库不可用：%s", exc)
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "version": APP_VERSION,
                    "database": "unavailable",
                    "error": {
                        "message": "数据库暂时不可用，请检查数据库配置或稍后重试。",
                        "code": "database_unavailable",
                    },
                },
            )
        return {"ok": True, "version": APP_VERSION, "database": "ok"}

    @app.get("/api/auth/captcha")
    def captcha_endpoint(request: Request) -> Dict[str, Any]:
        return issue_captcha(request)

    @app.post("/api/auth/register", status_code=201)
    def register_endpoint(payload: CredentialsBody, request: Request) -> JSONResponse:
        return register_user(payload, request)

    @app.post("/api/auth/login")
    def login_endpoint(payload: CredentialsBody, request: Request) -> JSONResponse:
        return login_user(payload, request)

    @app.post("/api/auth/logout")
    def logout_endpoint(request: Request) -> Dict[str, Any]:
        return logout_user(request)

    @app.get("/api/auth/me")
    def me_endpoint(request: Request) -> Dict[str, Any]:
        return current_user(request)

    @app.post("/api/auth/change-password")
    def change_password_endpoint(payload: ChangePasswordBody, request: Request) -> Dict[str, Any]:
        return change_password(payload, request)

    @app.delete("/api/account")
    def delete_account_endpoint(request: Request) -> Dict[str, Any]:
        return delete_account(request)

    @app.get("/api/sync")
    def sync_get_endpoint(request: Request) -> Dict[str, Any]:
        return get_sync(request)

    @app.put("/api/sync")
    async def sync_put_endpoint(request: Request) -> JSONResponse:
        return await put_sync(request)

    @app.post("/api/scores", status_code=201)
    def scores_endpoint(payload: ScoreBody, request: Request) -> JSONResponse:
        return submit_score(payload, request)

    @app.get("/api/leaderboard")
    def leaderboard_endpoint(
        request: Request,
        mode: Optional[str] = None,
        scope: Optional[str] = None,
        classId: Optional[str] = None,
    ) -> Dict[str, Any]:
        return get_leaderboard(request, mode, scope, classId)

    @app.get("/api/users/search")
    def users_search_endpoint(request: Request, q: Optional[str] = None) -> Dict[str, Any]:
        return search_users(request, q)

    @app.post("/api/friends/requests", status_code=201)
    def friend_request_endpoint(payload: FriendRequestBody, request: Request) -> JSONResponse:
        return send_friend_request(payload, request)

    @app.get("/api/friends/requests")
    def friend_requests_endpoint(request: Request) -> Dict[str, Any]:
        return list_friend_requests(request)

    @app.post("/api/friends/requests/{request_id}/accept")
    def friend_accept_endpoint(request_id: int, request: Request) -> Dict[str, Any]:
        return accept_friend_request(request_id, request)

    @app.post("/api/friends/requests/{request_id}/reject")
    def friend_reject_endpoint(request_id: int, request: Request) -> Dict[str, Any]:
        return reject_friend_request(request_id, request)

    @app.get("/api/friends")
    def friends_endpoint(request: Request) -> Dict[str, Any]:
        return list_friends(request)

    @app.delete("/api/friends/{friend_id}")
    def friend_delete_endpoint(friend_id: int, request: Request) -> Dict[str, Any]:
        return delete_friend(friend_id, request)

    @app.get("/api/classes")
    def classes_endpoint(request: Request) -> Dict[str, Any]:
        return list_classes(request)

    @app.post("/api/classes", status_code=201)
    def class_create_endpoint(payload: ClassCreateBody, request: Request) -> JSONResponse:
        return create_class(payload, request)

    @app.post("/api/classes/join")
    def class_join_endpoint(payload: ClassJoinBody, request: Request) -> Dict[str, Any]:
        return join_class(payload, request)

    @app.post("/api/classes/{class_id}/leave")
    def class_leave_endpoint(class_id: int, request: Request) -> Dict[str, Any]:
        return leave_class(class_id, request)

    @app.get("/api/lessons")
    def lessons_endpoint(request: Request) -> Dict[str, Any]:
        return list_public_lessons(request)

    @app.get("/api/admin/lessons")
    def admin_lessons_endpoint(request: Request) -> Dict[str, Any]:
        return list_admin_lessons(request)

    @app.post("/api/admin/lessons", status_code=201)
    def admin_lesson_create_endpoint(
        payload: Dict[str, Any], request: Request
    ) -> JSONResponse:
        return create_admin_lesson(payload, request)

    @app.put("/api/admin/lessons/{lesson_id}")
    def admin_lesson_update_endpoint(
        lesson_id: str, payload: Dict[str, Any], request: Request
    ) -> Dict[str, Any]:
        return update_admin_lesson(lesson_id, payload, request)

    @app.delete("/api/admin/lessons/{lesson_id}")
    def admin_lesson_delete_endpoint(lesson_id: str, request: Request) -> Dict[str, Any]:
        return delete_admin_lesson(lesson_id, request)

    @app.get("/api/admin/users")
    def admin_users_endpoint(request: Request) -> Dict[str, Any]:
        return list_admin_users(request)

    @app.post("/api/admin/users/{user_id}/reset-password")
    def admin_reset_password_endpoint(user_id: int, request: Request) -> Dict[str, Any]:
        return admin_reset_password(user_id, request)

    @app.get("/api/reports/summary")
    def report_summary_endpoint(request: Request) -> Dict[str, Any]:
        return get_report_summary(request)

    @app.post("/api/chat")
    async def chat_endpoint(request: Request, base: Optional[str] = None) -> Response:
        return await chat_proxy(request, base)

    @app.api_route("/api/chat", methods=["GET", "PUT", "PATCH", "DELETE"])
    def chat_wrong_method() -> JSONResponse:
        return api_error(
            405,
            "请使用 POST 请求 /api/chat。",
            "method_not_allowed",
            {"Allow": "POST"},
        )

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    def index_page() -> Response:
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        marker = "<script>window.KANACHO_BACKEND = true;</script>\n"
        if "window.KANACHO_BACKEND" not in html:
            if "</head>" in html:
                html = html.replace("</head>", marker + "</head>", 1)
            else:
                html = marker + html
        return Response(
            content=html,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        favicon_path = static_dir / "favicon.svg"
        if not favicon_path.is_file():
            raise ApiError(404, "资源不存在。", "not_found")
        return FileResponse(favicon_path, media_type="image/svg+xml")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest_file() -> FileResponse:
        manifest_path = static_dir / "manifest.webmanifest"
        if not manifest_path.is_file():
            raise ApiError(404, "资源不存在。", "not_found")
        response = FileResponse(
            manifest_path, media_type=STATIC_FILES["manifest.webmanifest"]
        )
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/sw.js", include_in_schema=False)
    def service_worker_file() -> FileResponse:
        sw_path = static_dir / "sw.js"
        if not sw_path.is_file():
            raise ApiError(404, "资源不存在。", "not_found")
        response = FileResponse(sw_path, media_type=STATIC_FILES["sw.js"])
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    for subdir in STATIC_SUBDIRS:
        directory = static_dir / subdir
        if directory.is_dir():
            app.mount("/" + subdir, StaticFiles(directory=str(directory)), name=subdir)

    return app


app = create_app()


def main() -> int:
    settings = Settings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(
        "かな帖 v%s 已启动：http://%s:%s/ （静态站点 + API）"
        % (APP_VERSION, settings.app_host, settings.app_port),
        flush=True,
    )
    uvicorn.run(app, host=settings.app_host, port=settings.app_port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
