#!/usr/bin/env python3
"""初始化かな帖云端数据库与数据表（可重复执行，不会删除已有数据）。

用法：
    python3 backend/init_db.py
    # 读取项目根目录 .env 或当前环境变量中的 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pymysql

from backend.config import Settings
from backend.db import init_database


def main() -> int:
    settings = Settings.from_env()
    try:
        init_database(settings)
    except ValueError as exc:
        sys.stderr.write("数据库初始化失败：%s\n" % exc)
        return 1
    except pymysql.err.MySQLError as exc:
        sys.stderr.write(
            "数据库初始化失败：无法连接或无权操作 MySQL（%s:%s/%s）。"
            "请检查 .env 中的 DB_HOST、DB_PORT、DB_USER、DB_PASSWORD、DB_NAME 以及数据库服务状态。\n"
            "错误详情：%s\n" % (settings.db_host, settings.db_port, settings.db_name, exc)
        )
        return 1
    print(
        "数据库初始化完成：%s:%s / %s（utf8mb4，MySQL 5.7/8.0 兼容）"
        % (settings.db_host, settings.db_port, settings.db_name),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
