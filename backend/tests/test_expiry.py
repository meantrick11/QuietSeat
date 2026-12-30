from __future__ import annotations

import asyncio
import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app import database
from app.services import expiry
from app.services import reservations as reservations_service
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

SHANGHAI = timezone(timedelta(hours=8))
MONDAY = date(2026, 12, 28) - timedelta(days=date(2026, 12, 28).isoweekday() - 1)
TODAY = MONDAY + timedelta(days=1)
BASE_NOW = datetime(TODAY.year, TODAY.month, TODAY.day, 10, 0, tzinfo=SHANGHAI)
TEST_DAY = TODAY + timedelta(days=1)
VALID_DAY = date(2027, 3, 15)
M4_3_TABLES = (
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
    "violations_id_seq",
)


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in M4_3_TABLES}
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
    with database.transaction("test") as conn:
        bind_system(conn)
        user_id = conn.execute(
            "INSERT INTO users (username, password_hash, real_name, role, status)"
            " VALUES (%s, 'unused-hash', 'M4.3临时用户', 'STUDENT', 'ACTIVE') RETURNING id",
            (f"m43u{suffix}",),
        ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, '测试楼', 1, 'M4.3临时房间') RETURNING id",
            (f"M43测试室-{suffix}",),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        seat_ids = {}
        for index, number in enumerate(("A01", "A02")):
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, %s, %s, 0) RETURNING id",
                (room_id, number, index),
            ).fetchone()[0]
        purge_audit_logs(conn, **fixture_record_ids(conn, user_ids=[user_id], room_ids=[room_id]))
    return {
        "user_id": user_id,
        "room_id": room_id,
        "seat_ids": seat_ids,
        "all_seat_ids": list(seat_ids.values()),
    }


def _cleanup(data: dict) -> None:
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=[data["user_id"]], room_ids=[data["room_id"]])
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (data["user_id"],))
        conn.execute(
            "DELETE FROM violations WHERE reservation_id IN ("
            "SELECT id FROM reservations WHERE user_id = %s OR seat_id = ANY(%s))",
            (data["user_id"], data["all_seat_ids"]),
        )
        conn.execute(
            "DELETE FROM reservations WHERE user_id = %s OR seat_id = ANY(%s)",
            (data["user_id"], data["all_seat_ids"]),
        )
        conn.execute("DELETE FROM room_schedules WHERE room_id = %s", (data["room_id"],))
        conn.execute("DELETE FROM seats WHERE room_id = %s", (data["room_id"],))
        conn.execute("DELETE FROM study_rooms WHERE id = %s", (data["room_id"],))
        purge_audit_logs(conn, **ids)
        conn.execute("DELETE FROM users WHERE id = %s", (data["user_id"],))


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


def _insert_booked(conn, user_id: int, seat_id: int, start: datetime, end: datetime) -> int:
    bind_system(conn)
    return conn.execute(
        "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
        " VALUES (%s, %s, %s, %s, 'BOOKED') RETURNING id",
        (user_id, seat_id, start, end),
    ).fetchone()[0]


def _user_restriction(user_id: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT restricted_until FROM users WHERE id = %s", (user_id,)
        ).fetchone()[0]


def test_real_db_calculate_study_minutes_boundaries(scenario):
    start = _at(TEST_DAY, 14)
    end = _at(TEST_DAY, 17)
    cases = [
        (_at(TEST_DAY, 13, 55), _at(TEST_DAY, 15), 60),
        (_at(TEST_DAY, 13, 50), _at(TEST_DAY, 14, 30), 30),
        (_at(TEST_DAY, 14, 10), _at(TEST_DAY, 17, 30), 170),
        (_at(TEST_DAY, 14, 0), _at(TEST_DAY, 14, 1, 59), 1),
        (_at(TEST_DAY, 14, 0, 30), _at(TEST_DAY, 14, 1, 29), 0),
        (_at(TEST_DAY, 14, 30), _at(TEST_DAY, 14, 10), 0),
        (None, _at(TEST_DAY, 15), 0),
        (_at(TEST_DAY, 14), None, 0),
        (start, end, 180),
    ]
    with database.transaction("test") as conn:
        for check_in, check_out, expected in cases:
            value = conn.execute(
                "SELECT calculate_study_minutes(%s, %s, %s, %s)",
                (check_in, check_out, start, end),
            ).fetchone()[0]
            assert value == expected, (check_in, check_out, expected)


