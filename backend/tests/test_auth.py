from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import uuid

import httpx
import pytest

from app import database
from app.api.auth import require_admin
from app.main import create_app
from app.services import auth as auth_service

TEST_PASSWORD = "correct-horse-test"
TABLES = (
    "users",
    "study_rooms",
    "seats",
    "room_schedules",
    "room_closures",
    "reservations",
    "violations",
    "audit_logs",
    "sessions",
)


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def test_verify_password_matches_m2_scrypt_format():
    salt = bytes(range(16))
    stored = _hash_password(TEST_PASSWORD, salt)
    assert auth_service.parse_password_hash(stored) == (salt, hashlib.scrypt(
        TEST_PASSWORD.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32))
    assert auth_service.verify_password(TEST_PASSWORD, stored) is True
    assert auth_service.verify_password("wrong-password", stored) is False


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "plain-text",
        "bcrypt$16384$8$1$" + "00" * 16 + "$" + "00" * 32,
        "scrypt$999999999$8$1$" + "00" * 16 + "$" + "00" * 32,
        "scrypt$16384$8$1$xyz$" + "00" * 32,
        "scrypt$16384$8$1$" + "00" * 16 + "$zz",
        "scrypt$16384$8$1$" + "00" * 16,
        "scrypt$16384$16$1$" + "00" * 16 + "$" + "00" * 32,
    ],
)
def test_verify_password_rejects_malformed_hash(stored):
    assert auth_service.parse_password_hash(stored) is None
    assert auth_service.verify_password(TEST_PASSWORD, stored) is False


def test_session_token_is_random_and_stored_only_as_digest():
    first = auth_service.new_session_token()
    second = auth_service.new_session_token()
    assert first != second
    assert len(first) >= 32
    digest = auth_service.hash_session_token(first)
    assert len(digest) == 64
    assert digest == hashlib.sha256(first.encode("utf-8")).hexdigest()
    assert digest != first
    assert auth_service.COOKIE_NAME == "quietseat_session"
    assert auth_service.SESSION_TTL_SECONDS == 12 * 3600


@pytest.fixture
def test_database_env():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("真实数据库用例需要临时环境变量 TEST_DATABASE_URL 与 PGPASSWORD，未提供时不跳过")
    return None


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES}
        roles = conn.execute(
            "SELECT count(*) FILTER (WHERE role = 'STUDENT'),"
            " count(*) FILTER (WHERE role = 'ADMIN'),"
            " count(*) FILTER (WHERE restricted_until IS NOT NULL) FROM users"
        ).fetchone()
        user_seq = conn.execute("SELECT last_value FROM users_id_seq").fetchone()[0]
        session_seq = conn.execute("SELECT last_value FROM sessions_id_seq").fetchone()[0]
    return counts, roles, user_seq, session_seq


def _assert_snapshot_restored(before, after):
    assert after[0] == before[0]
    assert after[1] == before[1]
    assert after[2] >= before[2]
    assert after[3] >= before[3]


def _create_temp_user(username: str, role: str = "STUDENT", status: str = "ACTIVE", plain: str = TEST_PASSWORD):
    salt = secrets.token_bytes(16)
    stored = _hash_password(plain, salt)
    with database.transaction("test") as conn:
        return conn.execute(
            "INSERT INTO users (username, password_hash, real_name, role, status)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (username, stored, "M3.2临时用户", role, status),
        ).fetchone()[0]


def _cleanup(user_ids):
    if not user_ids:
        return
    with database.transaction("test") as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ANY(%s)", (list(user_ids),))
        conn.execute("DELETE FROM users WHERE id = ANY(%s)", (list(user_ids),))


def _test_app():
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    return app_instance


def _client(app_instance, base_url: str = "http://127.0.0.1"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_instance), base_url=base_url)


