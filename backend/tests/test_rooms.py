from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app import database
from app.main import create_app
from app.services import rooms as rooms_service
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

TEST_PASSWORD = "M33-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
M3_3_TABLES = (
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
SEQUENCES = (
    "users_id_seq",
    "study_rooms_id_seq",
    "seats_id_seq",
    "reservations_id_seq",
    "sessions_id_seq",
)
MONDAY = date(2026, 12, 28) - timedelta(days=date(2026, 12, 28).isoweekday() - 1)


def _at(day: date, hour: int, minute: int = 0) -> str:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SHANGHAI).isoformat()


def _naive_at(day: date, hour: int) -> str:
    return datetime(day.year, day.month, day.day, hour).isoformat()


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def test_parse_time_range_validates_offset_pair_and_order():
    valid = rooms_service.parse_time_range(
        "2026-12-28T10:00:00+08:00", "2026-12-28T12:00:00+08:00", required=True
    )
    assert valid[0] < valid[1]
    assert valid[0].utcoffset() == timedelta(hours=8)
    assert rooms_service.parse_time_range(None, None, required=False) is None
    cases = [
        (None, None, True),
        ("2026-12-28T10:00:00+08:00", None, False),
        ("2026-12-28T10:00:00", "2026-12-28T11:00:00", True),
        ("bad", "2026-12-28T11:00:00+08:00", True),
        ("2026-12-28T12:00:00+08:00", "2026-12-28T10:00:00+08:00", True),
        ("2026-12-28T10:00:00+08:00", "2026-12-28T10:00:00+08:00", True),
    ]
    for start, end, required in cases:
        with pytest.raises(rooms_service.RoomQueryError) as info:
            rooms_service.parse_time_range(start, end, required=required)
        assert info.value.status_code == 422
        assert info.value.code == "VALIDATION_ERROR"


@pytest.fixture
def test_database_env():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("真实数据库用例需要临时环境变量 TEST_DATABASE_URL 与 PGPASSWORD，未提供时不跳过")
    return None


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in M3_3_TABLES}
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
    room_name = f"M33测试室-{uuid.uuid4().hex[:8]}"
    disabled_name = f"M33停用室-{uuid.uuid4().hex[:8]}"
    usernames = [f"m33s{uuid.uuid4().hex[:10]}", f"m33t{uuid.uuid4().hex[:10]}"]
    seat_ids = {}
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = []
        for username in usernames:
            stored = _hash_password(TEST_PASSWORD, secrets.token_bytes(16))
            user_ids.append(
                conn.execute(
                    "INSERT INTO users (username, password_hash, real_name, role, status)"
                    " VALUES (%s, %s, %s, 'STUDENT', 'ACTIVE') RETURNING id",
                    (username, stored, "M3.3临时学生"),
                ).fetchone()[0]
            )
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, layout_config)"
            " VALUES (%s, %s, %s, %s, %s::jsonb) RETURNING id",
            (room_name, "测试楼", 1, "M3.3临时房间", json.dumps({"door": "top"})),
        ).fetchone()[0]
        disabled_room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, status)"
            " VALUES (%s, %s, %s, %s, 'DISABLED') RETURNING id",
            (disabled_name, "测试楼", 2, "M3.3临时停用房间"),
        ).fetchone()[0]
        for weekday in range(1, 6):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        conn.execute(
            "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
            " VALUES (%s, 1, '08:00', '22:00')",
            (disabled_room_id,),
        )
        seat_specs = [
            ("A01", 0, 0, True, True, False, "ACTIVE"),
            ("A02", 1, 0, False, False, True, "ACTIVE"),
            ("A03", 2, 0, True, False, True, "ACTIVE"),
            ("A04", 0, 1, True, True, True, "MAINTENANCE"),
            ("A05", 1, 1, False, False, False, "DISABLED"),
        ]
        for number, x, y, power, window, quiet, status in seat_specs:
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y, has_power, is_window, is_quiet, status)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (room_id, number, x, y, power, window, quiet, status),
            ).fetchone()[0]
        disabled_seat_id = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
            " VALUES (%s, 'A01', 0, 0) RETURNING id",
            (disabled_room_id,),
        ).fetchone()[0]
        start = datetime(MONDAY.year, MONDAY.month, MONDAY.day, 14, 0, tzinfo=SHANGHAI)
        end = datetime(MONDAY.year, MONDAY.month, MONDAY.day, 15, 0, tzinfo=SHANGHAI)
        check_in = start - timedelta(minutes=5)
        conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
            " VALUES (%s, %s, %s, %s, 'BOOKED')",
            (user_ids[0], seat_ids["A01"], start, end),
        )
        conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time)"
            " VALUES (%s, %s, %s, %s, 'CHECKED_IN', %s)",
            (user_ids[1], seat_ids["A02"], start, end, check_in),
        )
        conn.execute(
            "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
            " VALUES (%s, %s, %s, %s)",
            (room_id, _parse(_at(MONDAY, 17)), _parse(_at(MONDAY, 18)), "M3.3临时闭馆"),
        )
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=user_ids, room_ids=[room_id, disabled_room_id],
        ))
    return {
        "room_id": room_id,
        "disabled_room_id": disabled_room_id,
        "room_name": room_name,
        "user_ids": user_ids,
        "usernames": usernames,
        "seat_ids": seat_ids,
        "all_seat_ids": list(seat_ids.values()) + [disabled_seat_id],
        "room_ids": [room_id, disabled_room_id],
    }


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _cleanup(data: dict) -> None:
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=data["user_ids"], room_ids=data["room_ids"])
        conn.execute("DELETE FROM sessions WHERE user_id = ANY(%s)", (data["user_ids"],))
        conn.execute(
            "DELETE FROM reservations WHERE seat_id = ANY(%s) OR user_id = ANY(%s)",
            (data["all_seat_ids"], data["user_ids"]),
        )
        conn.execute("DELETE FROM room_closures WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM room_schedules WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM seats WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM study_rooms WHERE id = ANY(%s)", (data["room_ids"],))
        purge_audit_logs(conn, **ids)
        conn.execute("DELETE FROM users WHERE id = ANY(%s)", (data["user_ids"],))


