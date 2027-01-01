from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import psycopg
import pytest

from app import database
from app.api import statistics as statistics_api
from app.main import create_app
from app.repositories import statistics as statistics_repository
from app.services import auth as auth_service
from app.services import statistics as service_module
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

TEST_PASSWORD = "M72-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
A16_DATE = date(2026, 12, 30)
A16_NOW = datetime(2026, 12, 30, 15, 30, tzinfo=SHANGHAI)
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES}
        triggers = conn.execute(
            "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid"
            " JOIN pg_namespace n ON n.oid=c.relnamespace"
            " WHERE n.nspname='public' AND NOT t.tgisinternal"
        ).fetchone()[0]
        views = conn.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace"
            " WHERE n.nspname='public' AND c.relkind='v' AND c.relname IN"
            " ('v_reservation_details','v_room_capacity','v_user_study_stats','v_daily_room_stats')"
        ).fetchone()[0]
    return counts, triggers, views


def _create_scenario():
    suffix = uuid.uuid4().hex[:8]
    marker = f"m72{suffix}"
    building = f"M72楼-{suffix}"
    user_specs = (
        ("admin", "ADMIN", "ACTIVE", None),
        ("s1", "STUDENT", "ACTIVE", None),
        ("s2", "STUDENT", "ACTIVE", None),
        ("s3", "STUDENT", "ACTIVE", None),
        ("restricted", "STUDENT", "ACTIVE", _at(date(2027, 1, 5), 10)),
        ("disabled", "STUDENT", "DISABLED", None),
    )
    usernames = {key: f"{marker}_{key}" for key, *_ in user_specs}
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, role, status, restricted_until in user_specs:
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status, restricted_until)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    usernames[key], _hash_password(TEST_PASSWORD, secrets.token_bytes(16)),
                    f"M72用户{key}", role, status, restricted_until,
                ),
            ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, status)"
            " VALUES (%s, %s, 1, 'M72 A16 固定夹具', 'ACTIVE') RETURNING id",
            (f"M72静思-{suffix}", building),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        seats = {}
        seats["A01"] = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y) VALUES (%s, 'A01', 0, 0) RETURNING id",
            (room_id,),
        ).fetchone()[0]
        seats["A02"] = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y) VALUES (%s, 'A02', 1, 0) RETURNING id",
            (room_id,),
        ).fetchone()[0]
        a16 = {}
        a16["s1_a01"] = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time)"
            " VALUES (%s, %s, %s, %s, 'CHECKED_IN', %s) RETURNING id",
            (user_ids["s1"], seats["A01"], _at(A16_DATE, 14), _at(A16_DATE, 16), _at(A16_DATE, 13, 55)),
        ).fetchone()[0]
        a16["s1_a02"] = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)"
            " VALUES (%s, %s, %s, %s, 'COMPLETED', %s, %s) RETURNING id",
            (
                user_ids["s1"], seats["A02"], _at(A16_DATE, 9, 30), _at(A16_DATE, 11),
                _at(A16_DATE, 9, 25), _at(A16_DATE, 11),
            ),
        ).fetchone()[0]
        a16["s2_a01"] = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
            " VALUES (%s, %s, %s, %s, 'NO_SHOW') RETURNING id",
            (user_ids["s2"], seats["A01"], _at(A16_DATE, 11), _at(A16_DATE, 12)),
        ).fetchone()[0]
        a16["s2_a02"] = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, cancelled_at)"
            " VALUES (%s, %s, %s, %s, 'CANCELLED', %s) RETURNING id",
            (
                user_ids["s2"], seats["A02"], _at(A16_DATE, 14), _at(A16_DATE, 16),
                _at(A16_DATE, 13, 30),
            ),
        ).fetchone()[0]
    return {
        "suffix": suffix,
        "marker": marker,
        "building": building,
        "room_a16": room_id,
        "room_ids": [room_id],
        "seat_ids": seats,
        "user_ids": user_ids,
        "all_user_ids": list(user_ids.values()),
        "usernames": usernames,
        "a16": a16,
        "next_floor": 2,
    }


def _cleanup(data: dict) -> None:
    users = data["all_user_ids"]
    building = data["building"]
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        room_ids = [row[0] for row in conn.execute(
            "SELECT id FROM study_rooms WHERE id = ANY(%s) OR building = %s",
            (data["room_ids"], building),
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
        assert after[2] == before[2]


def _make_client(clock: dict):
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    app_instance.dependency_overrides[statistics_api.clock_provider] = lambda: (lambda: clock["now"])
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1",
    ), app_instance


async def _login(client, username: str) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200, response.text


def _manual_session(user_id: int, *, expired: bool = False) -> str:
    token = "m72-" + secrets.token_urlsafe(24)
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


def _add_room(data: dict, *, seats=("A01",), schedules=None, status="ACTIVE", closures=()):
    schedules = [(wd, "08:00", "22:00") for wd in range(1, 8)] if schedules is None else schedules
    floor = data["next_floor"]
    data["next_floor"] += 1
    with database.transaction("test") as conn:
        bind_system(conn)
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, status)"
            " VALUES (%s, %s, %s, 'M72 临时测试房间', %s) RETURNING id",
            (f"M72房间-{data['suffix']}-{floor}", data["building"], floor, status),
        ).fetchone()[0]
        data["room_ids"].append(room_id)
        seat_ids = {}
        for index, item in enumerate(seats):
            if isinstance(item, tuple):
                number, seat_status = item
            else:
                number, seat_status = item, "ACTIVE"
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y, status)"
                " VALUES (%s, %s, %s, 0, %s) RETURNING id",
                (room_id, number, index, seat_status),
            ).fetchone()[0]
        for weekday, open_time, close_time in schedules:
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, %s, %s)",
                (room_id, weekday, open_time, close_time),
            )
        for start, end in closures:
            conn.execute(
                "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
                " VALUES (%s, %s, %s, 'M72 测试闭馆')",
                (room_id, start, end),
            )
    return room_id, seat_ids


