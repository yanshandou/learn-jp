"""かな帖 v1.3.0 云端后端（FastAPI + Uvicorn + PyMySQL）。

提供：
- 账号：注册 / 登录 / 登出 / 当前用户 / 修改密码 / 注销账号（PBKDF2 加盐哈希，会话存数据库）
- 云同步：GET / PUT /api/sync（每用户 JSON 快照，带大小上限与版本冲突检测）
- 排行榜：POST /api/scores 提交成绩，GET /api/leaderboard 公开 Top 20（每用户取最好成绩）
- AI 代理：POST /api/chat（复用原 server.py 协议，API Key 可走服务端环境变量）
- 同进程托管静态站点（仅暴露 index.html、favicon.svg、css/、js/）

启动：
    python3 backend/app.py
    # 或：python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import json
import logging
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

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
from backend.security import (
    hash_password,
    hash_token,
    new_session_token,
    validate_password,
    validate_username,
    verify_password,
)

APP_VERSION = "1.3.0"
MAX_CHAT_BODY = 1_000_000
MAX_CHAT_MESSAGES = 40
MAX_CHAT_MESSAGE_CHARS = 8_000
MAX_UPSTREAM_RESPONSE = 2_000_000
MAX_UPSTREAM_ERROR_BODY = 65_536
LEADERBOARD_LIMIT = 20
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
STATIC_SUBDIRS = ("css", "js")
STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "favicon.svg": "image/svg+xml",
}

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


class ChangePasswordBody(BaseModel):
    oldPassword: str = ""
    newPassword: str = ""


class ScoreBody(BaseModel):
    mode: str = ""
    timeMs: int = 0
    accuracy: int = 0
    detail: str = ""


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


def _user_json(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "createdAt": iso_utc(row["created_at"]),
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
                "u.id AS user_id, u.username, u.created_at "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > UTC_TIMESTAMP() LIMIT 1",
                (token_digest,),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        raise ApiError(401, "登录已过期或无效，请重新登录。", "unauthorized")
    return {
        "sessionId": int(row["session_id"]),
        "id": int(row["user_id"]),
        "username": row["username"],
        "createdAt": iso_utc(row["created_at"]),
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
    return {"id": user["id"], "username": user["username"], "createdAt": user["createdAt"]}


# ---------------------------------------------------------------------------
# 账号
# ---------------------------------------------------------------------------


def register_user(payload: CredentialsBody, request: Request) -> JSONResponse:
    try:
        username = validate_username(payload.username)
        password = validate_password(payload.password)
    except ValueError as exc:
        raise ApiError(400, str(exc), "invalid_input") from exc

    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s LIMIT 1", (username,))
            if cur.fetchone():
                conn.rollback()
                raise ApiError(409, "该用户名已被注册，请换一个。", "username_taken")
            password_hash = hash_password(password)
            try:
                cur.execute(
                    "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                    (username, password_hash),
                )
            except pymysql.err.IntegrityError as exc:
                conn.rollback()
                raise ApiError(409, "该用户名已被注册，请换一个。", "username_taken") from exc
            user_id = int(cur.lastrowid)
            token, expires_at = _create_session(cur, user_id, settings.session_ttl_days)
            cur.execute("SELECT id, username, created_at FROM users WHERE id = %s", (user_id,))
            user_row = cur.fetchone()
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
            "user": _user_json(user_row),
            "expiresAt": iso_utc(expires_at),
        },
    )


def login_user(payload: CredentialsBody, request: Request) -> JSONResponse:
    username = (payload.username or "").strip()
    password = payload.password or ""
    if not username or not password:
        raise ApiError(400, "请输入用户名和密码。", "invalid_input")
    if len(username) > 64 or len(password) > 256:
        raise ApiError(401, "用户名或密码错误。", "invalid_credentials")

    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash, created_at FROM users WHERE username = %s LIMIT 1",
                (username,),
            )
            row = cur.fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                conn.rollback()
                raise ApiError(401, "用户名或密码错误。", "invalid_credentials")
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
            "user": _user_json(row),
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


def get_leaderboard(request: Request, mode: Optional[str] = None) -> Dict[str, Any]:
    raw_mode = (mode or "").strip()
    mode_key = "all" if not raw_mode or raw_mode == "all" else raw_mode
    if mode_key != "all" and mode_key not in ALLOWED_MODE_SET:
        raise ApiError(400, "不支持的模式。", "invalid_mode")

    if mode_key == "all":
        where = (
            "s.id = (SELECT s2.id FROM practice_records s2 "
            "WHERE s2.user_id = s.user_id "
            "ORDER BY s2.time_ms ASC, s2.accuracy DESC, s2.created_at ASC, s2.id ASC LIMIT 1)"
        )
        params: Tuple[Any, ...] = ()
    else:
        where = (
            "s.mode = %s AND s.id = (SELECT s2.id FROM practice_records s2 "
            "WHERE s2.user_id = s.user_id AND s2.mode = %s "
            "ORDER BY s2.time_ms ASC, s2.accuracy DESC, s2.created_at ASC, s2.id ASC LIMIT 1)"
        )
        params = (mode_key, mode_key)

    sql = (
        "SELECT s.id, s.mode, s.time_ms, s.accuracy, s.detail, s.created_at, u.username "
        "FROM practice_records s JOIN users u ON u.id = s.user_id "
        "WHERE " + where + " "
        "ORDER BY s.time_ms ASC, s.accuracy DESC, s.created_at ASC, s.id ASC LIMIT %s"
    )
    settings = _settings(request)
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params + (LEADERBOARD_LIMIT,))
            rows = cur.fetchall() or []
    finally:
        conn.close()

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
    return {
        "mode": mode_key,
        "limit": LEADERBOARD_LIMIT,
        "count": len(items),
        "items": items,
    }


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
            allow_headers=["Authorization", "Content-Type"],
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
    def health(request: Request) -> Dict[str, Any]:
        conn = db_connect(_settings(request))
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                cur.fetchone()
        finally:
            conn.close()
        return {"ok": True, "version": APP_VERSION, "database": "ok"}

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
    def leaderboard_endpoint(request: Request, mode: Optional[str] = None) -> Dict[str, Any]:
        return get_leaderboard(request, mode)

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
    def index_page() -> FileResponse:
        return FileResponse(
            static_dir / "index.html",
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        favicon_path = static_dir / "favicon.svg"
        if not favicon_path.is_file():
            raise ApiError(404, "资源不存在。", "not_found")
        return FileResponse(favicon_path, media_type="image/svg+xml")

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