@pytest.fixture
def scenario(test_database_env):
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


def _test_app():
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    return app_instance


def _client(app_instance):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1")


async def _login(client, username: str) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200


def _sql_available(room_id: int, start: str, end: str, filters: dict | None = None) -> int:
    query = "SELECT count(*) FROM get_available_seats(%s, %s, %s) WHERE TRUE"
    params = [room_id, start, end]
    for key in ("has_power", "is_window", "is_quiet"):
        if filters and key in filters:
            query += f" AND {key} = %s"
            params.append(filters[key] == "true")
    with database.transaction("test") as conn:
        return conn.execute(query, tuple(params)).fetchone()[0]


def _function_rows(room_id: int, start: str, end: str):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT seat_id, seat_number, position_x, position_y, rotation, has_power, is_window, is_quiet"
            " FROM get_available_seats(%s, %s, %s) ORDER BY seat_number",
            (room_id, start, end),
        ).fetchall()


def test_real_db_function_available_seats_rules(scenario):
    room_id = scenario["room_id"]
    booked = _function_rows(room_id, _at(MONDAY, 14), _at(MONDAY, 15))
    assert [row[1] for row in booked] == ["A03"]
    assert booked[0][0] == scenario["seat_ids"]["A03"]
    assert booked[0][2:8] == (2, 0, 0, True, False, True)

    adjacent = _function_rows(room_id, _at(MONDAY, 15), _at(MONDAY, 16))
    assert [row[1] for row in adjacent] == ["A01", "A02", "A03"]

    assert [row[1] for row in _function_rows(room_id, _at(MONDAY, 8), _at(MONDAY, 9))] == ["A01", "A02", "A03"]
    before_closure = _function_rows(room_id, _at(MONDAY, 16), _at(MONDAY, 17))
    assert [row[1] for row in before_closure] == ["A01", "A02", "A03"]
    assert _function_rows(room_id, _at(MONDAY, 17, 30), _at(MONDAY, 18, 30)) == []

    sunday = MONDAY + timedelta(days=6)
    assert _function_rows(room_id, _at(sunday, 10), _at(sunday, 11)) == []
    assert _function_rows(room_id, _at(MONDAY, 7), _at(MONDAY, 8)) == []
    assert _function_rows(room_id, _at(MONDAY, 21, 30), _at(MONDAY, 22, 30)) == []
    tuesday = MONDAY + timedelta(days=1)
    assert _function_rows(room_id, _at(MONDAY, 21), _at(tuesday, 1)) == []
    assert _function_rows(room_id, _at(MONDAY, 14), _at(MONDAY, 14)) == []
    assert _function_rows(room_id, None, None) == []
    assert _function_rows(scenario["disabled_room_id"], _at(MONDAY, 14), _at(MONDAY, 15)) == []


