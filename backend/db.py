"""MySQL 5.7 / 8.0 兼容的数据库连接、建库与初始化。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

import pymysql
from pymysql.cursors import DictCursor

from .config import Settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def validate_db_name(name: str) -> str:
    if not isinstance(name, str) or not _DB_NAME_RE.match(name):
        raise ValueError("DB_NAME 只能包含字母、数字和下划线。")
    return name


def connect(settings: Settings, include_database: bool = True) -> pymysql.connections.Connection:
    kwargs = {
        "host": settings.db_host,
        "port": settings.db_port,
        "user": settings.db_user,
        "password": settings.db_password,
        "charset": "utf8mb4",
        "connect_timeout": settings.db_connect_timeout,
        "read_timeout": 20,
        "write_timeout": 20,
        "autocommit": False,
        "cursorclass": DictCursor,
        "init_command": "SET time_zone = '+00:00'",
    }
    if include_database:
        kwargs["database"] = validate_db_name(settings.db_name)
    return pymysql.connect(**kwargs)


def schema_statements() -> List[str]:
    raw = SCHEMA_PATH.read_text(encoding="utf-8")
    lines = [line for line in raw.splitlines() if not line.strip().startswith("--")]
    return [item.strip() for item in "\n".join(lines).split(";") if item.strip()]


def init_database(settings: Settings) -> None:
    db_name = validate_db_name(settings.db_name)
    conn = connect(settings, include_database=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE DATABASE IF NOT EXISTS `%s` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" % db_name
            )
        conn.commit()
    finally:
        conn.close()

    conn = connect(settings, include_database=True)
    try:
        with conn.cursor() as cur:
            for statement in schema_statements():
                cur.execute(statement)
            cur.execute(
                "SELECT COUNT(*) AS n FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sync_data' "
                "AND COLUMN_NAME = 'version'"
            )
            has_version = int((cur.fetchone() or {}).get("n") or 0) > 0
            if not has_version:
                cur.execute(
                    "ALTER TABLE sync_data ADD COLUMN version INT UNSIGNED NOT NULL DEFAULT 1 AFTER payload_bytes"
                )
            cur.execute(
                "SELECT COUNT(*) AS n FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' "
                "AND COLUMN_NAME = 'is_admin'"
            )
            has_is_admin = int((cur.fetchone() or {}).get("n") or 0) > 0
            if not has_is_admin:
                cur.execute(
                    "ALTER TABLE users ADD COLUMN is_admin TINYINT(1) NOT NULL DEFAULT 0 AFTER password_hash"
                )
            admins = [name for name in settings.admin_usernames if name]
            if admins:
                placeholders = ", ".join(["%s"] * len(admins))
                cur.execute(
                    "UPDATE users SET is_admin = 1 WHERE username IN (" + placeholders + ")",
                    tuple(admins),
                )
        conn.commit()
    finally:
        conn.close()
