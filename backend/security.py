"""密码加盐哈希与会话 token 工具（仅使用 Python 标准库）。"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

PBKDF2_ITERATIONS = 260_000
PBKDF2_ALGORITHM = "pbkdf2_sha256"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff]{2,20}$")
USERNAME_MAX = 20
PASSWORD_MIN = 6
PASSWORD_MAX = 128
COMMON_WEAK_PASSWORDS = {
    "123456",
    "1234567",
    "12345678",
    "123456789",
    "1234567890",
    "111111",
    "000000",
    "666666",
    "888888",
    "password",
    "password1",
    "passw0rd",
    "qwerty",
    "qwerty123",
    "abc123",
    "123123",
    "654321",
    "admin123",
    "letmein",
    "welcome",
    "iloveyou",
    "asdfgh",
    "1q2w3e4r",
}


def validate_username(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("用户名格式不正确。")
    username = raw.strip()
    if not username:
        raise ValueError("请输入用户名。")
    if len(username) < 2 or len(username) > USERNAME_MAX:
        raise ValueError("用户名长度需为 2–20 个字符。")
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("用户名只能包含中文、字母、数字、下划线或短横线。")
    return username


def validate_password(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("密码格式不正确。")
    if len(raw) < PASSWORD_MIN or len(raw) > PASSWORD_MAX:
        raise ValueError("密码长度需为 6–128 个字符。")
    if len(set(raw)) == 1:
        raise ValueError("密码过于简单，请不要使用重复字符。")
    if raw.strip().lower() in COMMON_WEAK_PASSWORDS:
        raise ValueError("密码过于简单，请避免使用常见弱密码。")
    return raw


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return "%s$%d$%s$%s" % (
        PBKDF2_ALGORITHM,
        PBKDF2_ITERATIONS,
        salt.hex(),
        digest.hex(),
    )


def verify_password(password: str, stored: str) -> bool:
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_ALGORITHM:
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except (ValueError, TypeError):
        return False
    if iterations <= 0 or iterations > 2_000_000 or len(salt) < 8:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