def test_real_db_rooms_api_auth_errors_and_contract(scenario):
    room_id = scenario["room_id"]
    disabled_room_id = scenario["disabled_room_id"]

    async def run():
        app_instance = _test_app()
        async with _client(app_instance) as client:
            anonymous = await client.get("/api/rooms")
            assert anonymous.status_code == 401
            assert anonymous.json() == {"code": "UNAUTHENTICATED", "message": "请先登录"}
            await _login(client, scenario["usernames"][0])

            listing = await client.get("/api/rooms")
            assert listing.status_code == 200
            payload = listing.json()
            assert set(payload) >= {"items", "total"}
            assert payload["total"] == len(payload["items"])
            ids = [item["id"] for item in payload["items"]]
            assert room_id in ids
            assert disabled_room_id not in ids
            room_item = next(item for item in payload["items"] if item["id"] == room_id)
            assert room_item["name"] == scenario["room_name"]
            assert room_item["building"] == "测试楼"
            assert room_item["floor"] == 1
            assert room_item["description"] == "M3.3临时房间"
            assert room_item["available_count"] is None
            assert len(room_item["schedule"]) == 5
            assert room_item["schedule"][0] == {"weekday": 1, "open_time": "08:00", "close_time": "22:00"}

            times = {"start_time": _at(MONDAY, 14), "end_time": _at(MONDAY, 15)}
            filtered_listing = await client.get("/api/rooms", params=times)
            filtered_item = next(item for item in filtered_listing.json()["items"] if item["id"] == room_id)
            assert filtered_item["available_count"] == 1

            weekdays = await client.get(f"/api/rooms/{room_id}/schedule")
            assert weekdays.status_code == 200
            schedule = weekdays.json()
            assert schedule["room_id"] == room_id
            assert schedule["total"] == 5
            assert [entry["weekday"] for entry in schedule["items"]] == [1, 2, 3, 4, 5]

            detail = await client.get(f"/api/rooms/{room_id}", params=times)
            assert detail.status_code == 200
            detail_body = detail.json()
            assert detail_body["layout_config"] == {"door": "top"}
            assert detail_body["available_count"] == 1
            assert len(detail_body["schedule"]) == 5
            plain_detail = await client.get(f"/api/rooms/{room_id}")
            assert plain_detail.json()["available_count"] is None

            for missing_id in (disabled_room_id, 999999999):
                missing = await client.get(f"/api/rooms/{missing_id}")
                assert missing.status_code == 404
                assert missing.json() == {"code": "NOT_FOUND", "message": "房间不存在"}

            bad_requests = [
                (f"/api/rooms/{room_id}/seats", {}),
                (f"/api/rooms/{room_id}/availability", {"start_time": _at(MONDAY, 14)}),
                (
                    f"/api/rooms/{room_id}/seats",
                    {"start_time": _naive_at(MONDAY, 14), "end_time": _naive_at(MONDAY, 15)},
                ),
                (
                    f"/api/rooms/{room_id}/availability",
                    {"start_time": _at(MONDAY, 15), "end_time": _at(MONDAY, 14)},
                ),
            ]
            for path, params in bad_requests:
                bad = await client.get(path, params=params)
                assert bad.status_code == 422
                assert bad.json()["code"] == "VALIDATION_ERROR"
                assert bad.json()["message"]

            for body_text in (listing.text, detail.text, weekdays.text):
                for username in scenario["usernames"]:
                    assert username not in body_text

    asyncio.run(run())


