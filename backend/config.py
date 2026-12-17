"""环境配置：全部通过环境变量或项目根目录 .env 提供，不写死凭据。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _env_str(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None else value.strip()


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def _env_float(name: str, default: float, minimum: float = 0.1) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def _env_list(name: str, default: str = "") -> Tuple[str, ...]:
    raw = os.environ.get(name, default)
    if raw is None or not raw.strip():
        return ()
    seen = []
    for item in raw.split(","):
        value = item.strip()
        if value and value not in seen:
            seen.append(value)
    return tuple(seen)


def _env_origins(name: str, default: str = "*") -> Tuple[str, ...]:
    raw = os.environ.get(name, default)
    if raw is None or not raw.strip():
        return ()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "kanacho"
    db_password: str = ""
    db_name: str = "kanacho"
    db_connect_timeout: int = 10
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    static_dir: Path = ROOT_DIR
    cors_origins: Tuple[str, ...] = ("*",)
    session_ttl_days: int = 30
    sync_max_bytes: int = 512 * 1024
    score_rate_limit: int = 20
    score_rate_window: int = 60
    auth_rate_window: int = 60
    register_rate_limit: int = 10
    login_rate_limit: int = 20
    login_failure_limit: int = 5
    login_failure_window: int = 300
    chat_rate_limit: int = 30
    chat_rate_window: int = 60
    captcha_ttl: int = 300
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_timeout: float = 45.0
    admin_usernames: Tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "Settings":
        static_raw = _env_str("STATIC_DIR")
        static_dir = Path(static_raw).expanduser().resolve() if static_raw else ROOT_DIR
        return cls(
            db_host=_env_str("DB_HOST", "127.0.0.1") or "127.0.0.1",
            db_port=_env_int("DB_PORT", 3306, 1),
            db_user=_env_str("DB_USER", "kanacho") or "kanacho",
            db_password=os.environ.get("DB_PASSWORD", ""),
            db_name=_env_str("DB_NAME", "kanacho") or "kanacho",
            db_connect_timeout=_env_int("DB_CONNECT_TIMEOUT", 10, 1),
            app_host=_env_str("APP_HOST", "127.0.0.1") or "127.0.0.1",
            app_port=_env_int("APP_PORT", 8000, 1),
            static_dir=static_dir,
            cors_origins=_env_origins("CORS_ORIGINS", "*"),
            session_ttl_days=_env_int("SESSION_TTL_DAYS", 30, 1),
            sync_max_bytes=_env_int("SYNC_MAX_BYTES", 512 * 1024, 1024),
            score_rate_limit=_env_int("SCORE_RATE_LIMIT", 20, 1),
            score_rate_window=_env_int("SCORE_RATE_WINDOW", 60, 1),
            auth_rate_window=_env_int("AUTH_RATE_WINDOW", 60, 1),
            register_rate_limit=_env_int("REGISTER_RATE_LIMIT", 10, 1),
            login_rate_limit=_env_int("LOGIN_RATE_LIMIT", 20, 1),
            login_failure_limit=_env_int("LOGIN_FAILURE_LIMIT", 5, 1),
            login_failure_window=_env_int("LOGIN_FAILURE_WINDOW", 300, 1),
            chat_rate_limit=_env_int("CHAT_RATE_LIMIT", 30, 1),
            chat_rate_window=_env_int("CHAT_RATE_WINDOW", 60, 1),
            captcha_ttl=_env_int("CAPTCHA_TTL", 300, 30),
            ai_base_url=_env_str("AI_BASE_URL", "https://api.openai.com/v1")
            or "https://api.openai.com/v1",
            ai_api_key=_env_str("AI_API_KEY", ""),
            ai_timeout=_env_float("AI_TIMEOUT", 45.0, 0.1),
            admin_usernames=_env_list("ADMIN_USERNAMES", ""),
        )
