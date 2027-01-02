from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import psycopg
import pytest

from app import database
from app.api import admin as admin_api
from app.main import create_app
from app.repositories import admin as admin_repository
from app.services import auth as auth_service
from app.services import expiry as expiry_service
from app.services import reservations as reservation_service
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

TEST_PASSWORD = "M61-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
BASE_DAY = date(2027, 1, 4)
DAY1 = date(2027, 1, 5)
DAY2 = date(2027, 1, 6)
DAY3 = date(2027, 1, 7)
NEXT_WEEK_TUESDAY = date(2027, 1, 12)
BOOK_NOW = datetime(2027, 1, 4, 9, 0, tzinfo=SHANGHAI)
USERS_PATH = "/api/admin/" + "users"
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
SEQUENCES = (
    "users_id_seq", "study_rooms_id_seq", "seats_id_seq", "room_closures_id_seq",
    "reservations_id_seq", "violations_id_seq", "sessions_id_seq",
)


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES}
        roles = conn.execute(
            "SELECT count(*) FILTER (WHERE role = 'STUDENT'),"
            " count(*) FILTER (WHERE role = 'ADMIN'),"
            " count(*) FILTER (WHERE restricted_until IS NOT NULL) FROM users"
        ).fetchone()
        sequences = {name: conn.execute(f"SELECT last_value FROM {name}").fetchone()[0] for name in SEQUENCES}
        demo = conn.execute(
            "SELECT (SELECT count(*) FROM seats WHERE status = 'MAINTENANCE'),"
            " (SELECT count(*) FROM reservations WHERE status = 'BOOKED'),"
            " (SELECT count(*) FROM violations)"
        ).fetchone()
    return counts, roles, sequences, demo


def _create_scenario():
    suffix = uuid.uuid4().hex[:8]
    usernames = {
        "admin1": f"m61a{suffix}",
        "admin2": f"m61b{suffix}",
        "actor": f"m61s{suffix}",
        "other": f"m61t{suffix}",
        "restricted": f"m61r{suffix}",
        "disabled": f"m61d{suffix}",
    }
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, username in usernames.items():
            role = "ADMIN" if key.startswith("admin") else "STUDENT"
            status = "DISABLED" if key == "disabled" else "ACTIVE"
            restricted_until = _at(DAY1, 10) if key == "restricted" else None
            stored = _hash_password(TEST_PASSWORD, secrets.token_bytes(16))
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status, restricted_until)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (username, stored, f"M61临时-{key}", role, status, restricted_until),
            ).fetchone()[0]
        building = f"M61楼-{suffix}"
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, layout_config)"
            " VALUES (%s, %s, 1, %s, %s::jsonb) RETURNING id",
            (f"M61测试室-{suffix}", building, "M61临时房间", '{"door":"top"}'),
        ).fetchone()[0]
        room2_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, %s, 2, %s) RETURNING id",
            (f"M61另一室-{suffix}", building, "M61另一临时房间"),
        ).fetchone()[0]
        for rid in (room_id, room2_id):
            for weekday in range(1, 8):
                conn.execute(
                    "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                    " VALUES (%s, %s, '08:00', '22:00')",
                    (rid, weekday),
                )
        seat_ids = {}
        seat_specs = [
            ("A01", 0, 0, True, True, False, "ACTIVE"),
            ("A02", 1, 0, False, False, True, "ACTIVE"),
            ("A03", 2, 0, True, False, True, "ACTIVE"),
            ("A04", 0, 1, True, True, True, "MAINTENANCE"),
            ("A05", 1, 1, False, False, False, "DISABLED"),
        ]
        for number, x, y, power, window, quiet, status in seat_specs:
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y,"
                " has_power, is_window, is_quiet, status)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (room_id, number, x, y, power, window, quiet, status),
            ).fetchone()[0]
        seat_ids["B01"] = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
            " VALUES (%s, 'B01', 0, 0) RETURNING id",
            (room2_id,),
        ).fetchone()[0]
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=list(user_ids.values()), room_ids=[room_id, room2_id],
        ))
    return {
        "suffix": suffix,
        "building": building,
        "room_id": room_id,
        "room2_id": room2_id,
        "room_ids": [room_id, room2_id],
        "seat_ids": seat_ids,
        "user_ids": user_ids,
        "usernames": usernames,
        "all_user_ids": list(user_ids.values()),
    }


def _cleanup(data: dict) -> None:
    users = data["all_user_ids"]
    rooms = data["room_ids"]
    building = data["building"]
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        room_ids = [row[0] for row in conn.execute(
            "SELECT id FROM study_rooms WHERE id = ANY(%s) OR building = %s",
            (rooms, building),
        ).fetchall()]
        ids = fixture_record_ids(conn, user_ids=users, room_ids=room_ids)
        conn.execute("DELETE FROM sessions WHERE user_id = ANY(%s)", (users,))
        conn.execute(
            "DELETE FROM violations WHERE reservation_id IN ("
            "SELECT id FROM reservations WHERE user_id = ANY(%s)"
            " OR seat_id IN (SELECT id FROM seats WHERE room_id = ANY(%s)))",
            (users, room_ids),
        )
        conn.execute(
            "DELETE FROM reservations WHERE user_id = ANY(%s)"
            " OR seat_id IN (SELECT id FROM seats WHERE room_id = ANY(%s))",
            (users, room_ids),
        )
        conn.execute("DELETE FROM room_closures WHERE room_id = ANY(%s)", (room_ids,))
        conn.execute("DELETE FROM room_schedules WHERE room_id = ANY(%s)", (room_ids,))
        conn.execute("DELETE FROM seats WHERE room_id = ANY(%s)", (room_ids,))
        conn.execute("DELETE FROM study_rooms WHERE id = ANY(%s)", (room_ids,))
        purge_audit_logs(conn, **ids)
        conn.execute("DELETE FROM users WHERE id = ANY(%s)", (users,))


@pytest.fixture
def scenario():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("真实数据库用例需要临时环境变量 TEST_DATABASE_URL 与 PGPASSWORD，未提供时不跳过")
    before = _snapshot()
    data = _create_scenario()
    try:
        yield data
    finally:
        _cleanup(data)
        after = _snapshot()
        assert after[0] == before[0]
        assert after[1] == before[1]
        assert after[3] == before[3]
        assert all(after[2][name] >= before[2][name] for name in SEQUENCES)


def _make_app(clock=None):
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    if clock is not None:
        app_instance.dependency_overrides[admin_api.clock_provider] = lambda: (lambda: clock["now"])
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
    )
    return client


async def _login(client, username: str) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200


def _manual_session(user_id: int, *, expired: bool = False) -> str:
    token = "m61-" + secrets.token_urlsafe(24)
    digest = auth_service.hash_session_token(token)
    with database.transaction("test") as conn:
        if expired:
            conn.execute(
                "INSERT INTO sessions (user_id, token_hash, created_at, expires_at)"
                " VALUES (%s, %s, now() - interval '2 hours', now() - interval '1 hour')",
                (user_id, digest),
            )
        else:
            conn.execute(
                "INSERT INTO sessions (user_id, token_hash, expires_at)"
                " VALUES (%s, %s, now() + interval '1 hour')",
                (user_id, digest),
            )
    return token


def _insert_reservation(
    data: dict, user_key: str, seat_key: str, start: datetime, end: datetime,
    *, status: str = "BOOKED", check_in_time=None, check_out_time=None,
    cancelled_at=None, cancel_reason=None,
):
    with database.transaction("test") as conn:
        bind_system(conn)
        return conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time,"
            "  check_out_time, cancelled_at, cancel_reason)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                data["user_ids"][user_key], data["seat_ids"][seat_key], start, end,
                status, check_in_time, check_out_time, cancelled_at, cancel_reason,
            ),
        ).fetchone()[0]


def _room_row(room_id: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT name, building, floor, description, status FROM study_rooms WHERE id = %s",
            (room_id,),
        ).fetchone()


def _seat_row(seat_id: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT status, has_power, is_window, is_quiet FROM seats WHERE id = %s",
            (seat_id,),
        ).fetchone()


def _reservation_row(reservation_id: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT status, cancelled_at, cancel_reason, updated_at FROM reservations WHERE id = %s",
            (reservation_id,),
        ).fetchone()