def test_real_db_seats_and_availability_match_sql(scenario):
    room_id = scenario["room_id"]
    times = {"start_time": _at(MONDAY, 14), "end_time": _at(MONDAY, 15)}

    async def run():
        app_instance = _test_app()
        async with _client(app_instance) as client:
            await _login(client, scenario["usernames"][0])

            seats = await client.get(f"/api/rooms/{room_id}/seats", params=times)
            assert seats.status_code == 200
            body = seats.json()
            assert body["available_count"] == 1 == _sql_available(room_id, times["start_time"], times["end_time"])
            assert body["total"] == 5
            assert [item["seat_number"] for item in body["items"]] == ["A01", "A02", "A03", "A04", "A05"]
            expected_keys = {
                "id", "seat_number", "position_x", "position_y", "rotation",
                "has_power", "is_window", "is_quiet", "status", "available",
            }
            for item in body["items"]:
                assert set(item) == expected_keys
            by_number = {item["seat_number"]: item for item in body["items"]}
            assert by_number["A01"]["available"] is False
            assert by_number["A02"]["available"] is False
            assert by_number["A03"]["available"] is True
            assert by_number["A04"]["available"] is False and by_number["A04"]["status"] == "MAINTENANCE"
            assert by_number["A05"]["available"] is False and by_number["A05"]["status"] == "DISABLED"
            for username in scenario["usernames"]:
                assert username not in seats.text
            assert "user_id" not in seats.text

            availability = await client.get(f"/api/rooms/{room_id}/availability", params=times)
            assert availability.status_code == 200
            assert availability.json()["available_count"] == 1

            adjacent = {"start_time": _at(MONDAY, 15), "end_time": _at(MONDAY, 16)}
            adjacent_seats = (await client.get(f"/api/rooms/{room_id}/seats", params=adjacent)).json()
            assert adjacent_seats["available_count"] == 3 == _sql_available(
                room_id, adjacent["start_time"], adjacent["end_time"]
            )
            available_numbers = [item["seat_number"] for item in adjacent_seats["items"] if item["available"]]
            assert available_numbers == ["A01", "A02", "A03"]
            adjacent_count = (await client.get(f"/api/rooms/{room_id}/availability", params=adjacent)).json()
            assert adjacent_count["available_count"] == 3

            for filters, expected in [({"has_power": "true"}, 1), ({"is_window": "true"}, 0), ({"is_quiet": "true"}, 1)]:
                params = {**times, **filters}
                sql_count = _sql_available(room_id, times["start_time"], times["end_time"], filters)
                assert sql_count == expected
                counted = (await client.get(f"/api/rooms/{room_id}/availability", params=params)).json()
                assert counted["available_count"] == expected
                filtered_seats = (await client.get(f"/api/rooms/{room_id}/seats", params=params)).json()
                assert filtered_seats["available_count"] == expected
                assert sum(1 for item in filtered_seats["items"] if item["available"]) == expected
                assert filtered_seats["total"] == len(filtered_seats["items"])
                filtered_list = (await client.get("/api/rooms", params=params)).json()
                temp_item = next(item for item in filtered_list["items"] if item["id"] == room_id)
                assert temp_item["available_count"] == expected

            closed = {"start_time": _at(MONDAY, 17, 30), "end_time": _at(MONDAY, 18, 30)}
            closed_seats = (await client.get(f"/api/rooms/{room_id}/seats", params=closed)).json()
            assert closed_seats["available_count"] == 0
            assert all(item["available"] is False for item in closed_seats["items"])
            closed_count = (await client.get(f"/api/rooms/{room_id}/availability", params=closed)).json()
            assert closed_count["available_count"] == 0 == _sql_available(
                room_id, closed["start_time"], closed["end_time"]
            )

            sunday = MONDAY + timedelta(days=6)
            unopened = {"start_time": _at(sunday, 10), "end_time": _at(sunday, 11)}
            unopened_seats = (await client.get(f"/api/rooms/{room_id}/seats", params=unopened)).json()
            assert unopened_seats["available_count"] == 0
            assert all(item["available"] is False for item in unopened_seats["items"])
            unopened_count = (await client.get(f"/api/rooms/{room_id}/availability", params=unopened)).json()
            assert unopened_count["available_count"] == 0 == _sql_available(
                room_id, unopened["start_time"], unopened["end_time"]
            )

    asyncio.run(run())


SEAT_ATTRIBUTES = {
    "A01": {"has_power": True, "is_window": True, "is_quiet": False},
    "A02": {"has_power": False, "is_window": False, "is_quiet": True},
    "A03": {"has_power": True, "is_window": False, "is_quiet": True},
    "A04": {"has_power": True, "is_window": True, "is_quiet": True},
    "A05": {"has_power": False, "is_window": False, "is_quiet": False},
}
FORBIDDEN_KEY_PARTS = ("user", "student", "session", "token", "password", "hash", "real_name", "cookie", "owner")


def _matching(numbers, filters: dict) -> list[str]:
    result = []
    for number in sorted(numbers):
        attributes = SEAT_ATTRIBUTES[number]
        if all(attributes[key] == (value == "true") for key, value in filters.items()):
            result.append(number)
    return result


def _sql_filtered_numbers(room_id: int, start: str, end: str, filters: dict | None = None) -> list[str]:
    query = "SELECT seat_number FROM get_available_seats(%s, %s, %s) WHERE TRUE"
    params = [room_id, start, end]
    for key in ("has_power", "is_window", "is_quiet"):
        if filters and key in filters:
            query += f" AND {key} = %s"
            params.append(filters[key] == "true")
    query += " ORDER BY seat_number"
    with database.transaction("test") as conn:
        return [row[0] for row in conn.execute(query, tuple(params)).fetchall()]