def _add_reservation(data: dict, user_key: str, seat_id: int, start, end, *,
                     status="BOOKED", check_in_time=None, check_out_time=None,
                     cancelled_at=None, cancel_reason=None):
    with database.transaction("test") as conn:
        bind_system(conn)
        return conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time,"
            "  check_out_time, cancelled_at, cancel_reason)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                data["user_ids"][user_key], seat_id, start, end, status,
                check_in_time, check_out_time, cancelled_at, cancel_reason,
            ),
        ).fetchone()[0]


def _add_user(data: dict, key: str, *, role="STUDENT", status="ACTIVE") -> int:
    username = f"{data['marker']}_{key}"
    with database.transaction("test") as conn:
        bind_system(conn)
        user_id = conn.execute(
            "INSERT INTO users (username, password_hash, real_name, role, status)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (
                username, _hash_password(TEST_PASSWORD, secrets.token_bytes(16)),
                f"M72用户{key}", role, status,
            ),
        ).fetchone()[0]
    data["user_ids"][key] = user_id
    data["all_user_ids"].append(user_id)
    data["usernames"][key] = username
    return user_id


def test_a16_admin_dashboard_heatmap_and_student_expectations(scenario):
    clock = {"now": A16_NOW}

    async def run():
        admin, _app = _make_client(clock)
        s1, _app2 = _make_client(clock)
        s2, _app3 = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            params = {
                "from": A16_DATE.isoformat(), "to": A16_DATE.isoformat(),
                "room_id": str(scenario["room_a16"]), "include_heatmap": "true",
            }
            response = await admin.get("/api/admin/dashboard", params=params)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["meta"] == {
                "from": "2026-12-30", "to": "2026-12-30",
                "timezone": "Asia/Shanghai", "as_of": "2026-12-30T15:30:00+08:00",
                "room_id": scenario["room_a16"],
            }
            assert body["current"] == {"occupied": 1, "capacity": 2, "occupancy_rate": 0.5}
            assert body["summary"] == {
                "reservations_count": 3, "study_minutes": 90, "no_show_count": 1,
                "signed": 2, "eligible": 3, "attendance_rate": 2 / 3,
            }
            assert body["days"] == [{
                "day": "2026-12-30", "reservations_count": 3, "study_minutes": 90,
                "no_show_count": 1, "signed": 2, "eligible": 3,
                "attendance_rate": 2 / 3,
            }]
            top = body["top_seats"]
            assert [item["seat_number"] for item in top] == ["A01", "A02"]
            assert [item["count"] for item in top] == [2, 1]
            assert [item["rank"] for item in top] == [1, 2]
            assert all(item["room_name"].startswith("M72静思") for item in top)
            assert body["unused_seats"] == []
            heatmap = body["heatmap"]
            assert heatmap["unit"] == "seat_minutes"
            assert len(heatmap["cells"]) == 168
            nonzero = {
                (cell["hour"], cell["seat_minutes"])
                for cell in heatmap["cells"] if cell["seat_minutes"]
            }
            assert nonzero == {(9, 30), (10, 60), (11, 60), (14, 60), (15, 60)}
            assert sum(cell["seat_minutes"] for cell in heatmap["cells"]) == 270
            assert all(cell["weekday"] == 3 for cell in heatmap["cells"] if cell["seat_minutes"])

            no_heat = await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-24", "to": "2026-12-30",
                "room_id": str(scenario["room_a16"]),
            })
            assert no_heat.status_code == 200
            data = no_heat.json()
            assert "heatmap" not in data
            assert len(data["days"]) == 7
            assert data["days"][-1]["day"] == "2026-12-30"
            assert data["days"][0] == {
                "day": "2026-12-24", "reservations_count": 0, "study_minutes": 0,
                "no_show_count": 0, "signed": 0, "eligible": 0, "attendance_rate": None,
            }
            assert data["summary"] == body["summary"]
            assert data["current"] == body["current"]

            await _login(s1, scenario["usernames"]["s1"])
            response = await s1.get("/api/me/statistics", params={
                "from": "2026-12-24", "to": "2026-12-30",
            })
            assert response.status_code == 200, response.text
            student = response.json()
            assert student["meta"] == {
                "from": "2026-12-24", "to": "2026-12-30",
                "timezone": "Asia/Shanghai", "as_of": "2026-12-30T15:30:00+08:00",
                "room_id": None,
            }
            assert student["summary"] == {
                "study_minutes": 90, "study_days": 1,
                "completed_count": 1, "no_show_count": 0,
            }
            assert len(student["days"]) == 7
            assert student["days"][0] == {
                "day": "2026-12-24", "study_minutes": 0,
                "completed_count": 0, "no_show_count": 0,
            }
            assert student["days"][-1] == {
                "day": "2026-12-30", "study_minutes": 90,
                "completed_count": 1, "no_show_count": 0,
            }
            assert len(student["sessions"]) == 1
            session = student["sessions"][0]
            assert session["day"] == "2026-12-30"
            assert session["room_id"] == scenario["room_a16"]
            assert session["room_name"].startswith("M72静思")
            assert session["seat_number"] == "A02"
            assert session["start_time"] == "2026-12-30T09:30:00+08:00"
            assert session["end_time"] == "2026-12-30T11:00:00+08:00"
            assert session["study_minutes"] == 90

            await _login(s2, scenario["usernames"]["s2"])
            response = await s2.get("/api/me/statistics", params={
                "from": A16_DATE.isoformat(), "to": A16_DATE.isoformat(),
            })
            assert response.status_code == 200, response.text
            s2_body = response.json()
            assert s2_body["summary"] == {
                "study_minutes": 0, "study_days": 0,
                "completed_count": 0, "no_show_count": 1,
            }
            assert s2_body["days"] == [{
                "day": "2026-12-30", "study_minutes": 0,
                "completed_count": 0, "no_show_count": 1,
            }]
            assert s2_body["sessions"] == []
        finally:
            await admin.aclose()
            await s1.aclose()
            await s2.aclose()

    asyncio.run(run())


