"""用户与会话的数据访问，只执行参数化 SQL。"""
from __future__ import annotations

_USER_COLUMNS = ("id", "username", "password_hash", "real_name", "role", "status")
_SESSION_USER_COLUMNS = ("id", "username", "real_name", "role", "status")


def _as_dict(columns, row):
    if row is None:
        return None
    return dict(zip(columns, row))


def find_user_by_username(conn, username: str):
    row = conn.execute(
        "SELECT id, username, password_hash, real_name, role, status FROM users WHERE username = %s",
        (username,),
    ).fetchone()
    return _as_dict(_USER_COLUMNS, row)


def create_session(conn, user_id: int, token_hash: str, ttl_seconds: int) -> None:
    conn.execute(
        "INSERT INTO sessions (user_id, token_hash, expires_at)"
        " VALUES (%s, %s, now() + make_interval(secs => %s))",
        (user_id, token_hash, ttl_seconds),
    )


def find_valid_session_user(conn, token_hash: str):
    row = conn.execute(
        "SELECT u.id, u.username, u.real_name, u.role, u.status"
        " FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = %s AND s.expires_at > now()",
        (token_hash,),
    ).fetchone()
    return _as_dict(_SESSION_USER_COLUMNS, row)


def delete_session(conn, token_hash: str) -> int:
    return conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,)).rowcount