def _sql_matching_seat_total(room_id: int, filters: dict | None = None) -> int:
    query = "SELECT count(*) FROM seats WHERE room_id = %s"
    params = [room_id]
    for key in ("has_power", "is_window", "is_quiet"):
        if filters and key in filters:
            query += f" AND {key} = %s"
            params.append(filters[key] == "true")
    with database.transaction("test") as conn:
        return conn.execute(query, tuple(params)).fetchone()[0]


def _walk_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_keys(item)


def _assert_whitelist(payload) -> None:
    for key in _walk_keys(payload):
        lowered = key.lower()
        assert not any(part in lowered for part in FORBIDDEN_KEY_PARTS), key


def test_real_db_a07_time_and_facility_matrix(scenario):
    room_id = scenario["room_id"]
    sunday = MONDAY + timedelta(days=6)
    scenarios = [
        ("reserved_slot", _at(MONDAY, 14), _at(MONDAY, 15), {"A03"}),
        ("adjacent_slot", _at(MONDAY, 15), _at(MONDAY, 16), {"A01", "A02", "A03"}),
        ("open_morning", _at(MONDAY, 9), _at(MONDAY, 10), {"A01", "A02", "A03"}),
        ("closure_adjacent", _at(MONDAY, 16), _at(MONDAY, 17), {"A01", "A02", "A03"}),
        ("closure_overlap", _at(MONDAY, 17, 30), _at(MONDAY, 18, 30), set()),
        ("outside_open", _at(MONDAY, 7), _at(MONDAY, 8), set()),
        ("unopened_weekend", _at(sunday, 10), _at(sunday, 11), set()),
    ]
    filter_cases = [
        {},
        {"has_power": "true"},
        {"has_power": "false"},
        {"is_window": "true"},
        {"is_window": "false"},
        {"is_quiet": "true"},
        {"is_quiet": "false"},
        {"has_power": "true", "is_quiet": "true"},
        {"has_power": "true", "is_window": "true"},
        {"has_power": "false", "is_quiet": "true"},
        {"is_window": "false", "is_quiet": "true"},
        {"has_power": "true", "is_window": "false", "is_quiet": "true"},
    ]

    async def run():
        app_instance = _test_app()
        async with _client(app_instance) as client:
            await _login(client, scenario["usernames"][0])
            for name, start, end, base_expected in scenarios:
                for filters in filter_cases:
                    params = {"start_time": start, "end_time": end, **filters}
                    expected = _matching(base_expected, filters)
                    sql_numbers = _sql_filtered_numbers(room_id, start, end, filters)
                    assert sql_numbers == expected, (name, filters)
                    assert _sql_available(room_id, start, end, filters) == len(expected)
                    seats = (await client.get(f"/api/rooms/{room_id}/seats", params=params)).json()
                    available_numbers = [item["seat_number"] for item in seats["items"] if item["available"]]
                    assert available_numbers == expected, (name, filters)
                    assert seats["available_count"] == len(expected)
                    assert seats["total"] == _sql_matching_seat_total(room_id, filters)
                    for item in seats["items"]:
                        if item["seat_number"] in {"A04", "A05"}:
                            assert item["available"] is False
                        if item["available"]:
                            assert item["status"] == "ACTIVE"
                    availability = (await client.get(f"/api/rooms/{room_id}/availability", params=params)).json()
                    assert availability["available_count"] == len(expected)
                    listing = (await client.get("/api/rooms", params=params)).json()
                    temp_item = next(entry for entry in listing["items"] if entry["id"] == room_id)
                    assert temp_item["available_count"] == len(expected), (name, filters)

    asyncio.run(run())