def test_real_db_login_me_logout_and_reuse(test_database_env):
    before = _snapshot()
    user_ids = []
    try:
        username = f"m32s{uuid.uuid4().hex[:10]}"
        user_id = _create_temp_user(username)
        user_ids.append(user_id)

        async def run():
            app_instance = _test_app()
            async with _client(app_instance) as client:
                response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
                assert response.status_code == 200
                body = response.json()
                assert body == {"id": user_id, "username": username, "real_name": "M3.2临时用户", "role": "STUDENT"}
                assert "password_hash" not in response.text
                assert "token_hash" not in response.text
                set_cookie = response.headers.get("set-cookie", "")
                assert "quietseat_session=" in set_cookie
                assert "httponly" in set_cookie.lower()
                assert "samesite=lax" in set_cookie.lower()
                assert "secure" not in set_cookie.lower()
                token = response.cookies.get("quietseat_session")
                assert token
                with database.transaction("test") as conn:
                    row = conn.execute(
                        "SELECT token_hash, expires_at > created_at FROM sessions WHERE user_id = %s",
                        (user_id,),
                    ).fetchone()
                assert row[0] == hashlib.sha256(token.encode("utf-8")).hexdigest()
                assert row[0] != token
                assert row[1] is True

                me_response = await client.get("/api/auth/me")
                assert me_response.status_code == 200
                assert me_response.json() == body

                logout_response = await client.post("/api/auth/logout")
                assert logout_response.status_code == 200
                assert logout_response.json() == {"status": "ok"}
                clear_cookie = logout_response.headers.get("set-cookie", "")
                assert "quietseat_session=" in clear_cookie
                assert "max-age=0" in clear_cookie.lower() or "expires=" in clear_cookie.lower()

                reuse = await client.get("/api/auth/me", headers={"Cookie": f"quietseat_session={token}"})
                assert reuse.status_code == 401
                assert reuse.json() == {"code": "UNAUTHENTICATED", "message": "请先登录"}
                with database.transaction("test") as conn:
                    remaining = conn.execute(
                        "SELECT count(*) FROM sessions WHERE user_id = %s", (user_id,)
                    ).fetchone()[0]
                assert remaining == 0

        asyncio.run(run())
    finally:
        _cleanup(user_ids)
    _assert_snapshot_restored(before, _snapshot())


def test_real_db_invalid_credentials_are_uniform_401(test_database_env):
    before = _snapshot()
    user_ids = []
    try:
        active_name = f"m32a{uuid.uuid4().hex[:10]}"
        disabled_name = f"m32d{uuid.uuid4().hex[:10]}"
        unknown_name = f"m32x{uuid.uuid4().hex[:10]}"
        user_ids.append(_create_temp_user(active_name))
        user_ids.append(_create_temp_user(disabled_name, status="DISABLED"))

        async def run():
            app_instance = _test_app()
            async with _client(app_instance) as client:
                wrong = await client.post("/api/auth/login", json={"username": active_name, "password": "wrong-password"})
                unknown = await client.post("/api/auth/login", json={"username": unknown_name, "password": TEST_PASSWORD})
                disabled = await client.post("/api/auth/login", json={"username": disabled_name, "password": TEST_PASSWORD})
                for response in (wrong, unknown, disabled):
                    assert response.status_code == 401
                    assert response.json() == {"code": "INVALID_CREDENTIALS", "message": "账号或密码错误"}
                    assert "set-cookie" not in {key.lower() for key in response.headers}
                with database.transaction("test") as conn:
                    created = conn.execute(
                        "SELECT count(*) FROM sessions WHERE user_id = ANY(%s)", (user_ids,)
                    ).fetchone()[0]
                assert created == 0

        asyncio.run(run())
    finally:
        _cleanup(user_ids)
    _assert_snapshot_restored(before, _snapshot())