def test_validation_auth_role_and_unknown_parameters(scenario):
    clock = {"now": A16_NOW}

    async def run():
        anon, _ = _make_client(clock)
        admin, _ = _make_client(clock)
        student, _ = _make_client(clock)
        restricted, _ = _make_client(clock)
        try:
            for path, params in (
                ("/api/me/statistics", {"from": "2026-12-30", "to": "2026-12-30"}),
                ("/api/admin/dashboard", {"from": "2026-12-30", "to": "2026-12-30"}),
                ("/api/admin/heatmap", {"from": "2026-12-30", "to": "2026-12-30"}),
            ):
                response = await anon.get(path, params=params)
                assert response.status_code == 401
                assert response.json()["code"] == "UNAUTHENTICATED"
            expired_token = _manual_session(scenario["user_ids"]["s1"], expired=True)
            expired_app = create_app()
            expired_app.state.db_profile = "test"
            expired = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=expired_app), base_url="http://127.0.0.1",
                headers={"Cookie": f"quietseat_session={expired_token}"},
            )
            try:
                assert (await expired.get("/api/me/statistics", params={
                    "from": "2026-12-30", "to": "2026-12-30",
                })).status_code == 401
            finally:
                await expired.aclose()
            disabled_login = await anon.post(
                "/api/auth/login",
                json={"username": scenario["usernames"]["disabled"], "password": TEST_PASSWORD},
            )
            assert disabled_login.status_code == 401

            await _login(admin, scenario["usernames"]["admin"])
            await _login(student, scenario["usernames"]["s1"])
            await _login(restricted, scenario["usernames"]["restricted"])
            assert (await admin.get("/api/me/statistics", params={
                "from": "2026-12-30", "to": "2026-12-30",
            })).status_code == 403
            for path in ("/api/admin/dashboard", "/api/admin/heatmap"):
                response = await student.get(path, params={"from": "2026-12-30", "to": "2026-12-30"})
                assert response.status_code == 403
                assert response.json()["code"] == "FORBIDDEN"
            restricted_ok = await restricted.get("/api/me/statistics", params={
                "from": "2026-12-30", "to": "2026-12-30",
            })
            assert restricted_ok.status_code == 200

            invalid_params = [
                {},
                {"from": "2026-12-30"},
                {"to": "2026-12-30"},
                {"from": "2026-12-30", "to": "2026-12-29"},
                {"from": "2026-11-29", "to": "2026-12-31"},
                {"from": "2026-11-29", "to": "2026-12-30"},
                {"from": "2026-12-30", "to": "2027-01-02"},
                {"from": "2026-02-30", "to": "2026-03-01"},
                {"from": "2026-12-30", "to": "2026-12-30", "user_id": "1"},
                {"from": "2026-12-30", "to": "2026-12-30", "as_of": "2026-12-30T15:30:00+08:00"},
                [("from", "2026-12-30"), ("from", "2026-12-30"), ("to", "2026-12-30")],
            ]
            for params in invalid_params:
                response = await admin.get("/api/admin/dashboard", params=params)
                assert response.status_code == 422, (params, response.status_code, response.text)
                assert set(response.json()) == {"code", "message"}
                assert response.json()["code"] == "VALIDATION_ERROR"
            for params in (
                {"from": "2026-12-30", "to": "2026-12-30", "room_id": "0"},
                {"from": "2026-12-30", "to": "2026-12-30", "room_id": "-1"},
                {"from": "2026-12-30", "to": "2026-12-30", "room_id": "abc"},
                {"from": "2026-12-30", "to": "2026-12-30", "include_heatmap": "maybe"},
            ):
                response = await admin.get("/api/admin/dashboard", params=params)
                assert response.status_code == 422, (params, response.status_code, response.text)
            assert (await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-30", "to": "2026-12-30", "room_id": "999999999",
            })).status_code == 404
            assert (await admin.get("/api/admin/heatmap", params={
                "from": "2026-12-30", "to": "2026-12-30", "include_heatmap": "true",
            })).status_code == 422
            assert (await student.get("/api/me/statistics", params={
                "from": "2026-12-30", "to": "2026-12-30", "room_id": str(scenario["room_a16"]),
            })).status_code == 422
            valid_31 = await admin.get("/api/admin/dashboard", params={
                "from": "2026-11-30", "to": "2026-12-30",
            })
            assert valid_31.status_code == 200
        finally:
            await anon.aclose()
            await admin.aclose()
            await student.aclose()
            await restricted.aclose()

    asyncio.run(run())