def test_real_db_admin_auth_matrix_and_field_whitelist(scenario):
    reservation_id = _insert_reservation(
        scenario, "actor", "A03", _at(DAY1, 14), _at(DAY1, 16),
    )

    async def run():
        app_instance = create_app()
        app_instance.state.db_profile = "test"
        clock = {"now": _at(DAY1, 13)}
        app_instance.dependency_overrides[admin_api.clock_provider] = lambda: (lambda: clock["now"])

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
        ) as anonymous:
            # 通过独立客户端登录，保持每个身份独立会话与 Cookie。
            actor_client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
            )
            restricted_client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
            )
            admin_client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
            )
            try:
                await _login(actor_client, scenario["usernames"]["actor"])
                await _login(restricted_client, scenario["usernames"]["restricted"])
                await _login(admin_client, scenario["usernames"]["admin1"])
                expired_token = _manual_session(scenario["user_ids"]["actor"], expired=True)
                disabled_token = _manual_session(scenario["user_ids"]["disabled"], expired=False)
                room_id = scenario["room_id"]
                seat_id = scenario["seat_ids"]["A01"]
                student_id = scenario["user_ids"]["actor"]
                with database.transaction("test") as conn:
                    expected_updated = conn.execute(
                        "SELECT updated_at FROM users WHERE id = %s", (student_id,),
                    ).fetchone()[0]
                requests = [
                    ("GET", "/api/admin/rooms", None),
                    ("GET", "/api/admin/rooms/999999", None),
                    ("POST", "/api/admin/rooms", {
                        "name": f"M61拒绝室-{scenario['suffix']}",
                        "building": scenario["building"], "floor": 9,
                        "reason": "权限矩阵测试", "seats": [{
                            "seat_number": "Z01", "position_x": 0, "position_y": 0,
                        }], "schedules": [],
                    }),
                    ("PATCH", f"/api/admin/rooms/{room_id}", {
                        "changes": {"description": "不应写入"},
                        "expected": {"description": "M61临时房间"},
                        "reason": "权限矩阵测试",
                    }),
                    ("PUT", f"/api/admin/rooms/{room_id}/schedules/2", {
                        "expected": {"open_time": "08:00", "close_time": "22:00"},
                        "schedule": {"open_time": "08:00", "close_time": "21:00"},
                        "reason": "权限矩阵测试",
                    }),
                    ("GET", f"/api/admin/rooms/{room_id}/closures", None),
                    ("POST", f"/api/admin/rooms/{room_id}/closures", {
                        "start_time": _at(DAY2, 10).isoformat(),
                        "end_time": _at(DAY2, 11).isoformat(),
                        "reason": "权限矩阵测试",
                    }),
                    ("PATCH", f"/api/admin/seats/{seat_id}", {
                        "changes": {"status": "MAINTENANCE"},
                        "expected": {"status": "ACTIVE"},
                        "reason": "权限矩阵测试",
                    }),
                    ("GET", USERS_PATH, None),
                    ("PATCH", f"{USERS_PATH}/{student_id}", {
                        "restricted_until": _at(DAY2, 10).isoformat(),
                        "expected_updated_at": expected_updated.isoformat(),
                        "reason": "权限矩阵测试",
                    }),
                    ("GET", "/api/admin/reservations", None),
                    ("POST", f"/api/admin/reservations/{reservation_id}/cancel", {
                        "reason": "权限矩阵测试", "expected_status": "BOOKED",
                    }),
                ]
                before_counts = _snapshot()[0]
                before_room = _room_row(room_id)
                before_seat = _seat_row(seat_id)
                before_res = _reservation_row(reservation_id)

                async def call(client, method, path, payload, headers=None):
                    return await client.request(method, path, json=payload, headers=headers or {})

                for method, path, payload in requests:
                    response = await call(anonymous, method, path, payload)
                    assert response.status_code == 401, (method, path, response.status_code, response.text)
                    assert response.json()["code"] == "UNAUTHENTICATED"
                expired_client = httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
                    headers={"Cookie": f"quietseat_session={expired_token}"},
                )
                disabled_client = httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
                    headers={"Cookie": f"quietseat_session={disabled_token}"},
                )
                try:
                    for client in (expired_client, disabled_client):
                        for method, path, payload in requests:
                            response = await call(client, method, path, payload)
                            assert response.status_code == 401, (method, path, response.status_code)
                            assert response.json()["code"] == "UNAUTHENTICATED"
                    for client in (actor_client, restricted_client):
                        for method, path, payload in requests:
                            response = await call(client, method, path, payload)
                            assert response.status_code == 403, (method, path, response.status_code, response.text)
                            assert response.json()["code"] == "FORBIDDEN"
                finally:
                    await expired_client.aclose()
                    await disabled_client.aclose()

                assert _snapshot()[0] == before_counts
                assert _room_row(room_id) == before_room
                assert _seat_row(seat_id) == before_seat
                assert _reservation_row(reservation_id) == before_res

                # 管理端字段白名单：伪造身份、角色与未知字段都不进入业务。
                forged_payloads = [
                    ("POST", "/api/admin/rooms", {
                        "name": f"M61伪造室-{scenario['suffix']}",
                        "building": scenario["building"], "floor": 8,
                        "reason": "字段白名单测试", "operator_id": 1, "role": "ADMIN",
                        "seats": [{"seat_number": "F01", "position_x": 0, "position_y": 0}],
                        "schedules": [],
                    }),
                    ("PATCH", f"/api/admin/seats/{seat_id}", {
                        "changes": {"status": "MAINTENANCE"},
                        "expected": {"status": "ACTIVE"},
                        "reason": "字段白名单测试", "operator_id": 1,
                    }),
                    ("PATCH", f"{USERS_PATH}/{student_id}", {
                        "restricted_until": _at(DAY2, 10).isoformat(),
                        "expected_updated_at": expected_updated.isoformat(),
                        "reason": "字段白名单测试", "role": "ADMIN",
                    }),
                ]
                for method, path, payload in forged_payloads:
                    response = await call(admin_client, method, path, payload)
                    assert response.status_code == 422
                    assert response.json()["code"] == "VALIDATION_ERROR"
                assert _snapshot()[0] == before_counts
                assert _seat_row(seat_id) == before_seat
                with database.transaction("test") as conn:
                    assert conn.execute(
                        "SELECT role FROM users WHERE id = %s", (student_id,),
                    ).fetchone()[0] == "STUDENT"

                # 同源写防护：未认证仍先返回 401；错误 Origin 拒绝，匹配 Origin 允许。
                anonymous_evil = await call(anonymous, "PATCH", f"/api/admin/rooms/{room_id}", {
                    "changes": {"description": "匿名跨站"},
                    "expected": {"description": "M61临时房间"},
                    "reason": "跨站测试",
                }, {"Origin": "http://evil.example"})
                assert anonymous_evil.status_code == 401
                evil = await call(admin_client, "PATCH", f"/api/admin/rooms/{room_id}", {
                    "changes": {"description": "跨站写入"},
                    "expected": {"description": "M61临时房间"},
                    "reason": "跨站测试",
                }, {"Origin": "http://evil.example"})
                assert evil.status_code == 403
                assert evil.json()["code"] == "FORBIDDEN"
                assert _room_row(room_id)[3] == "M61临时房间"
                allowed = await call(admin_client, "PATCH", f"/api/admin/rooms/{room_id}", {
                    "changes": {"description": "同源写入"},
                    "expected": {"description": "M61临时房间"},
                    "reason": "同源测试",
                }, {"Origin": "http://127.0.0.1"})
                assert allowed.status_code == 200
                assert allowed.json()["description"] == "同源写入"
                assert "password_hash" not in allowed.text
                assert "token" not in allowed.text.lower()
                assert "traceback" not in allowed.text.lower()

                listed = await call(admin_client, "GET", USERS_PATH, None)
                assert listed.status_code == 200
                for item in listed.json()["items"]:
                    assert set(item) == {
                        "id", "username", "real_name", "status", "restricted_until", "updated_at",
                    }
                assert "password_hash" not in listed.text
                assert "token" not in listed.text.lower()
            finally:
                await actor_client.aclose()
                await restricted_client.aclose()
                await admin_client.aclose()

    asyncio.run(run())