def test_real_db_expired_forged_and_missing_sessions_rejected(test_database_env):
    before = _snapshot()
    user_ids = []
    try:
        username = f"m32e{uuid.uuid4().hex[:10]}"
        user_id = _create_temp_user(username)
        user_ids.append(user_id)
        expired_token = "expired-" + secrets.token_urlsafe(16)
        with database.transaction("test") as conn:
            conn.execute(
                "INSERT INTO sessions (user_id, token_hash, created_at, expires_at)"
                " VALUES (%s, %s, now() - interval '2 days', now() - interval '1 day')",
                (user_id, hashlib.sha256(expired_token.encode("utf-8")).hexdigest()),
            )

        async def run():
            app_instance = _test_app()
            async with _client(app_instance) as client:
                headers = [
                    {"Cookie": f"quietseat_session={expired_token}"},
                    {"Cookie": f"quietseat_session=forged-{secrets.token_urlsafe(16)}"},
                    {},
                ]
                for header in headers:
                    response = await client.get("/api/auth/me", headers=header)
                    assert response.status_code == 401
                    assert response.json() == {"code": "UNAUTHENTICATED", "message": "请先登录"}

        asyncio.run(run())
    finally:
        _cleanup(user_ids)
    _assert_snapshot_restored(before, _snapshot())


def test_real_db_role_guard_student_403_admin_200(test_database_env):
    from fastapi import Depends

    before = _snapshot()
    user_ids = []
    try:
        student_name = f"m32s{uuid.uuid4().hex[:10]}"
        admin_name = f"m32m{uuid.uuid4().hex[:10]}"
        user_ids.append(_create_temp_user(student_name, role="STUDENT"))
        admin_id = _create_temp_user(admin_name, role="ADMIN")
        user_ids.append(admin_id)

        async def run():
            app_instance = _test_app()

            async def protected(user=Depends(require_admin)):
                return {"id": user["id"], "role": user["role"]}

            app_instance.add_api_route("/api/admin/_check", protected, methods=["GET"])
            async with _client(app_instance) as student_client:
                anonymous = await student_client.get("/api/admin/_check")
                assert anonymous.status_code == 401
                assert anonymous.json() == {"code": "UNAUTHENTICATED", "message": "请先登录"}
                login_student = await student_client.post(
                    "/api/auth/login", json={"username": student_name, "password": TEST_PASSWORD}
                )
                assert login_student.status_code == 200
                denied = await student_client.get("/api/admin/_check")
                assert denied.status_code == 403
                assert denied.json() == {"code": "FORBIDDEN", "message": "权限不足"}
                assert "password" not in denied.text.lower()
                assert "traceback" not in denied.text.lower()
            async with _client(app_instance) as admin_client:
                login_admin = await admin_client.post(
                    "/api/auth/login", json={"username": admin_name, "password": TEST_PASSWORD}
                )
                assert login_admin.status_code == 200
                allowed = await admin_client.get("/api/admin/_check")
                assert allowed.status_code == 200
                assert allowed.json() == {"id": admin_id, "role": "ADMIN"}

        asyncio.run(run())
    finally:
        _cleanup(user_ids)
    _assert_snapshot_restored(before, _snapshot())


def test_real_db_https_login_sets_secure_cookie(test_database_env):
    before = _snapshot()
    user_ids = []
    try:
        username = f"m32h{uuid.uuid4().hex[:10]}"
        user_ids.append(_create_temp_user(username))

        async def run():
            app_instance = _test_app()
            async with _client(app_instance, "https://127.0.0.1") as client:
                response = await client.post(
                    "/api/auth/login", json={"username": username, "password": TEST_PASSWORD}
                )
                assert response.status_code == 200
                set_cookie = response.headers.get("set-cookie", "")
                assert "secure" in set_cookie.lower()
                assert "httponly" in set_cookie.lower()
                assert "samesite=lax" in set_cookie.lower()

        asyncio.run(run())
    finally:
        _cleanup(user_ids)
    _assert_snapshot_restored(before, _snapshot())