def test_opening_closing_closure_and_deadline_boundaries(scenario):
    clock = {"now": A16_NOW}
    room_id, seats = _add_room(scenario, seats=("E01",))
    seat = seats["E01"]
    _add_reservation(
        scenario, "s3", seat, _at(date(2026, 12, 30), 14), _at(date(2026, 12, 30), 16),
        status="CHECKED_IN", check_in_time=_at(date(2026, 12, 30), 13, 55),
    )
    room_deadline, seat_deadline_map = _add_room(scenario, seats=("D01",))
    deadline_seat = seat_deadline_map["D01"]
    _add_reservation(
        scenario, "s3", deadline_seat, _at(date(2026, 12, 30), 10), _at(date(2026, 12, 30), 11),
        status="BOOKED",
    )

    async def current(admin, room, at):
        clock["now"] = at
        response = await admin.get("/api/admin/dashboard", params={
            "from": "2026-12-30", "to": "2026-12-30", "room_id": str(room),
        })
        assert response.status_code == 200, response.text
        return response.json()

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 7, 59)))["current"] == {
                "occupied": 0, "capacity": 0, "occupancy_rate": None,
            }
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 13, 59)))["current"] == {
                "occupied": 0, "capacity": 1, "occupancy_rate": 0.0,
            }
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 14)))["current"] == {
                "occupied": 1, "capacity": 1, "occupancy_rate": 1.0,
            }
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 15, 59)))["current"]["occupied"] == 1
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 16)))["current"] == {
                "occupied": 0, "capacity": 1, "occupancy_rate": 0.0,
            }
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 22)))["current"] == {
                "occupied": 0, "capacity": 0, "occupancy_rate": None,
            }

            for start, end in (
                (_at(date(2026, 12, 30), 10), _at(date(2026, 12, 30), 11)),
                (_at(date(2026, 12, 30), 10, 30), _at(date(2026, 12, 30), 11, 30)),
            ):
                with database.transaction("test") as conn:
                    bind_system(conn)
                    conn.execute(
                        "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
                        " VALUES (%s, %s, %s, 'M72 重叠闭馆')",
                        (room_id, start, end),
                    )
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 10, 45)))["current"] == {
                "occupied": 0, "capacity": 0, "occupancy_rate": None,
            }
            assert (await current(admin, room_id, _at(date(2026, 12, 30), 11, 30)))["current"]["capacity"] == 1

            deadline_before = await current(admin, room_deadline, _at(date(2026, 12, 30), 10, 14, 59))
            assert deadline_before["summary"]["eligible"] == 0
            assert deadline_before["summary"]["signed"] == 0
            assert deadline_before["summary"]["no_show_count"] == 0
            deadline_at = await current(admin, room_deadline, _at(date(2026, 12, 30), 10, 15))
            assert deadline_at["summary"]["eligible"] == 1
            assert deadline_at["summary"]["signed"] == 0
            assert deadline_at["summary"]["no_show_count"] == 0
            assert deadline_at["summary"]["attendance_rate"] == 0.0
            deadline_after = await current(admin, room_deadline, _at(date(2026, 12, 30), 11, 30))
            assert deadline_after["summary"]["eligible"] == 1
            assert deadline_after["summary"]["no_show_count"] == 0
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_date_zero_fill_leap_and_empty_period(scenario):
    clock = {"now": A16_NOW}
    room_id, seats = _add_room(scenario, seats=("L01",))
    seat = seats["L01"]
    leap_day = date(2024, 2, 29)
    _add_reservation(
        scenario, "s3", seat, _at(leap_day, 9), _at(leap_day, 10),
        status="COMPLETED", check_in_time=_at(leap_day, 9), check_out_time=_at(leap_day, 10),
    )

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            leap = await admin.get("/api/admin/dashboard", params={
                "from": "2024-02-28", "to": "2024-03-02",
                "room_id": str(room_id), "include_heatmap": "true",
            })
            assert leap.status_code == 200, leap.text
            body = leap.json()
            assert len(body["days"]) == 4
            by_day = {row["day"]: row for row in body["days"]}
            assert by_day["2024-02-29"]["study_minutes"] == 60
            assert by_day["2024-02-29"]["reservations_count"] == 1
            assert by_day["2024-02-29"]["eligible"] == 1
            assert by_day["2024-02-29"]["signed"] == 1
            assert by_day["2024-02-29"]["attendance_rate"] == 1.0
            assert by_day["2024-02-28"]["reservations_count"] == 0
            assert by_day["2024-02-28"]["attendance_rate"] is None
            assert body["summary"]["reservations_count"] == 1
            assert body["summary"]["study_minutes"] == 60
            assert sum(cell["seat_minutes"] for cell in body["heatmap"]["cells"]) == 60

            empty = await admin.get("/api/admin/dashboard", params={
                "from": "2025-12-30", "to": "2026-01-02",
                "room_id": str(room_id), "include_heatmap": "true",
            })
            assert empty.status_code == 200, empty.text
            data = empty.json()
            assert len(data["days"]) == 4
            assert all(row["reservations_count"] == 0 for row in data["days"])
            assert all(row["attendance_rate"] is None for row in data["days"])
            assert data["summary"]["reservations_count"] == 0
            assert data["summary"]["study_minutes"] == 0
            assert data["summary"]["attendance_rate"] is None
            assert data["top_seats"] == []
            assert len(data["heatmap"]["cells"]) == 168
            assert sum(cell["seat_minutes"] for cell in data["heatmap"]["cells"]) == 0
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_top_seats_ties_heatmap_and_unused_seats(scenario):
    clock = {"now": A16_NOW}
    seats_spec = ("A01", "A02", "A03", "A04", "A05", "A06")
    top_room, top_seats_map = _add_room(scenario, seats=seats_spec)
    counts = [3, 2, 2, 2, 2, 2]
    base_day = date(2026, 11, 1)
    for index, (number, count) in enumerate(zip(seats_spec, counts)):
        _add_user(scenario, f"top{index}")
        for offset in range(count):
            day = base_day + timedelta(days=offset)
            _add_reservation(
                scenario, f"top{index}", top_seats_map[number],
                _at(day, 8), _at(day, 8, 30),
            )
    unused_room, unused_map = _add_room(
        scenario, seats=(("U01", "ACTIVE"), ("U02", "MAINTENANCE"), ("U03", "DISABLED")),
    )
    _add_reservation(
        scenario, "s3", unused_map["U01"], _at(base_day, 9), _at(base_day, 10),
        status="CANCELLED", cancelled_at=_at(base_day, 8, 30),
    )

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            response = await admin.get("/api/admin/dashboard", params={
                "from": "2026-11-01", "to": "2026-11-07",
                "room_id": str(top_room), "include_heatmap": "true",
            })
            assert response.status_code == 200, response.text
            body = response.json()
            top = body["top_seats"]
            assert len(top) == 5
            assert [row["seat_number"] for row in top] == ["A01", "A02", "A03", "A04", "A05"]
            assert [row["count"] for row in top] == [3, 2, 2, 2, 2]
            assert [row["rank"] for row in top] == [1, 2, 2, 2, 2]
            assert body["summary"]["reservations_count"] == 13
            assert sum(cell["seat_minutes"] for cell in body["heatmap"]["cells"]) == 390
            assert next(cell["seat_minutes"] for cell in body["heatmap"]["cells"]
                        if cell["weekday"] == 7 and cell["hour"] == 8) == 180
            assert body["unused_seats"] == []

            response = await admin.get("/api/admin/dashboard", params={
                "from": "2026-11-01", "to": "2026-11-07", "room_id": str(unused_room),
            })
            assert response.status_code == 200, response.text
            unused = response.json()["unused_seats"]
            assert [row["seat_number"] for row in unused] == ["U01", "U02", "U03"]
            assert response.json()["top_seats"] == []
            _add_reservation(
                scenario, "s3", unused_map["U02"],
                _at(date(2026, 11, 3), 9), _at(date(2026, 11, 3), 10),
            )
            response = await admin.get("/api/admin/dashboard", params={
                "from": "2026-11-01", "to": "2026-11-07", "room_id": str(unused_room),
            })
            assert response.status_code == 200, response.text
            assert [row["seat_number"] for row in response.json()["unused_seats"]] == ["U01", "U03"]
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_read_only_privacy_and_error_candidate(scenario):
    clock = {"now": A16_NOW}
    with database.transaction("test") as conn:
        wrong_cancelled = conn.execute(
            "SELECT count(*) FROM v_reservation_details WHERE room_id=%s AND study_date=%s",
            (scenario["room_a16"], A16_DATE),
        ).fetchone()[0]
        wrong_amplified = conn.execute(
            "SELECT count(*) FROM v_reservation_details d JOIN seats s ON s.room_id=d.room_id"
            " WHERE d.room_id=%s AND d.study_date=%s AND d.status<>'CANCELLED'",
            (scenario["room_a16"], A16_DATE),
        ).fetchone()[0]
    assert wrong_cancelled == 4
    assert wrong_amplified == 6
    with pytest.raises(AssertionError):
        assert wrong_cancelled == 3
    with pytest.raises(AssertionError):
        assert wrong_amplified == 3

    async def run():
        admin, _ = _make_client(clock)
        student, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            await _login(student, scenario["usernames"]["s1"])
            before = _snapshot()
            for _ in range(2):
                assert (await admin.get("/api/admin/dashboard", params={
                    "from": "2026-12-30", "to": "2026-12-30",
                    "room_id": str(scenario["room_a16"]), "include_heatmap": "true",
                })).status_code == 200
                assert (await admin.get("/api/admin/heatmap", params={
                    "from": "2026-12-30", "to": "2026-12-30",
                    "room_id": str(scenario["room_a16"]),
                })).status_code == 200
                assert (await student.get("/api/me/statistics", params={
                    "from": "2026-12-30", "to": "2026-12-30",
                })).status_code == 200
            after = _snapshot()
            assert after == before

            dashboard = await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-30", "to": "2026-12-30",
                "room_id": str(scenario["room_a16"]), "include_heatmap": "true",
            })
            admin_text = dashboard.text
            for forbidden in ("password_hash", "token_hash", "scrypt$", "M72用户", scenario["usernames"]["s1"]):
                assert forbidden not in admin_text
            assert '"user_id"' not in admin_text

            student_response = await student.get("/api/me/statistics", params={
                "from": "2026-12-30", "to": "2026-12-30",
            })
            student_text = student_response.text
            for forbidden in (scenario["usernames"]["s2"], "M72用户s2", "password_hash", "token_hash", "scrypt$"):
                assert forbidden not in student_text
        finally:
            await admin.aclose()
            await student.aclose()

    asyncio.run(run())