def test_real_db_a07_list_and_layout_counts_all_rooms(scenario):
    times = {"start_time": _at(MONDAY, 14), "end_time": _at(MONDAY, 15)}
    with database.transaction("test") as conn:
        active_ids = [
            row[0]
            for row in conn.execute("SELECT id FROM study_rooms WHERE status = 'ACTIVE' ORDER BY id").fetchall()
        ]

    async def run():
        app_instance = _test_app()
        async with _client(app_instance) as client:
            await _login(client, scenario["usernames"][0])
            for filters in ({}, {"has_power": "true"}, {"is_window": "true", "is_quiet": "true"}):
                params = {**times, **filters}
                listing = (await client.get("/api/rooms", params={**params, "page_size": 100})).json()
                assert listing["total"] == len(active_ids)
                assert [item["id"] for item in listing["items"]] == active_ids
                for item in listing["items"]:
                    room_id = item["id"]
                    expected_count = _sql_available(room_id, times["start_time"], times["end_time"], filters)
                    expected_numbers = _sql_filtered_numbers(
                        room_id, times["start_time"], times["end_time"], filters
                    )
                    assert item["available_count"] == expected_count, (room_id, filters)
                    seats = (await client.get(f"/api/rooms/{room_id}/seats", params=params)).json()
                    available_numbers = [seat["seat_number"] for seat in seats["items"] if seat["available"]]
                    assert seats["available_count"] == expected_count == len(available_numbers)
                    assert available_numbers == expected_numbers, (room_id, filters)
                    assert seats["total"] == len(seats["items"]) == _sql_matching_seat_total(room_id, filters)
                    availability = (await client.get(f"/api/rooms/{room_id}/availability", params=params)).json()
                    assert availability["available_count"] == expected_count
            for page, size in ((1, 2), (2, 2), (3, 2), (1, 100)):
                paged = (await client.get(
                    "/api/rooms", params={**times, "page": page, "page_size": size}
                )).json()
                assert paged["total"] == len(active_ids)
                start_index = (page - 1) * size
                expected_slice = active_ids[start_index:start_index + size]
                assert [item["id"] for item in paged["items"]] == expected_slice

    asyncio.run(run())


def test_real_db_a07_privacy_and_response_whitelist(scenario):
    room_id = scenario["room_id"]
    times = {"start_time": _at(MONDAY, 14), "end_time": _at(MONDAY, 15)}

    async def run():
        app_instance = _test_app()
        async with _client(app_instance) as client:
            await _login(client, scenario["usernames"][0])
            token = client.cookies.get("quietseat_session")
            assert token
            responses = {
                "list": await client.get("/api/rooms", params={**times, "page_size": 100}),
                "detail": await client.get(f"/api/rooms/{room_id}", params=times),
                "schedule": await client.get(f"/api/rooms/{room_id}/schedule"),
                "seats": await client.get(f"/api/rooms/{room_id}/seats", params=times),
                "availability": await client.get(f"/api/rooms/{room_id}/availability", params=times),
            }
            expected_top = {
                "list": {"items", "total"},
                "detail": {
                    "id", "name", "building", "floor", "description", "image_url",
                    "layout_config", "schedule", "available_count",
                },
                "schedule": {"room_id", "items", "total"},
                "seats": {"room_id", "start_time", "end_time", "items", "total", "available_count"},
                "availability": {"room_id", "start_time", "end_time", "available_count"},
            }
            for label, response in responses.items():
                assert response.status_code == 200
                payload = response.json()
                assert set(payload) == expected_top[label]
                _assert_whitelist(payload)
                for username in scenario["usernames"]:
                    assert username not in response.text
                assert "M3.3临时学生" not in response.text
                assert token not in response.text
                for forbidden_text in ("password_hash", "token_hash", "Traceback", "psycopg"):
                    assert forbidden_text not in response.text
            detail = responses["detail"].json()
            assert detail["layout_config"] == {"door": "top"}
            assert detail["available_count"] == _sql_available(
                room_id, times["start_time"], times["end_time"]
            )
            list_item = next(
                item for item in responses["list"].json()["items"] if item["id"] == room_id
            )
            assert set(list_item) == {
                "id", "name", "building", "floor", "description",
                "image_url", "schedule", "available_count",
            }
            for entry in list_item["schedule"] + responses["schedule"].json()["items"]:
                assert set(entry) == {"weekday", "open_time", "close_time"}
            for item in responses["seats"].json()["items"]:
                assert set(item) == {
                    "id", "seat_number", "position_x", "position_y", "rotation",
                    "has_power", "is_window", "is_quiet", "status", "available",
                }
            error_responses = [
                await client.get(f"/api/rooms/{scenario['disabled_room_id']}"),
                await client.get(f"/api/rooms/{room_id}/seats"),
            ]
            for response in error_responses:
                assert response.status_code in {404, 422}
                payload = response.json()
                assert set(payload) == {"code", "message"}
                assert "Traceback" not in response.text
                assert "psycopg" not in response.text
                for username in scenario["usernames"]:
                    assert username not in response.text

    asyncio.run(run())
