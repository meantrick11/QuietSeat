"""认证口令校验、会话签发与当前用户解析。"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from app import database
from app.repositories import users

COOKIE_NAME = "quietseat_session"
SESSION_TTL_HOURS = 12
SESSION_TTL_SECONDS = SESSION_TTL_HOURS * 3600
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
DIGEST_BYTES = 32


class AuthError(Exception):
    status_code = 401
    code = "UNAUTHENTICATED"
    default_message = "请先登录"

    def __init__(self, message: str | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidCredentials(AuthError):
    status_code = 401
    code = "INVALID_CREDENTIALS"
    default_message = "账号或密码错误"


class Unauthenticated(AuthError):
    status_code = 401
    code = "UNAUTHENTICATED"
    default_message = "请先登录"


class Forbidden(AuthError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "权限不足"


def parse_password_hash(stored: str) -> tuple[bytes, bytes] | None:
    if not isinstance(stored, str):
        return None
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    if not all(part.isdigit() for part in parts[1:4]):
        return None
    try:
        n, r, p = (int(part) for part in parts[1:4])
        salt = bytes.fromhex(parts[4])
        digest = bytes.fromhex(parts[5])
    except ValueError:
        return None
    if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
        return None
    if len(salt) != SALT_BYTES or len(digest) != DIGEST_BYTES:
        return None
    return salt, digest


def verify_password(plain: str, stored: str) -> bool:
    parsed = parse_password_hash(stored)
    if parsed is None or not isinstance(plain, str):
        return False
    salt, expected = parsed
    candidate = hashlib.scrypt(
        plain.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=DIGEST_BYTES,
    )
    return hmac.compare_digest(candidate, expected)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def _public_user(record: dict) -> dict:
    return {
        "id": record["id"],
        "username": record["username"],
        "real_name": record["real_name"],
        "role": record["role"],
    }


def login(username: str, plain: str, *, profile: str = "app") -> tuple[dict, str]:
    with database.transaction(profile) as conn:
        record = users.find_user_by_username(conn, username)
    if record is None or record["status"] != "ACTIVE" or not verify_password(plain, record["password_hash"]):
        raise InvalidCredentials()
    token = new_session_token()
    with database.transaction(profile) as conn:
        users.create_session(conn, record["id"], hash_session_token(token), SESSION_TTL_SECONDS)
    return _public_user(record), token


def resolve_current_user(token: str | None, *, profile: str = "app") -> dict:
    if not token:
        raise Unauthenticated()
    digest = hash_session_token(token)
    with database.transaction(profile) as conn:
        record = users.find_valid_session_user(conn, digest)
    if record is None or record["status"] != "ACTIVE":
        raise Unauthenticated()
    return _public_user(record)


def logout(token: str | None, *, profile: str = "app") -> None:
    if not token:
        return
    digest = hash_session_token(token)
    with database.transaction(profile) as conn:
        users.delete_session(conn, digest)