def test_dashboard_snapshot_include_heatmap_and_real_connection_barrier(scenario, monkeypatch):
    clock = {"now": A16_NOW}
    room_id, seats = _add_room(scenario, seats=("C01",))
    seat = seats["C01"]
    reservation_id = _add_reservation(
        scenario, "s3", seat,
        _at(date(2026, 12, 30), 10), _at(date(2026, 12, 30), 11),
        status="BOOKED",
    )
    real_heatmap = statistics_repository.heatmap
    entered = threading.Event()
    proceed = threading.Event()
    state = {"first": True, "stats_pid": None, "timeline": []}

    def wrapped_heatmap(conn, *args, **kwargs):
        if state["first"]:
            state["first"] = False
            state["stats_pid"] = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
            state["timeline"].append("snapshot_established_after_first_actual_read")
            entered.set()
            if not proceed.wait(10):
                raise AssertionError("snapshot barrier timeout")
            state["timeline"].append("stats_continues_after_other_commit")
        return real_heatmap(conn, *args, **kwargs)

    monkeypatch.setattr(statistics_repository, "heatmap", wrapped_heatmap)

    def other_connection_cancel():
        with psycopg.connect(os.environ["TEST_DATABASE_URL"], connect_timeout=5) as conn:
            conn.execute(
                "SELECT set_config('quietseat.actor_role','SYSTEM',true),"
                " set_config('quietseat.operator_id','',true),"
                " set_config('quietseat.audit_reason','M72 并发屏障更新',true)"
            )
            pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
            conn.execute(
                "UPDATE reservations SET status='CANCELLED', cancelled_at=%s WHERE id=%s",
                (A16_NOW, reservation_id),
            )
            conn.commit()
        return pid

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            params = {
                "from": "2026-12-30", "to": "2026-12-30",
                "room_id": str(room_id), "include_heatmap": "true",
            }
            request_task = asyncio.create_task(admin.get("/api/admin/dashboard", params=params))
            assert await asyncio.to_thread(entered.wait, 10)
            other_pid = await asyncio.to_thread(other_connection_cancel)
            state["timeline"].append("other_connection_committed")
            proceed.set()
            response = await request_task
            assert response.status_code == 200, response.text
            old = response.json()
            assert old["summary"]["reservations_count"] == 1
            assert old["summary"]["eligible"] == 1
            assert old["summary"]["no_show_count"] == 0
            assert old["top_seats"][0]["count"] == 1
            assert next(cell["seat_minutes"] for cell in old["heatmap"]["cells"]
                        if cell["weekday"] == 3 and cell["hour"] == 10) == 60
            assert old["unused_seats"] == []
            assert state["timeline"] == [
                "snapshot_established_after_first_actual_read",
                "other_connection_committed",
                "stats_continues_after_other_commit",
            ]
            assert state["stats_pid"] != other_pid

            monkeypatch.setattr(statistics_repository, "heatmap", real_heatmap)
            response = await admin.get("/api/admin/dashboard", params=params)
            assert response.status_code == 200, response.text
            new = response.json()
            assert new["summary"]["reservations_count"] == 0
            assert new["summary"]["eligible"] == 0
            assert new["summary"]["attendance_rate"] is None
            assert new["top_seats"] == []
            assert sum(cell["seat_minutes"] for cell in new["heatmap"]["cells"]) == 0
            assert [row["seat_id"] for row in new["unused_seats"]] == [seat]
            print(json.dumps({
                "timeline": state["timeline"],
                "stats_backend_pid": state["stats_pid"],
                "other_backend_pid": other_pid,
                "old_summary": old["summary"],
                "new_summary": new["summary"],
            }, ensure_ascii=False, sort_keys=True))
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_current_capacity_excludes_disabled_missing_schedule_and_maintenance(scenario):
    clock = {"now": A16_NOW}
    no_schedule_room, _ = _add_room(scenario, seats=("N01",), schedules=[])
    disabled_room, _ = _add_room(scenario, seats=("X01",), status="DISABLED")
    mixed_room, _ = _add_room(
        scenario,
        seats=(("M01", "ACTIVE"), ("M02", "MAINTENANCE"), ("M03", "DISABLED")),
    )

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            for room_id, expected in (
                (no_schedule_room, {"occupied": 0, "capacity": 0, "occupancy_rate": None}),
                (disabled_room, {"occupied": 0, "capacity": 0, "occupancy_rate": None}),
                (mixed_room, {"occupied": 0, "capacity": 1, "occupancy_rate": 0.0}),
            ):
                response = await admin.get("/api/admin/dashboard", params={
                    "from": "2026-12-30", "to": "2026-12-30", "room_id": str(room_id),
                })
                assert response.status_code == 200, response.text
                assert response.json()["current"] == expected
        finally:
            await admin.aclose()

    asyncio.run(run())