def test_real_db_a10_process_expired_no_show_and_idempotent(scenario):
    with database.transaction("test") as conn:
        reservation_id = _insert_booked(
            conn, scenario["user_id"], scenario["seat_ids"]["A01"],
            _at(TEST_DAY, 14), _at(TEST_DAY, 17),
        )
    before = expiry.process_expired_reservations(
        now=_at(TEST_DAY, 14, 14, 59), user_id=scenario["user_id"], profile="test"
    )
    assert before == {"no_show_count": 0, "completed_count": 0, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, updated_at FROM reservations WHERE id = %s", (reservation_id,)
        ).fetchone()
        violations = conn.execute(
            "SELECT count(*) FROM violations WHERE reservation_id = %s", (reservation_id,)
        ).fetchone()[0]
    assert row[0] == "BOOKED"
    assert violations == 0

    deadline = _at(TEST_DAY, 14, 15)
    expired = expiry.process_expired_reservations(
        now=deadline, user_id=scenario["user_id"], profile="test"
    )
    assert expired == {"no_show_count": 1, "completed_count": 0, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, updated_at FROM reservations WHERE id = %s", (reservation_id,)
        ).fetchone()
        violation_rows = conn.execute(
            "SELECT reservation_id, type, created_at FROM violations WHERE reservation_id = %s",
            (reservation_id,),
        ).fetchall()
    assert row == ("NO_SHOW", deadline)
    assert violation_rows == [(reservation_id, "NO_SHOW", deadline)]
    assert _user_restriction(scenario["user_id"]) is None

    repeated = expiry.process_expired_reservations(
        now=_at(TEST_DAY, 14, 16), user_id=scenario["user_id"], profile="test"
    )
    assert repeated == {"no_show_count": 0, "completed_count": 0, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, updated_at FROM reservations WHERE id = %s", (reservation_id,)
        ).fetchone()
        count = conn.execute(
            "SELECT count(*) FROM violations WHERE reservation_id = %s", (reservation_id,)
        ).fetchone()[0]
    assert row == ("NO_SHOW", deadline)
    assert count == 1


def test_real_db_checked_in_expiry_settlement(scenario):
    with database.transaction("test") as conn:
        bind_system(conn)
        reservation_id = conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time)"
            " VALUES (%s, %s, %s, %s, 'CHECKED_IN', %s) RETURNING id",
            (
                scenario["user_id"], scenario["seat_ids"]["A01"],
                _at(TEST_DAY, 14), _at(TEST_DAY, 17), _at(TEST_DAY, 13, 55),
            ),
        ).fetchone()[0]
    early = expiry.process_expired_reservations(
        now=_at(TEST_DAY, 16, 59, 59), user_id=scenario["user_id"], profile="test"
    )
    assert early == {"no_show_count": 0, "completed_count": 0, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, check_out_time FROM reservations WHERE id = %s", (reservation_id,)
        ).fetchone()
    assert row == ("CHECKED_IN", None)

    settled = expiry.process_expired_reservations(
        now=_at(TEST_DAY, 17), user_id=scenario["user_id"], profile="test"
    )
    assert settled == {"no_show_count": 0, "completed_count": 1, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, check_out_time, updated_at,"
            " calculate_study_minutes(check_in_time, check_out_time, start_time, end_time)"
            " FROM reservations WHERE id = %s",
            (reservation_id,),
        ).fetchone()
    assert row == ("COMPLETED", _at(TEST_DAY, 17), _at(TEST_DAY, 17), 180)

    repeated = expiry.process_expired_reservations(
        now=_at(TEST_DAY, 17, 5), user_id=scenario["user_id"], profile="test"
    )
    assert repeated == {"no_show_count": 0, "completed_count": 0, "restricted_count": 0}
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, check_out_time, updated_at FROM reservations WHERE id = %s",
            (reservation_id,),
        ).fetchone()
    assert row == ("COMPLETED", _at(TEST_DAY, 17), _at(TEST_DAY, 17))