def test_admin_auth_rejects_disabled_and_expired_sessions_scenario(scenario):
    async def run():
        app_instance = create_app()
        app_instance.state.db_profile = "test"
        expired = _manual_session(scenario["user_ids"]["actor"], expired=True)
        disabled = _manual_session(scenario["user_ids"]["disabled"])
        for token in (expired, disabled):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
                headers={"Cookie": f"quietseat_session={token}"},
            ) as client:
                response = await client.get("/api/admin/rooms")
                assert response.status_code == 401
                assert response.json()["code"] == "UNAUTHENTICATED"
        disabled_login = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
        )
        async with disabled_login:
            login = await disabled_login.post(
                "/api/auth/login",
                json={"username": scenario["usernames"]["disabled"], "password": TEST_PASSWORD},
            )
            assert login.status_code == 401
    asyncio.run(run())


def test_real_db_admin_rooms_create_query_validation_and_patch(scenario):
    async def run():
        clock = {"now": _at(DAY1, 9)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            payload = {
                "name": f"竹影验收室-{scenario['suffix']}",
                "building": scenario["building"], "floor": 9,
                "description": "M61新建房间", "reason": "新增空间配置",
                "seats": [
                    {"seat_number": "Z01", "position_x": 0, "position_y": 0,
                     "rotation": 0, "has_power": True, "is_window": True, "is_quiet": False},
                    {"seat_number": "Z02", "position_x": 1, "position_y": 0,
                     "rotation": 90, "has_power": False, "is_window": False, "is_quiet": True},
                ],
                "schedules": [
                    {"weekday": 1, "open_time": "08:00", "close_time": "22:00"},
                    {"weekday": 3, "open_time": "09:00", "close_time": "21:00"},
                ],
            }
            with database.transaction("test") as conn:
                rooms_before = conn.execute("SELECT count(*) FROM study_rooms").fetchone()[0]
            created = await client.post("/api/admin/rooms", json=payload)
            assert created.status_code == 201
            body = created.json()
            room_id = body["id"]
            scenario["room_ids"].append(room_id)
            assert body["status"] == "DISABLED"
            assert body["layout_config"] == {}
            assert body["seat_count"] == 2
            assert body["maintenance_count"] == 0
            assert len(body["schedules"]) == 7
            assert body["schedules"][0] == {"weekday": 1, "open_time": "08:00", "close_time": "22:00"}
            assert body["schedules"][1] == {"weekday": 2, "open_time": None, "close_time": None}
            assert body["schedules"][2] == {"weekday": 3, "open_time": "09:00", "close_time": "21:00"}
            assert [seat["seat_number"] for seat in body["seats"]] == ["Z01", "Z02"]
            assert all(seat["status"] == "ACTIVE" for seat in body["seats"])
            z01 = body["seats"][0]["id"]
            assert body["seats"][1]["rotation"] == 90

            listed = await client.get("/api/admin/rooms", params={"q": "竹影验收室", "status": "DISABLED"})
            assert listed.status_code == 200
            assert listed.json()["total"] == 1
            assert listed.json()["page"] == 1 and listed.json()["page_size"] == 20
            assert listed.json()["items"][0]["id"] == room_id
            detail = await client.get(f"/api/admin/rooms/{room_id}")
            assert detail.status_code == 200
            assert detail.json()["seats"][0]["seat_number"] == "Z01"

            duplicate = await client.post("/api/admin/rooms", json=payload)
            assert duplicate.status_code == 409
            assert duplicate.json()["code"] == "DUPLICATE_RESOURCE"
            assert duplicate.json()["existing_id"] == room_id

            dup_seat = dict(payload)
            dup_seat["name"] = f"重复座号室-{scenario['suffix']}"
            dup_seat["seats"] = [
                {"seat_number": "Z01", "position_x": 0, "position_y": 0},
                {"seat_number": "Z01", "position_x": 1, "position_y": 0},
            ]
            assert (await client.post("/api/admin/rooms", json=dup_seat)).json()["code"] == "DUPLICATE_RESOURCE"
            dup_coord = dict(payload)
            dup_coord["name"] = f"重复坐标室-{scenario['suffix']}"
            dup_coord["seats"] = [
                {"seat_number": "Z01", "position_x": 1, "position_y": 1},
                {"seat_number": "Z02", "position_x": 1, "position_y": 1},
            ]
            assert (await client.post("/api/admin/rooms", json=dup_coord)).json()["code"] == "DUPLICATE_RESOURCE"
            dup_week = dict(payload)
            dup_week["name"] = f"重复星期室-{scenario['suffix']}"
            dup_week["seats"] = [{"seat_number": "Z01", "position_x": 0, "position_y": 0}]
            dup_week["schedules"] = [
                {"weekday": 2, "open_time": "08:00", "close_time": "22:00"},
                {"weekday": 2, "open_time": "09:00", "close_time": "21:00"},
            ]
            assert (await client.post("/api/admin/rooms", json=dup_week)).json()["code"] == "DUPLICATE_RESOURCE"

            invalid_payloads = []
            for mutate in [
                lambda p: p.update({"name": f"负坐标室-{scenario['suffix']}"}) or p["seats"][0].update({"position_x": -1}),
                lambda p: p.update({"name": f"非法旋转室-{scenario['suffix']}"}) or p["seats"][0].update({"rotation": 45}),
                lambda p: p.update({"name": f"逆序计划室-{scenario['suffix']}"}) or p["schedules"].append(
                    {"weekday": 5, "open_time": "22:00", "close_time": "08:00"}
                ),
                lambda p: p.update({"name": f"含状态室-{scenario['suffix']}", "status": "ACTIVE"}),
                lambda p: p.update({"name": f"含布局室-{scenario['suffix']}", "layout_config": {"cols": 2}}),
                lambda p: p.update({"name": f"空白原因室-{scenario['suffix']}", "reason": "   "}),
                lambda p: p.update({"name": f"空座位室-{scenario['suffix']}", "seats": []}),
            ]:
                candidate = {**payload, "seats": [dict(s) for s in payload["seats"]], "schedules": [dict(s) for s in payload["schedules"]]}
                mutate(candidate)
                invalid_payloads.append(candidate)
            for candidate in invalid_payloads:
                response = await client.post("/api/admin/rooms", json=candidate)
                assert response.status_code == 422, (candidate, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"
            with database.transaction("test") as conn:
                rooms_after_invalid = conn.execute("SELECT count(*) FROM study_rooms").fetchone()[0]
            assert rooms_after_invalid == rooms_before + 1

            # 启用、旧值冲突与重复位置修改。
            enabled = await client.patch(f"/api/admin/rooms/{room_id}", json={
                "changes": {"status": "ACTIVE"}, "expected": {"status": "DISABLED"},
                "reason": "核对配置后启用",
            })
            assert enabled.status_code == 200
            assert enabled.json()["status"] == "ACTIVE"
            stale = await client.patch(f"/api/admin/rooms/{room_id}", json={
                "changes": {"status": "DISABLED"}, "expected": {"status": "DISABLED"},
                "reason": "旧值写入",
            })
            assert stale.status_code == 409
            assert stale.json()["code"] == "STALE_WRITE"
            assert stale.json()["current"]["status"] == "ACTIVE"
            duplicate_location = await client.patch(f"/api/admin/rooms/{room_id}", json={
                "changes": {
                    "name": f"M61测试室-{scenario['suffix']}",
                    "floor": 1,
                },
                "expected": {"name": f"竹影验收室-{scenario['suffix']}", "floor": 9},
                "reason": "重复位置测试",
            })
            assert duplicate_location.status_code == 409
            assert duplicate_location.json()["code"] == "DUPLICATE_RESOURCE"
            assert duplicate_location.json()["existing_id"] == scenario["room_id"]

            # 座位设施与状态修改；停用房间仍可管理。
            seat_patch = await client.patch(f"/api/admin/seats/{z01}", json={
                "changes": {"has_power": False, "is_window": False},
                "expected": {"has_power": True, "is_window": True},
                "reason": "设施校正",
            })
            assert seat_patch.status_code == 200
            assert seat_patch.json()["has_power"] is False
            seat_ok = await client.patch(f"/api/admin/seats/{z01}", json={
                "changes": {"is_quiet": True},
                "expected": {"is_quiet": False},
                "reason": "座位修改",
            })
            assert seat_ok.status_code == 200
            stale_seat2 = await client.patch(f"/api/admin/seats/{z01}", json={
                "changes": {"is_quiet": False},
                "expected": {"is_quiet": False},
                "reason": "旧值座位测试",
            })
            assert stale_seat2.status_code == 409
            assert stale_seat2.json()["code"] == "STALE_WRITE"
            assert stale_seat2.json()["current"]["is_quiet"] is True
            disable_room = await client.patch(f"/api/admin/rooms/{room_id}", json={
                "changes": {"status": "DISABLED"}, "expected": {"status": "ACTIVE"},
                "reason": "停用房间",
            })
            assert disable_room.status_code == 200
            assert disable_room.json()["status"] == "DISABLED"
            config_disabled = await client.put(f"/api/admin/rooms/{room_id}/schedules/2", json={
                "expected": None,
                "schedule": {"open_time": "08:00", "close_time": "20:00"},
                "reason": "停用房间仍可配置",
            })
            assert config_disabled.status_code == 200
            assert config_disabled.json() == {
                "weekday": 2, "open_time": "08:00", "close_time": "20:00",
            }
    asyncio.run(run())


def test_real_db_admin_conflicts_schedules_closures_and_cancel_rebook(scenario):
    res_a1 = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 14), _at(DAY1, 16))
    res_a2 = _insert_reservation(
        scenario, "other", "A02", _at(DAY1, 12), _at(DAY1, 14),
        status="CHECKED_IN", check_in_time=_at(DAY1, 11, 55),
    )
    res_next = _insert_reservation(scenario, "actor", "A03", _at(NEXT_WEEK_TUESDAY, 14), _at(NEXT_WEEK_TUESDAY, 16))

    async def run():
        clock = {"now": _at(DAY1, 13)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            seat_a1 = scenario["seat_ids"]["A01"]
            seat_a2 = scenario["seat_ids"]["A02"]
            config = {"changes": {"status": "MAINTENANCE"}, "expected": {"status": "ACTIVE"}, "reason": "插座松动"}

            maintenance_rejected = await client.patch(f"/api/admin/seats/{seat_a1}", json=config)
            assert maintenance_rejected.status_code == 409
            detail = maintenance_rejected.json()
            assert detail["code"] == "ACTIVE_RESERVATION_CONFLICT"
            assert detail["conflict_count"] == 1 and len(detail["conflicts"]) == 1
            assert detail["conflicts"][0]["reservation_id"] == res_a1
            assert detail["conflicts"][0]["seat_number"] == "A01"
            assert detail["conflicts"][0]["status"] == "BOOKED"
            assert _seat_row(seat_a1)[0] == "ACTIVE"

            checked_in_rejected = await client.patch(f"/api/admin/seats/{seat_a2}", json=config)
            assert checked_in_rejected.status_code == 409
            assert checked_in_rejected.json()["conflict_count"] == 1
            assert _seat_row(seat_a2)[0] == "ACTIVE"

            room_disable = await client.patch(f"/api/admin/rooms/{scenario['room_id']}", json={
                "changes": {"status": "DISABLED"}, "expected": {"status": "ACTIVE"},
                "reason": "整间停用测试",
            })
            assert room_disable.status_code == 409
            assert room_disable.json()["code"] == "ACTIVE_RESERVATION_CONFLICT"
            assert room_disable.json()["conflict_count"] == 3
            assert _room_row(scenario["room_id"])[4] == "ACTIVE"

            # 单次闭馆按区间与并集检查，下一周同星期不受该次闭馆影响。
            closure = await client.post(f"/api/admin/rooms/{scenario['room_id']}/closures", json={
                "start_time": _at(DAY1, 14).isoformat(), "end_time": _at(DAY1, 16).isoformat(),
                "reason": "临时检修",
            })
            assert closure.status_code == 409
            assert closure.json()["code"] == "ACTIVE_RESERVATION_CONFLICT"
            assert closure.json()["conflict_count"] == 1
            assert closure.json()["conflicts"][0]["reservation_id"] == res_a1

            allowed_closure = await client.post(f"/api/admin/rooms/{scenario['room_id']}/closures", json={
                "start_time": _at(DAY1, 16).isoformat(), "end_time": _at(DAY1, 17).isoformat(),
                "reason": "16点后检修",
            })
            assert allowed_closure.status_code == 201
            closure_id = allowed_closure.json()["id"]
            assert allowed_closure.json()["room_id"] == scenario["room_id"]
            repeated = await client.post(f"/api/admin/rooms/{scenario['room_id']}/closures", json={
                "start_time": _at(DAY1, 16).isoformat(), "end_time": _at(DAY1, 17).isoformat(),
                "reason": "重复请求",
            })
            assert repeated.status_code == 409
            assert repeated.json()["code"] == "DUPLICATE_RESOURCE"
            assert repeated.json()["existing_id"] == closure_id
            overlapping = await client.post(f"/api/admin/rooms/{scenario['room_id']}/closures", json={
                "start_time": _at(DAY1, 16, 30).isoformat(), "end_time": _at(DAY1, 17, 30).isoformat(),
                "reason": "不同合法闭馆",
            })
            assert overlapping.status_code == 201
            next_week_closure = await client.post(f"/api/admin/rooms/{scenario['room_id']}/closures", json={
                "start_time": _at(DAY1, 10).isoformat(), "end_time": _at(DAY1, 11).isoformat(),
                "reason": "同日上午闭馆",
            })
            assert next_week_closure.status_code == 201
            listed_closures = await client.get(f"/api/admin/rooms/{scenario['room_id']}/closures", params={
                "from": DAY1.isoformat(), "to": DAY1.isoformat(),
            })
            assert listed_closures.status_code == 200
            assert listed_closures.json()["total"] == 3

            # 周计划缩短必须检查未来其他周的同星期预约。
            shorten_conflict = await client.put(f"/api/admin/rooms/{scenario['room_id']}/schedules/2", json={
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "15:00"},
                "reason": "提前闭馆",
            })
            assert shorten_conflict.status_code == 409
            assert shorten_conflict.json()["code"] == "ACTIVE_RESERVATION_CONFLICT"
            conflict_ids = {row["reservation_id"] for row in shorten_conflict.json()["conflicts"]}
            assert {res_a1, res_next} <= conflict_ids
            assert res_a2 not in conflict_ids
            with database.transaction("test") as conn:
                schedule = conn.execute(
                    "SELECT to_char(open_time, 'HH24:MI'), to_char(close_time, 'HH24:MI')"
                    " FROM room_schedules WHERE room_id = %s AND weekday = 2",
                    (scenario["room_id"],),
                ).fetchone()
            assert schedule == ("08:00", "22:00")

            other_weekday = await client.put(f"/api/admin/rooms/{scenario['room_id']}/schedules/3", json={
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "15:00"},
                "reason": "周三提前闭馆",
            })
            assert other_weekday.status_code == 200
            other_room_schedule = await client.put(f"/api/admin/rooms/{scenario['room2_id']}/schedules/2", json={
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "15:00"},
                "reason": "其他房间周一测试",
            })
            assert other_room_schedule.status_code == 200
            boundary_day_schedule = await client.put(f"/api/admin/rooms/{scenario['room_id']}/schedules/2", json={
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "16:00"},
                "reason": "边界测试",
            })
            assert boundary_day_schedule.status_code == 200
            assert boundary_day_schedule.json()["close_time"] == "16:00"
            restore_schedule = await client.put(f"/api/admin/rooms/{scenario['room_id']}/schedules/2", json={
                "expected": {"open_time": "08:00", "close_time": "16:00"},
                "schedule": {"open_time": "08:00", "close_time": "22:00"},
                "reason": "恢复计划",
            })
            assert restore_schedule.status_code == 200

            # 已签到不可管理取消。
            checked_in_cancel = await client.post(
                f"/api/admin/reservations/{res_a2}/cancel",
                json={"reason": "强行取消已签到", "expected_status": "BOOKED"},
            )
            assert checked_in_cancel.status_code == 409
            assert checked_in_cancel.json()["code"] == "RESERVATION_STATE_CONFLICT"
            assert _reservation_row(res_a2)[0] == "CHECKED_IN"

            # 取消学生甲预约后，学生乙重新抢座，重新确认维修必须再次被拒。
            cancel_a = await client.post(
                f"/api/admin/reservations/{res_a1}/cancel",
                json={"reason": "已沟通改座", "expected_status": "BOOKED"},
            )
            assert cancel_a.status_code == 200
            assert cancel_a.json()["status"] == "CANCELLED"
            assert cancel_a.json()["cancel_reason"] == "已沟通改座"
            retry = await client.patch(f"/api/admin/seats/{seat_a1}", json=config)
            assert retry.status_code == 200
            assert retry.json()["status"] == "MAINTENANCE"
            restored = await client.patch(f"/api/admin/seats/{seat_a1}", json={
                "changes": {"status": "ACTIVE"}, "expected": {"status": "MAINTENANCE"},
                "reason": "设备恢复",
            })
            assert restored.status_code == 200
            res_b = reservation_service.create_reservation(
                scenario["user_ids"]["other"], seat_a1, _at(DAY1, 14), _at(DAY1, 16),
                now=BOOK_NOW, profile="test",
            )
            reconfirm = await client.patch(f"/api/admin/seats/{seat_a1}", json=config)
            assert reconfirm.status_code == 409
            assert reconfirm.json()["code"] == "ACTIVE_RESERVATION_CONFLICT"
            assert reconfirm.json()["conflicts"][0]["reservation_id"] == res_b["id"]
            with database.transaction("test") as conn:
                active = conn.execute(
                    "SELECT id, user_id, status FROM reservations"
                    " WHERE seat_id = %s AND status IN ('BOOKED', 'CHECKED_IN')",
                    (seat_a1,),
                ).fetchall()
                seat_status = conn.execute(
                    "SELECT status FROM seats WHERE id = %s", (seat_a1,),
                ).fetchone()[0]
            assert active == [(res_b["id"], scenario["user_ids"]["other"], "BOOKED")]
            assert seat_status == "ACTIVE"
    asyncio.run(run())