def _valid_cells():
    return [
        {"weekday": weekday, "hour": hour, "seat_minutes": 0}
        for weekday in range(1, 8)
        for hour in range(24)
    ]


def _stub_admin_repo(monkeypatch, *, current=None, trend=None, top=None, unused=None, cells=None):
    monkeypatch.setattr(statistics_repository, "begin_read_snapshot", lambda conn: None)
    monkeypatch.setattr(
        statistics_repository, "find_room",
        lambda conn, room_id: {"id": room_id, "name": "stub"} if room_id is not None else None,
    )
    monkeypatch.setattr(
        statistics_repository, "current_occupancy",
        lambda conn, as_of, room_id: (
            {"occupied": 1, "capacity": 2} if current is None else current
        ),
    )
    monkeypatch.setattr(
        statistics_repository, "daily_trend",
        lambda conn, from_day, to_day, as_of, room_id: (
            [{
                "day": A16_DATE, "reservations_count": 3, "study_minutes": 90,
                "no_show_count": 1, "signed": 2, "eligible": 3,
            }] if trend is None else trend
        ),
    )
    monkeypatch.setattr(statistics_repository, "top_seats", lambda *args, **kwargs: [] if top is None else top)
    monkeypatch.setattr(statistics_repository, "unused_seats", lambda *args, **kwargs: [] if unused is None else unused)
    monkeypatch.setattr(
        statistics_repository, "heatmap",
        lambda *args, **kwargs: _valid_cells() if cells is None else cells,
    )