def test_real_db_a12_rolling_restriction_and_window(scenario):
    user_id = scenario["user_id"]
    seat_id = scenario["seat_ids"]["A01"]
    anchor = TEST_DAY
    old_day = anchor - timedelta(days=35)
    day1 = anchor
    day2 = anchor + timedelta(days=5)
    day3 = anchor + timedelta(days=10)
    day4 = anchor + timedelta(days=12)

    def deadline(day):
        return _at(day, 10, 15)

    with database.transaction("test") as conn:
        _insert_booked(conn, user_id, seat_id, _at(old_day, 10), _at(old_day, 11))
    first = expiry.process_expired_reservations(
        now=deadline(old_day), user_id=user_id, profile="test"
    )
    assert first == {"no_show_count": 1, "completed_count": 0, "restricted_count": 0}
    assert _user_restriction(user_id) is None

    for day, expected_restricted in ((day1, 0), (day2, 0)):
        with database.transaction("test") as conn:
            _insert_booked(conn, user_id, seat_id, _at(day, 10), _at(day, 11))
        result = expiry.process_expired_reservations(
            now=deadline(day), user_id=user_id, profile="test"
        )
        assert result == {"no_show_count": 1, "completed_count": 0, "restricted_count": expected_restricted}
        assert _user_restriction(user_id) is None

    with database.transaction("test") as conn:
        _insert_booked(conn, user_id, seat_id, _at(day3, 10), _at(day3, 11))
    third = expiry.process_expired_reservations(
        now=deadline(day3), user_id=user_id, profile="test"
    )
    assert third == {"no_show_count": 1, "completed_count": 0, "restricted_count": 1}
    restricted_until = deadline(day3) + timedelta(days=7)
    assert _user_restriction(user_id) == restricted_until

    repeated = expiry.process_expired_reservations(
        now=deadline(day3) + timedelta(minutes=1), user_id=user_id, profile="test"
    )
    assert repeated == {"no_show_count": 0, "completed_count": 0, "restricted_count": 0}
    assert _user_restriction(user_id) == restricted_until

    with database.transaction("test") as conn:
        total_violations = conn.execute(
            "SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id"
            " WHERE r.user_id = %s",
            (user_id,),
        ).fetchone()[0]
    assert total_violations == 4

    blocked_now = deadline(day3) + timedelta(hours=1)
    with pytest.raises(reservations_service.AccountNotEligible) as info:
        reservations_service.create_reservation(
            user_id, seat_id, _at(day3, 12), _at(day3, 13), now=blocked_now, profile="test"
        )
    assert info.value.code == "ACCOUNT_RESTRICTED"

    with database.transaction("test") as conn:
        _insert_booked(conn, user_id, seat_id, _at(day4, 10), _at(day4, 11))
    inside = expiry.process_expired_reservations(
        now=deadline(day4), user_id=user_id, profile="test"
    )
    assert inside == {"no_show_count": 1, "completed_count": 0, "restricted_count": 0}
    assert _user_restriction(user_id) == restricted_until

    allowed_now = restricted_until + timedelta(hours=1)
    allowed = reservations_service.create_reservation(
        user_id, seat_id, _at(day3 + timedelta(days=7), 12), _at(day3 + timedelta(days=7), 13),
        now=allowed_now, profile="test",
    )
    assert allowed["status"] == "BOOKED"


def test_real_db_create_on_demand_processes_expired(scenario):
    user_id = scenario["user_id"]
    seat_id = scenario["seat_ids"]["A01"]
    with database.transaction("test") as conn:
        old_id = _insert_booked(conn, user_id, seat_id, _at(TEST_DAY, 8), _at(TEST_DAY, 9))
    now = _at(TEST_DAY, 9, 15)
    created = reservations_service.create_reservation(
        user_id, seat_id, _at(TEST_DAY, 10), _at(TEST_DAY, 11), now=now, profile="test"
    )
    assert created["status"] == "BOOKED"
    with database.transaction("test") as conn:
        old_row = conn.execute(
            "SELECT status, updated_at FROM reservations WHERE id = %s", (old_id,)
        ).fetchone()
        violation = conn.execute(
            "SELECT created_at FROM violations WHERE reservation_id = %s", (old_id,)
        ).fetchone()
    assert old_row == ("NO_SHOW", now)
    assert violation == (_at(TEST_DAY, 8, 15),)


def test_periodic_expiry_loop_stops_and_logs_errors(caplog):
    fixed = datetime(2026, 12, 30, 10, 0, tzinfo=SHANGHAI)

    async def run_success():
        stop = asyncio.Event()
        calls = []

        def process(*, now, profile):
            calls.append((now, profile))
            if len(calls) >= 2:
                stop.set()

        runs = await expiry.periodic_expiry(
            0.01, stop, now_provider=lambda: fixed, process=process, profile="test"
        )
        return runs, calls

    runs, calls = asyncio.run(run_success())
    assert runs == 2
    assert calls == [(fixed, "test"), (fixed, "test")]

    async def run_error():
        stop = asyncio.Event()
        calls = []

        def failing_process(*, now, profile):
            calls.append(now)
            if len(calls) == 1:
                raise RuntimeError("transient")
            stop.set()

        with caplog.at_level(logging.ERROR, logger="app.services.expiry"):
            runs = await expiry.periodic_expiry(
                0.01, stop, now_provider=lambda: fixed, process=failing_process, profile="test"
            )
        return runs, calls

    runs, calls = asyncio.run(run_error())
    assert runs == 2
    assert len(calls) == 2
    assert "transient" in caplog.text


def test_configured_interval_from_environment():
    assert expiry.configured_interval({}) is None
    assert expiry.configured_interval({"QUIETSEAT_EXPIRY_INTERVAL_SECONDS": ""}) is None
    assert expiry.configured_interval({"QUIETSEAT_EXPIRY_INTERVAL_SECONDS": "0"}) is None
    assert expiry.configured_interval({"QUIETSEAT_EXPIRY_INTERVAL_SECONDS": "-5"}) is None
    assert expiry.configured_interval({"QUIETSEAT_EXPIRY_INTERVAL_SECONDS": "abc"}) is None
    assert expiry.configured_interval({"QUIETSEAT_EXPIRY_INTERVAL_SECONDS": " 30 "}) == 30