def test_admin_seat_restore_semantics_does_not_reject_existing_records(scenario):
    res = _insert_reservation(scenario, "actor", "A05", _at(DAY2, 16), _at(DAY2, 17))
    async def run():
        clock = {"now": _at(DAY1, 9)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            restored = await client.patch(f"/api/admin/seats/{scenario['seat_ids']['A05']}", json={
                "changes": {"status": "ACTIVE"},
                "expected": {"status": "DISABLED"},
                "reason": "恢复座位",
            })
            assert restored.status_code == 200
            assert restored.json()["status"] == "ACTIVE"
            assert _reservation_row(res)[0] == "BOOKED"
    asyncio.run(run())


def test_admin_room_disable_conflict_details_cap_ten(scenario):
    ids = []
    for index in range(12):
        day = DAY1 + timedelta(days=index // 2)
        start_hour = 8 if index % 2 == 0 else 10
        seat = ("A01", "A02", "A03")[index % 3]
        ids.append(_insert_reservation(
            scenario, "actor", seat,
            _at(day, start_hour), _at(day, start_hour + 1),
        ))
    async def run():
        clock = {"now": _at(DAY1, 7)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            response = await client.patch(f"/api/admin/rooms/{scenario['room_id']}", json={
                "changes": {"status": "DISABLED"},
                "expected": {"status": "ACTIVE"},
                "reason": "整间停用测试",
            })
            assert response.status_code == 409
            body = response.json()
            assert body["code"] == "ACTIVE_RESERVATION_CONFLICT"
            assert body["conflict_count"] == 12
            assert len(body["conflicts"]) == 10
            assert [row["reservation_id"] for row in body["conflicts"]] == ids[:10]
    asyncio.run(run())


def test_real_db_admin_users_restriction_and_unlock(scenario):
    res = _insert_reservation(scenario, "actor", "A01", _at(DAY2, 14), _at(DAY2, 15))
    no_show_ids = []
    for offset, day in enumerate((date(2026, 12, 20), date(2026, 12, 21), date(2026, 12, 22))):
        rid = _insert_reservation(
            scenario, "actor", "A02", _at(day, 14), _at(day, 15), status="NO_SHOW",
        )
        no_show_ids.append(rid)
        with database.transaction("test") as conn:
            bind_system(conn)
            conn.execute(
                "INSERT INTO violations (reservation_id, type, created_at)"
                " VALUES (%s, 'NO_SHOW', %s)",
                (rid, _at(date(2026, 12, 30), 10 + offset)),
            )
    async def run():
        clock = {"now": _at(DAY1, 9)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            actor_id = scenario["user_ids"]["actor"]
            admin_id = scenario["user_ids"]["admin1"]
            with database.transaction("test") as conn:
                updated = conn.execute(
                    "SELECT updated_at FROM users WHERE id = %s", (actor_id,),
                ).fetchone()[0]
            listed = await client.get(USERS_PATH, params={"q": scenario["usernames"]["actor"]})
            assert listed.status_code == 200
            assert listed.json()["total"] == 1
            assert listed.json()["items"][0]["id"] == actor_id
            assert listed.json()["items"][0]["restricted_until"] is None

            bad_target = await client.patch(f"{USERS_PATH}/{admin_id}", json={
                "restricted_until": _at(DAY2, 10).isoformat(),
                "expected_updated_at": updated.isoformat(),
                "reason": "不应修改管理员",
            })
            assert bad_target.status_code == 404
            assert bad_target.json()["code"] == "NOT_FOUND"
            extra = await client.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": _at(DAY2, 10).isoformat(),
                "expected_updated_at": updated.isoformat(),
                "reason": "额外字段测试", "status": "DISABLED",
            })
            assert extra.status_code == 422
            past = await client.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": _at(DAY1, 9).isoformat(),
                "expected_updated_at": updated.isoformat(),
                "reason": "过去时间测试",
            })
            assert past.status_code == 422
            assert past.json()["code"] == "VALIDATION_ERROR"

            restricted = await client.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": _at(DAY2, 10).isoformat(),
                "expected_updated_at": updated.isoformat(),
                "reason": "违约复核",
            })
            assert restricted.status_code == 200
            assert restricted.json()["restricted_until"] is not None
            with database.transaction("test") as conn:
                violations_after_restrict = conn.execute(
                    "SELECT count(*) FROM violations WHERE reservation_id = ANY(%s)",
                    (no_show_ids + [res],),
                ).fetchone()[0]
                row = conn.execute(
                    "SELECT status, restricted_until, updated_at FROM users WHERE id = %s",
                    (actor_id,),
                ).fetchone()
            assert violations_after_restrict == 3
            assert row[0] == "ACTIVE" and row[1] is not None

            stale = await client.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": None,
                "expected_updated_at": updated.isoformat(),
                "reason": "旧值解除",
            })
            assert stale.status_code == 409
            assert stale.json()["code"] == "STALE_WRITE"
            assert "restricted_until" in stale.json()["current"]

            released = await client.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": None,
                "expected_updated_at": row[2].isoformat(),
                "reason": "人工复核解除",
            })
            assert released.status_code == 200
            assert released.json()["restricted_until"] is None
            with database.transaction("test") as conn:
                violations_after_release = conn.execute(
                    "SELECT count(*) FROM violations WHERE reservation_id = ANY(%s)",
                    (no_show_ids + [res],),
                ).fetchone()[0]
                active_res = conn.execute(
                    "SELECT status FROM reservations WHERE id = %s", (res,),
                ).fetchone()[0]
            assert violations_after_release == 3
            assert active_res == "BOOKED"

            repeated_scan = expiry_service.process_expired_reservations(
                now=_at(DAY2, 11), user_id=actor_id, profile="test",
            )
            assert repeated_scan["no_show_count"] == 0
            assert repeated_scan["restricted_count"] == 0
            with database.transaction("test") as conn:
                user_after_scan = conn.execute(
                    "SELECT restricted_until FROM users WHERE id = %s", (actor_id,),
                ).fetchone()[0]
                violations_after_scan = conn.execute(
                    "SELECT count(*) FROM violations WHERE reservation_id = ANY(%s)",
                    (no_show_ids + [res],),
                ).fetchone()[0]
            assert user_after_scan is None
            assert violations_after_scan == 3
    asyncio.run(run())