def _stub_student_repo(monkeypatch, *, daily=None, sessions=None):
    monkeypatch.setattr(statistics_repository, "begin_read_snapshot", lambda conn: None)
    monkeypatch.setattr(
        statistics_repository, "user_daily",
        lambda conn, user_id, from_day, to_day: (
            [{
                "day": A16_DATE, "study_minutes": 90,
                "completed_count": 1, "no_show_count": 0,
            }] if daily is None else daily
        ),
    )
    monkeypatch.setattr(
        statistics_repository, "user_sessions",
        lambda conn, user_id, from_day, to_day: (
            [{
                "reservation_id": 1, "day": A16_DATE, "room_id": 1,
                "room_name": "stub", "seat_number": "A01",
                "start_time": _at(A16_DATE, 9), "end_time": _at(A16_DATE, 11),
                "study_minutes": 90,
            }] if sessions is None else sessions
        ),
    )


def test_room_id_bigint_and_length_validation_before_repository(scenario, monkeypatch):
    clock = {"now": A16_NOW}

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            valid = await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-30", "to": "2026-12-30",
                "room_id": str(scenario["room_a16"]),
            })
            assert valid.status_code == 200, valid.text
            max_bigint = await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-30", "to": "2026-12-30",
                "room_id": str(2**63 - 1),
            })
            assert max_bigint.status_code == 404, max_bigint.text
            assert max_bigint.json()["code"] == "NOT_FOUND"

            invalid_values = [
                str(2**63),
                "10000000000000000000",
                "9" * 4500,
                "12a",
                "-1",
                "0",
            ]
            for value in invalid_values:
                for path in ("/api/admin/dashboard", "/api/admin/heatmap"):
                    response = await admin.get(path, params={
                        "from": "2026-12-30", "to": "2026-12-30", "room_id": value,
                    })
                    assert response.status_code == 422, (path, len(value), response.status_code, response.text[:200])
                    assert response.json()["code"] == "VALIDATION_ERROR"

            def forbidden_repo(*args, **kwargs):
                raise AssertionError("invalid room_id entered statistics repository")

            for name in (
                "begin_read_snapshot", "find_room", "current_occupancy",
                "daily_trend", "top_seats", "unused_seats", "heatmap",
            ):
                monkeypatch.setattr(statistics_repository, name, forbidden_repo)
            for value in ["9" * 4500, str(2**63), "0", "abc"]:
                for path in ("/api/admin/dashboard", "/api/admin/heatmap"):
                    response = await admin.get(path, params={
                        "from": "2026-12-30", "to": "2026-12-30", "room_id": value,
                    })
                    assert response.status_code == 422, (path, value[:20], response.status_code)
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_consistency_guard_rejects_reported_fault_injection(scenario, monkeypatch):
    clock = {"now": A16_NOW}
    _stub_admin_repo(
        monkeypatch,
        current={"occupied": 2, "capacity": 1},
        trend=[],
        cells=[],
    )

    async def run():
        admin, _ = _make_client(clock)
        try:
            await _login(admin, scenario["usernames"]["admin"])
            response = await admin.get("/api/admin/dashboard", params={
                "from": "2026-12-30", "to": "2026-12-30",
                "include_heatmap": "true",
            })
            assert response.status_code == 500, response.text
            body = response.json()
            assert set(body) == {"code", "message"}
            assert body["code"] == "STATISTICS_INCONSISTENT"
            assert body["message"] == "统计数据不一致，请稍后重试"
            assert "2.0" not in response.text and "occupied" not in response.text
        finally:
            await admin.aclose()

    asyncio.run(run())


def test_consistency_guard_admin_and_heatmap_cases(scenario, monkeypatch):
    from copy import deepcopy

    clock = lambda: A16_NOW
    _stub_admin_repo(monkeypatch)
    valid = service_module.get_admin_dashboard(
        "2026-12-30", "2026-12-30", include_heatmap_raw="true", clock=clock, profile="test",
    )
    assert valid["current"]["occupancy_rate"] == 0.5
    assert len(valid["days"]) == 1
    assert len(valid["heatmap"]["cells"]) == 168

    bad_cases = [
        {"current": {"occupied": 3, "capacity": 2}},
        {"current": {"occupied": -1, "capacity": 2}},
        {"current": {"occupied": 1, "capacity": -2}},
        {"current": {"occupied": True, "capacity": 2}},
        {"trend": [{"day": A16_DATE, "reservations_count": 3, "study_minutes": 90,
                    "no_show_count": 1, "signed": 4, "eligible": 3}]},
        {"trend": [{"day": A16_DATE, "reservations_count": 3, "study_minutes": 90,
                    "no_show_count": -1, "signed": 2, "eligible": 3}]},
        {"trend": []},
        {"trend": [
            {"day": date(2026, 12, 29), "reservations_count": 1, "study_minutes": 0,
             "no_show_count": 0, "signed": 0, "eligible": 0},
        ]},
        {"cells": _valid_cells()[:-1]},
        {"cells": [
            {"weekday": 1, "hour": 0, "seat_minutes": 0},
            *[{"weekday": 1, "hour": 0, "seat_minutes": 0} for _ in range(167)],
        ]},
        {"cells": [
            {"weekday": 8, "hour": 0, "seat_minutes": 0},
            *[{"weekday": 1, "hour": 0, "seat_minutes": 0} for _ in range(167)],
        ]},
        {"cells": [
            {"weekday": 1, "hour": 24, "seat_minutes": 0},
            *[{"weekday": 1, "hour": 0, "seat_minutes": 0} for _ in range(167)],
        ]},
        {"cells": [
            {"weekday": 1, "hour": 0, "seat_minutes": -1},
            *[{"weekday": 2, "hour": 0, "seat_minutes": 0} for _ in range(167)],
        ]},
        {"cells": [
            {"weekday": 1, "hour": 0, "seat_minutes": True},
            *[{"weekday": 2, "hour": 0, "seat_minutes": 0} for _ in range(167)],
        ]},
    ]
    for case in bad_cases:
        _stub_admin_repo(monkeypatch, **case)
        with pytest.raises(service_module.StatisticsInconsistent):
            service_module.get_admin_dashboard(
                "2026-12-30", "2026-12-30", include_heatmap_raw="true", clock=clock, profile="test",
            )
    _stub_admin_repo(monkeypatch)
    valid_heat = service_module.get_admin_heatmap(
        "2026-12-30", "2026-12-30", clock=clock, profile="test",
    )
    assert len(valid_heat["heatmap"]["cells"]) == 168
    _stub_admin_repo(monkeypatch, cells=[])
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.get_admin_heatmap(
            "2026-12-30", "2026-12-30", clock=clock, profile="test",
        )

    # 汇总与逐日不一致、零分母比率错误必须由校验器拒绝。
    bad_summary = deepcopy(valid)
    bad_summary["summary"]["reservations_count"] += 1
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.validate_admin_dashboard(bad_summary, A16_DATE, A16_DATE)
    zero_payload = deepcopy(valid)
    zero_payload["summary"].update({
        "reservations_count": 0, "study_minutes": 0, "no_show_count": 0,
        "signed": 0, "eligible": 0, "attendance_rate": None,
    })
    zero_payload["days"] = [{
        "day": "2026-12-30", "reservations_count": 0, "study_minutes": 0,
        "no_show_count": 0, "signed": 0, "eligible": 0, "attendance_rate": None,
    }]
    service_module.validate_admin_dashboard(zero_payload, A16_DATE, A16_DATE)
    zero_payload["summary"]["attendance_rate"] = 0.0
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.validate_admin_dashboard(zero_payload, A16_DATE, A16_DATE)
    missing_day = deepcopy(valid)
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.validate_admin_dashboard(missing_day, date(2026, 12, 29), A16_DATE)


def test_consistency_guard_student_cases(scenario, monkeypatch):
    from copy import deepcopy

    clock = lambda: A16_NOW
    _stub_student_repo(monkeypatch)
    valid = service_module.get_student_statistics(
        1, "2026-12-30", "2026-12-30", clock=clock, profile="test",
    )
    assert valid["summary"]["study_minutes"] == 90
    assert len(valid["sessions"]) == 1

    bad_cases = [
        {"daily": [{"day": A16_DATE, "study_minutes": 90, "completed_count": 0, "no_show_count": 0}]},
        {"daily": [{"day": A16_DATE, "study_minutes": -1, "completed_count": 1, "no_show_count": 0}]},
        {"sessions": [{
            "reservation_id": 1, "day": A16_DATE, "room_id": 1, "room_name": "stub",
            "seat_number": "A01", "start_time": _at(A16_DATE, 9),
            "end_time": _at(A16_DATE, 11), "study_minutes": 60,
        }]},
        {"sessions": [{
            "reservation_id": 1, "day": date(2026, 12, 29), "room_id": 1, "room_name": "stub",
            "seat_number": "A01", "start_time": _at(date(2026, 12, 29), 9),
            "end_time": _at(date(2026, 12, 29), 11), "study_minutes": 90,
        }]},
        {"sessions": [{
            "reservation_id": 1, "day": A16_DATE, "room_id": 1, "room_name": "stub",
            "seat_number": "A01", "start_time": _at(A16_DATE, 9),
            "end_time": _at(A16_DATE, 11), "study_minutes": -1,
        }]},
    ]
    for case in bad_cases:
        _stub_student_repo(monkeypatch, **case)
        with pytest.raises(service_module.StatisticsInconsistent):
            service_module.get_student_statistics(
                1, "2026-12-30", "2026-12-30", clock=clock, profile="test",
            )
    bad_summary = deepcopy(valid)
    bad_summary["summary"]["study_minutes"] += 1
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.validate_student_statistics(bad_summary, A16_DATE, A16_DATE)
    missing_day = deepcopy(valid)
    with pytest.raises(service_module.StatisticsInconsistent):
        service_module.validate_student_statistics(missing_day, date(2026, 12, 29), A16_DATE)