def test_real_db_admin_reservations_query_and_cancel_semantics(scenario):
    res_booked = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 8), _at(DAY1, 9))
    res_cancelled = _insert_reservation(
        scenario, "actor", "A02", _at(DAY1, 9), _at(DAY1, 10),
        status="CANCELLED", cancelled_at=_at(DAY1, 7), cancel_reason="先前取消",
    )
    res_checked = _insert_reservation(
        scenario, "other", "A01", _at(DAY1, 10), _at(DAY1, 11),
        status="CHECKED_IN", check_in_time=_at(DAY1, 9, 55),
    )
    res_completed = _insert_reservation(
        scenario, "other", "A02", _at(DAY2, 14), _at(DAY2, 15),
        status="COMPLETED", check_in_time=_at(DAY2, 13, 55), check_out_time=_at(DAY2, 14, 30),
    )
    res_pending = _insert_reservation(scenario, "actor", "A03", _at(DAY2, 14), _at(DAY2, 15))
    res_near = _insert_reservation(scenario, "other", "B01", _at(DAY3, 10), _at(DAY3, 11))
    res_overdue = _insert_reservation(scenario, "actor", "B01", _at(DAY3, 14), _at(DAY3, 15))
    async def run():
        clock = {"now": _at(DAY1, 7, 30)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            by_date = await client.get("/api/admin/reservations", params={"date": DAY1.isoformat()})
            assert by_date.status_code == 200
            assert by_date.json()["total"] == 3
            assert by_date.json()["page"] == 1 and by_date.json()["page_size"] == 20
            assert [item["id"] for item in by_date.json()["items"]] == [res_checked, res_cancelled, res_booked]
            by_room = await client.get("/api/admin/reservations", params={"room_id": scenario["room2_id"]})
            assert {item["id"] for item in by_room.json()["items"]} == {res_near, res_overdue}
            by_seat = await client.get("/api/admin/reservations", params={"seat_id": scenario["seat_ids"]["A01"]})
            assert {item["id"] for item in by_seat.json()["items"]} == {res_booked, res_checked}
            by_status = await client.get("/api/admin/reservations", params={
                "status": "BOOKED", "q": "M61临时",
            })
            assert {item["id"] for item in by_status.json()["items"]} == {
                res_booked, res_pending, res_near, res_overdue,
            }
            by_user = await client.get("/api/admin/reservations", params={"user_id": scenario["user_ids"]["other"]})
            assert {item["id"] for item in by_user.json()["items"]} == {res_checked, res_completed, res_near}
            by_q = await client.get("/api/admin/reservations", params={"q": scenario["usernames"]["actor"]})
            assert by_q.json()["total"] == 4
            page1 = await client.get(
                "/api/admin/reservations", params={"page": 1, "page_size": 2, "q": "M61临时"},
            )
            page2 = await client.get(
                "/api/admin/reservations", params={"page": 2, "page_size": 2, "q": "M61临时"},
            )
            all_items = await await_all(client, page_size=2, q="M61临时")
            all_ids = [item["id"] for item in all_items]
            assert len(all_ids) == 7 and len(set(all_ids)) == 7
            keys = [(item["start_time"], item["id"]) for item in all_items]
            assert keys == sorted(keys, key=lambda key: (datetime.fromisoformat(key[0]), key[1]), reverse=True)
            assert page1.json()["total"] == page2.json()["total"] == 7
            empty = await client.get("/api/admin/reservations", params={"date": "2027-01-10"})
            assert empty.status_code == 200
            assert empty.json()["items"] == [] and empty.json()["total"] == 0
            for params in ({"date": "bad"}, {"status": "UNKNOWN"}, {"page": 0}, {"page_size": 101}):
                bad = await client.get("/api/admin/reservations", params=params)
                assert bad.status_code == 422
                assert bad.json()["code"] == "VALIDATION_ERROR"

            blank_reason = await client.post(
                f"/api/admin/reservations/{res_booked}/cancel",
                json={"reason": "   ", "expected_status": "BOOKED"},
            )
            assert blank_reason.status_code == 422
            wrong_expected = await client.post(
                f"/api/admin/reservations/{res_booked}/cancel",
                json={"reason": "状态不符", "expected_status": "CHECKED_IN"},
            )
            assert wrong_expected.status_code == 422
            extra_field = await client.post(
                f"/api/admin/reservations/{res_booked}/cancel",
                json={"reason": "额外字段", "expected_status": "BOOKED", "operator_id": 1},
            )
            assert extra_field.status_code == 422
            missing = await client.post(
                "/api/admin/reservations/999999/cancel",
                json={"reason": "不存在", "expected_status": "BOOKED"},
            )
            assert missing.status_code == 404

            cancelled = await client.post(
                f"/api/admin/reservations/{res_booked}/cancel",
                json={"reason": "已沟通取消", "expected_status": "BOOKED"},
            )
            assert cancelled.status_code == 200
            body = cancelled.json()
            assert body["status"] == "CANCELLED"
            assert body["cancel_reason"] == "已沟通取消"
            assert datetime.fromisoformat(body["cancelled_at"]) == _at(DAY1, 7, 30)
            first_row = _reservation_row(res_booked)
            assert first_row[0] == "CANCELLED"

            clock["now"] = _at(DAY1, 8, 30)
            repeated = await client.post(
                f"/api/admin/reservations/{res_booked}/cancel",
                json={"reason": "重复取消新原因", "expected_status": "BOOKED"},
            )
            assert repeated.status_code == 200
            assert repeated.json()["cancel_reason"] == "已沟通取消"
            assert datetime.fromisoformat(repeated.json()["cancelled_at"]) == _at(DAY1, 7, 30)
            assert _reservation_row(res_booked) == first_row

            for terminal_id in (res_checked, res_completed):
                rejected = await client.post(
                    f"/api/admin/reservations/{terminal_id}/cancel",
                    json={"reason": "终态测试", "expected_status": "BOOKED"},
                )
                assert rejected.status_code == 409
                assert rejected.json()["code"] == "RESERVATION_STATE_CONFLICT"

            clock["now"] = _at(DAY2, 14, 15)
            overdue = await client.post(
                f"/api/admin/reservations/{res_pending}/cancel",
                json={"reason": "截止边界", "expected_status": "BOOKED"},
            )
            assert overdue.status_code == 409
            assert overdue.json()["code"] == "RESERVATION_STATE_CONFLICT"
            assert "待结算" in overdue.json()["message"]
            assert _reservation_row(res_pending)[0] == "BOOKED"

            # 截止前最后一秒允许取消边界。
            clock["now"] = _at(DAY3, 10, 14, 59)
            boundary_ok = await client.post(
                f"/api/admin/reservations/{res_near}/cancel",
                json={"reason": "截止前取消", "expected_status": "BOOKED"},
            )
            assert boundary_ok.status_code == 200
            assert boundary_ok.json()["status"] == "CANCELLED"

            # 超过截止的另一个预约保持原状态，管理取消失败不会触发全库过期扫描。
            clock["now"] = _at(DAY3, 14, 15)
            overdue_rejected = await client.post(
                f"/api/admin/reservations/{res_overdue}/cancel",
                json={"reason": "过期待结算", "expected_status": "BOOKED"},
            )
            assert overdue_rejected.status_code == 409
            assert _reservation_row(res_overdue)[0] == "BOOKED"
    asyncio.run(run())


async def await_all(client, page_size: int, q: str | None = None):
    page = 1
    items = []
    while True:
        params = {"page": page, "page_size": page_size}
        if q is not None:
            params["q"] = q
        response = await client.get("/api/admin/reservations", params=params)
        assert response.status_code == 200
        body = response.json()
        items.extend(body["items"])
        if len(items) >= body["total"] or not body["items"]:
            return items
        page += 1



def test_real_db_admin_date_query_bounds_and_calendar_edges(scenario):
    same_day_id = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 10), _at(DAY1, 11))
    cross_year_id = _insert_reservation(
        scenario, "other", "A02", _at(date(2026, 12, 31), 10), _at(date(2026, 12, 31), 11),
    )
    # 独立归属干扰：另一房间在相同日期、跨年与下一日均有合法预约，日期查询必须限定到目标房间。
    other_room_same_day = _insert_reservation(
        scenario, "actor", "B01", _at(DAY1, 12), _at(DAY1, 13),
    )
    other_room_cross_year = _insert_reservation(
        scenario, "other", "B01", _at(date(2026, 12, 31), 12), _at(date(2026, 12, 31), 13),
    )
    other_room_next_day = _insert_reservation(
        scenario, "actor", "B01", _at(date(2027, 1, 1), 12), _at(date(2027, 1, 1), 13),
    )

    async def run():
        clock = {"now": _at(DAY1, 9)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            room_id = scenario["room_id"]
            room2_id = scenario["room2_id"]
            normal = await client.get(
                "/api/admin/reservations", params={"date": DAY1.isoformat(), "room_id": room_id},
            )
            assert normal.status_code == 200
            assert normal.json()["total"] == 1 and normal.json()["items"][0]["id"] == same_day_id
            cross_year = await client.get(
                "/api/admin/reservations", params={"date": "2026-12-31", "room_id": room_id},
            )
            assert cross_year.status_code == 200
            assert cross_year.json()["total"] == 1
            assert cross_year.json()["items"][0]["id"] == cross_year_id
            next_year = await client.get(
                "/api/admin/reservations", params={"date": "2027-01-01", "room_id": room_id},
            )
            assert next_year.status_code == 200
            assert next_year.json()["total"] == 0 and next_year.json()["items"] == []
            leap_day = await client.get(
                "/api/admin/reservations", params={"date": "2028-02-29", "room_id": room_id},
            )
            assert leap_day.status_code == 200 and leap_day.json()["total"] == 0
            max_supported = await client.get(
                "/api/admin/reservations", params={"date": "9999-12-30", "room_id": room_id},
            )
            assert max_supported.status_code == 200 and max_supported.json()["total"] == 0
            other_same_day = await client.get(
                "/api/admin/reservations", params={"date": DAY1.isoformat(), "room_id": room2_id},
            )
            assert other_same_day.status_code == 200
            assert other_same_day.json()["total"] == 1
            assert other_same_day.json()["items"][0]["id"] == other_room_same_day
            other_cross_year = await client.get(
                "/api/admin/reservations", params={"date": "2026-12-31", "room_id": room2_id},
            )
            assert other_cross_year.status_code == 200
            assert other_cross_year.json()["total"] == 1
            assert other_cross_year.json()["items"][0]["id"] == other_room_cross_year
            other_next_day = await client.get(
                "/api/admin/reservations", params={"date": "2027-01-03", "room_id": room2_id},
            )
            assert other_next_day.status_code == 200 and other_next_day.json()["total"] == 0
            other_next_year_data = await client.get(
                "/api/admin/reservations", params={"date": "2027-01-01", "room_id": room2_id},
            )
            assert other_next_year_data.status_code == 200
            assert other_next_year_data.json()["total"] == 1
            assert other_next_year_data.json()["items"][0]["id"] == other_room_next_day
            other_leap_day = await client.get(
                "/api/admin/reservations", params={"date": "2028-02-29", "room_id": room2_id},
            )
            assert other_leap_day.status_code == 200 and other_leap_day.json()["total"] == 0
            for bad_date in ("9999-12-31", "2027-02-29", "2026-13-01", "2027-01-32", "not-a-date"):
                response = await client.get(
                    "/api/admin/reservations", params={"date": bad_date, "room_id": room_id},
                )
                assert response.status_code == 422, (bad_date, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"

            created_dec = await client.post(f"/api/admin/rooms/{room_id}/closures", json={
                "start_time": "2026-12-31T18:00:00+08:00",
                "end_time": "2026-12-31T19:00:00+08:00",
                "reason": "跨年边界测试",
            })
            assert created_dec.status_code == 201
            created_leap = await client.post(f"/api/admin/rooms/{room_id}/closures", json={
                "start_time": "2028-02-29T10:00:00+08:00",
                "end_time": "2028-02-29T11:00:00+08:00",
                "reason": "闰日边界测试",
            })
            assert created_leap.status_code == 201

            normal_list = await client.get(f"/api/admin/rooms/{room_id}/closures", params={
                "from": "2027-01-01", "to": "2027-01-31",
            })
            assert normal_list.status_code == 200 and normal_list.json()["total"] == 0
            cross_list = await client.get(f"/api/admin/rooms/{room_id}/closures", params={
                "from": "2026-12-31", "to": "2027-01-01",
            })
            assert cross_list.status_code == 200 and cross_list.json()["total"] == 1
            leap_list = await client.get(f"/api/admin/rooms/{room_id}/closures", params={
                "from": "2028-02-29", "to": "2028-02-29",
            })
            assert leap_list.status_code == 200 and leap_list.json()["total"] == 1
            max_closure = await client.get(f"/api/admin/rooms/{room_id}/closures", params={
                "from": "2026-01-01", "to": "9999-12-30",
            })
            assert max_closure.status_code == 200 and max_closure.json()["total"] == 2
            bad_ranges = [
                {"from": "2026-01-01", "to": "9999-12-31"},
                {"from": "9999-12-31", "to": "9999-12-31"},
                {"from": "2027-02-29", "to": "2027-03-01"},
                {"from": "2027-01-02", "to": "2027-01-01"},
                {"from": "2027-01-01"},
                {"to": "2027-01-01"},
            ]
            for params in bad_ranges:
                response = await client.get(f"/api/admin/rooms/{room_id}/closures", params=params)
                assert response.status_code == 422, (params, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"
    asyncio.run(run())


def test_real_db_admin_write_json_strict_types_and_db_bounds(scenario):
    async def run():
        clock = {"now": _at(DAY1, 9)}
        async with _make_app(clock) as client:
            await _login(client, scenario["usernames"]["admin1"])
            with database.transaction("test") as conn:
                rooms_before = conn.execute("SELECT count(*) FROM study_rooms").fetchone()[0]
                closures_before = conn.execute("SELECT count(*) FROM room_closures").fetchone()[0]
                updated = conn.execute(
                    "SELECT updated_at FROM users WHERE id = %s", (scenario["user_ids"]["actor"],),
                ).fetchone()[0]

            def payload(name):
                return {
                    "name": name,
                    "building": scenario["building"], "floor": 9,
                    "reason": "严格类型测试",
                    "seats": [{
                        "seat_number": "S01", "position_x": 0, "position_y": 0,
                        "rotation": 0, "has_power": True, "is_window": False, "is_quiet": False,
                    }],
                    "schedules": [{"weekday": 1, "open_time": "08:00", "close_time": "20:00"}],
                }

            invalid_mutations = [
                ("坐标布尔", lambda p: p["seats"][0].update({"position_x": True})),
                ("坐标上溢", lambda p: p["seats"][0].update({"position_x": 2147483648})),
                ("y 上溢", lambda p: p["seats"][0].update({"position_y": 2147483648})),
                ("坐标负数", lambda p: p["seats"][0].update({"position_y": -1})),
                ("旋转布尔", lambda p: p["seats"][0].update({"rotation": True})),
                ("旋转字符串", lambda p: p["seats"][0].update({"rotation": "90"})),
                ("设施数字", lambda p: p["seats"][0].update({"has_power": 1})),
                ("设施字符串", lambda p: p["seats"][0].update({"is_window": "false"})),
                ("楼层上溢", lambda p: p.update({"floor": 32768})),
                ("楼层下溢", lambda p: p.update({"floor": -32769})),
                ("楼层布尔", lambda p: p.update({"floor": True})),
                ("星期布尔", lambda p: p["schedules"][0].update({"weekday": True})),
                ("星期字符串", lambda p: p["schedules"][0].update({"weekday": "1"})),
                ("开放时间数字", lambda p: p["schedules"][0].update({"open_time": 8})),
            ]
            for label, mutate in invalid_mutations:
                candidate = payload(f"M61严格类型-{label}-{scenario['suffix']}")
                mutate(candidate)
                response = await client.post("/api/admin/rooms", json=candidate)
                assert response.status_code == 422, (label, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"
            with database.transaction("test") as conn:
                rooms_after_invalid = conn.execute("SELECT count(*) FROM study_rooms").fetchone()[0]
            assert rooms_after_invalid == rooms_before

            boundary = payload(f"M61边界房间-{scenario['suffix']}")
            boundary["floor"] = -32768
            boundary["seats"][0]["position_x"] = 2147483647
            boundary["seats"][0]["has_power"] = True
            created = await client.post("/api/admin/rooms", json=boundary)
            assert created.status_code == 201, created.text
            created_id = created.json()["id"]
            scenario["room_ids"].append(created_id)
            seat_id = created.json()["seats"][0]["id"]
            ok_floor = await client.patch(f"/api/admin/rooms/{scenario['room_id']}", json={
                "changes": {"floor": 32767}, "expected": {"floor": 1}, "reason": "楼层上界",
            })
            assert ok_floor.status_code == 200
            back_floor = await client.patch(f"/api/admin/rooms/{scenario['room_id']}", json={
                "changes": {"floor": 1}, "expected": {"floor": 32767}, "reason": "恢复楼层",
            })
            assert back_floor.status_code == 200

            bad_patches = [
                ("PATCH", f"/api/admin/rooms/{scenario['room_id']}", {
                    "changes": {"floor": 32768}, "expected": {"floor": 1}, "reason": "越界",
                }),
                ("PATCH", f"/api/admin/rooms/{scenario['room_id']}", {
                    "changes": {"floor": True}, "expected": {"floor": 1}, "reason": "布尔楼层",
                }),
                ("PATCH", f"/api/admin/seats/{seat_id}", {
                    "changes": {"has_power": 1}, "expected": {"has_power": True}, "reason": "数字设施",
                }),
                ("PATCH", f"/api/admin/seats/{seat_id}", {
                    "changes": {"is_quiet": "false"}, "expected": {"is_quiet": False}, "reason": "字符串设施",
                }),
                ("PUT", f"/api/admin/rooms/{scenario['room_id']}/schedules/2", {
                    "expected": {"open_time": "08:00", "close_time": "22:00"},
                    "schedule": {"open_time": 8, "close_time": "20:00"}, "reason": "数字时段",
                }),
                ("PUT", f"/api/admin/rooms/{scenario['room_id']}/schedules/{scenario['room_id']}", {
                    "expected": None, "schedule": None, "reason": "错误路径",
                }),
            ]
            for method, path, body in bad_patches:
                response = await client.request(method, path, json=body)
                assert response.status_code == 422, (path, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"

            closure_path = f"/api/admin/rooms/{scenario['room_id']}/closures"
            bad_closures = [
                {"start_time": 1700000000, "end_time": 1700003600, "reason": "数字时间戳"},
                {"start_time": "2027-01-05T10:00:00", "end_time": "2027-01-05T11:00:00+08:00", "reason": "无偏移"},
                {"start_time": "2027-01-05T10:00:00+08:00", "end_time": 1700003600, "reason": "结束数字"},
                {"start_time": "2027-01-05T10:00:00+08:00", "end_time": "2027-01-05T11:00:00", "reason": "结束无偏移"},
            ]
            for body in bad_closures:
                response = await client.post(closure_path, json=body)
                assert response.status_code == 422, (body, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"
            with database.transaction("test") as conn:
                closures_after = conn.execute("SELECT count(*) FROM room_closures").fetchone()[0]
            assert closures_after == closures_before
            valid_closure = await client.post(closure_path, json={
                "start_time": "2028-02-29T10:00:00+08:00",
                "end_time": "2028-02-29T11:00:00+08:00",
                "reason": "字符串偏移时间",
            })
            assert valid_closure.status_code == 201, valid_closure.text

            actor_id = scenario["user_ids"]["actor"]
            user_path = f"{USERS_PATH}/{actor_id}"
            bad_users = [
                {"restricted_until": int(_at(DAY2, 10).timestamp()),
                 "expected_updated_at": updated.isoformat(), "reason": "数字限制时间"},
                {"restricted_until": None,
                 "expected_updated_at": int(updated.timestamp()), "reason": "数字旧值"},
                {"restricted_until": "2027-01-06T10:00:00",
                 "expected_updated_at": updated.isoformat(), "reason": "无偏移限制时间"},
                {"restricted_until": None,
                 "expected_updated_at": "2027-01-05T10:00:00", "reason": "无偏移旧值"},
            ]
            for body in bad_users:
                response = await client.patch(user_path, json=body)
                assert response.status_code == 422, (body, response.status_code, response.text)
                assert response.json()["code"] == "VALIDATION_ERROR"
            with database.transaction("test") as conn:
                after_user = conn.execute(
                    "SELECT restricted_until, updated_at FROM users WHERE id = %s", (actor_id,),
                ).fetchone()
            assert after_user == (None, updated)
    asyncio.run(run())

def test_real_db_admin_context_transaction_local_and_no_audit_writes(scenario):
    baseline_marker = f"m62-baseline-{uuid.uuid4().hex}"
    baseline_reason = "既有审计基线夹具"
    with database.transaction("test") as conn:
        baseline_id = conn.execute(
            "INSERT INTO audit_logs (operator_id, operation, table_name, record_id,"
            " old_data, new_data, reason)"
            " VALUES (NULL, 'INSERT', 'reservations', %s, NULL, '{}'::jsonb, %s) RETURNING id",
            (baseline_marker, baseline_reason),
        ).fetchone()[0]
    try:
        with database.transaction("test") as conn:
            before_rows = conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason, created_at FROM audit_logs ORDER BY id"
            ).fetchall()
        before_ids = {row[0] for row in before_rows}
        baseline_row = next(row for row in before_rows if row[0] == baseline_id)
        assert baseline_row[1] is None and baseline_row[4] == baseline_marker
        assert baseline_row[7] == baseline_reason and len(before_rows) >= 1
        url = database.resolve_database_url("test")
        with psycopg.connect(url) as conn:
            with conn.transaction():
                admin_repository.set_write_context(conn, 42, "上下文提交测试")
                assert conn.execute(
                    "SELECT current_setting('quietseat.operator_id', true),"
                    " current_setting('quietseat.audit_reason', true)"
                ).fetchone() == ("42", "上下文提交测试")
            with conn.transaction():
                after_commit = conn.execute(
                    "SELECT current_setting('quietseat.operator_id', true),"
                    " current_setting('quietseat.audit_reason', true)"
                ).fetchone()
                assert after_commit in ((None, None), ("", ""))
            with pytest.raises(psycopg.Error):
                with conn.transaction():
                    admin_repository.set_write_context(conn, 43, "上下文回滚测试")
                    assert conn.execute(
                        "SELECT current_setting('quietseat.operator_id', true)"
                    ).fetchone()[0] == "43"
                    conn.execute("SELECT 1 / 0")
        with psycopg.connect(url) as conn:
            with conn.transaction():
                after_rollback = conn.execute(
                    "SELECT current_setting('quietseat.operator_id', true),"
                    " current_setting('quietseat.audit_reason', true)"
                ).fetchone()
                assert after_rollback in ((None, None), ("", ""))
        with database.transaction("test") as conn:
            triggers = {row[0] for row in conn.execute(
                "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
            ).fetchall()}
            assert triggers == {
                "reservations_state_guard", "reservations_updated_at", "users_updated_at",
                "audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
                "audit_room_closures", "audit_reservations", "audit_violations",
            }
            unaudited = conn.execute(
                "SELECT c.relname, t.tgname FROM pg_trigger t"
                " JOIN pg_class c ON c.oid = t.tgrelid"
                " WHERE NOT t.tgisinternal AND c.relname IN ('sessions', 'audit_logs')"
            ).fetchall()
            assert unaudited == []
            after_rows = conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason, created_at FROM audit_logs ORDER BY id"
            ).fetchall()
            new_rows = [row for row in after_rows if row[0] not in before_ids]
            assert new_rows == []
            assert len(after_rows) == len(before_rows)
            assert after_rows == before_rows
            assert next(row for row in after_rows if row[0] == baseline_id) == baseline_row
            assert not any(row[1] in (42, 43) for row in new_rows)
    finally:
        with database.transaction("test") as conn:
            purge_audit_logs(conn, audit_ids=[baseline_id])
