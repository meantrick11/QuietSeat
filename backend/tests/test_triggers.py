from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest

from app import database
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

SHANGHAI = timezone(timedelta(hours=8))
OLD_TIME = datetime(2020, 1, 1, 0, 0, tzinfo=timezone.utc)
EXPLICIT_TIME = datetime(2027, 1, 5, 9, 30, tzinfo=SHANGHAI)
BASE_DAY = date(2027, 1, 4)
M4_4_TABLES = (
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
TRIGGERS = (
    "reservations_state_guard", "reservations_updated_at", "users_updated_at",
    "audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
    "audit_room_closures", "audit_reservations", "audit_violations",
)
AUDIT_TABLES = ("sessions", "audit_logs")


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SHANGHAI)


def test_trigger_script_and_init_order():
    root = Path(__file__).resolve().parents[2]
    triggers = root / "database/06_triggers.sql"
    init = (root / "database/init.sql").read_text(encoding="utf-8")
    assert triggers.is_file()
    text = triggers.read_text(encoding="utf-8")
    assert "guard_reservation_transition" in text
    assert "set_updated_at" in text
    assert "write_audit_log" in text
    for name in ("audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
                 "audit_room_closures", "audit_reservations", "audit_violations"):
        assert name in text
    assert "\\ir 06_triggers.sql" in init
    assert init.index("\\ir 05_functions.sql") < init.index("\\ir 06_triggers.sql")


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in M4_4_TABLES}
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
            "INSERT INTO users (username, password_hash, real_name, role, status, updated_at)"
            " VALUES (%s, 'unused-hash', 'M4.4临时用户', 'STUDENT', 'ACTIVE', %s) RETURNING id",
            (f"m44u{suffix}", OLD_TIME),
        ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, '测试楼', 1, 'M4.4临时房间') RETURNING id",
            (f"M44测试室-{suffix}",),
        ).fetchone()[0]
        seat_id = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
            " VALUES (%s, 'A01', 0, 0) RETURNING id",
            (room_id,),
        ).fetchone()[0]
        purge_audit_logs(conn, **fixture_record_ids(conn, user_ids=[user_id], room_ids=[room_id]))
    return {
        "user_id": user_id,
        "room_id": room_id,
        "seat_id": seat_id,
        "username": f"m44u{suffix}",
    }


def _cleanup(data: dict) -> None:
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=[data["user_id"]], room_ids=[data["room_id"]])
        conn.execute(
            "DELETE FROM violations WHERE reservation_id IN ("
            "SELECT id FROM reservations WHERE user_id = %s OR seat_id = %s)",
            (data["user_id"], data["seat_id"]),
        )
        conn.execute(
            "DELETE FROM reservations WHERE user_id = %s OR seat_id = %s",
            (data["user_id"], data["seat_id"]),
        )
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


def _insert_reservation(scenario: dict, status: str, offset: int) -> int:
    day = BASE_DAY + timedelta(days=offset)
    start = _at(day, 14)
    end = _at(day, 17)
    check_in = start - timedelta(minutes=5) if status in {"CHECKED_IN", "COMPLETED"} else None
    check_out = start + timedelta(hours=1) if status == "COMPLETED" else None
    cancelled_at = start - timedelta(hours=1) if status == "CANCELLED" else None
    with database.transaction("test") as conn:
        bind_system(conn)
        return conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time,"
            "  cancelled_at, created_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                scenario["user_id"], scenario["seat_id"], start, end, status,
                check_in, check_out, cancelled_at, OLD_TIME, OLD_TIME,
            ),
        ).fetchone()[0]


def _row(reservation_id: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT status, check_in_time, check_out_time, cancelled_at, cancel_reason, updated_at"
            " FROM reservations WHERE id = %s",
            (reservation_id,),
        ).fetchone()


def test_real_db_trigger_definitions_exist(scenario):
    with database.transaction("test") as conn:
        rows = conn.execute(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
        ).fetchall()
        table_rows = conn.execute(
            "SELECT c.relname, t.tgname FROM pg_trigger t"
            " JOIN pg_class c ON c.oid = t.tgrelid"
            " WHERE NOT t.tgisinternal AND c.relname = ANY(%s)",
            (list(AUDIT_TABLES),),
        ).fetchall()
    names = {row[0] for row in rows}
    assert names == set(TRIGGERS)
    assert table_rows == []


def test_real_db_legal_transitions_and_updated_at(scenario):
    booked_to_checked = _insert_reservation(scenario, "BOOKED", 0)
    day0 = BASE_DAY
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE reservations SET status = 'CHECKED_IN', check_in_time = %s WHERE id = %s",
            (_at(day0, 13, 55), booked_to_checked),
        )
    row = _row(booked_to_checked)
    assert row[0] == "CHECKED_IN"
    assert row[1] == _at(day0, 13, 55)
    assert row[5] > OLD_TIME

    booked_to_cancelled = _insert_reservation(scenario, "BOOKED", 1)
    day1 = BASE_DAY + timedelta(days=1)
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE reservations SET status = 'CANCELLED', cancelled_at = %s, updated_at = %s WHERE id = %s",
            (_at(day1, 13), EXPLICIT_TIME, booked_to_cancelled),
        )
    row = _row(booked_to_cancelled)
    assert row[0] == "CANCELLED"
    assert row[5] == EXPLICIT_TIME

    booked_to_no_show = _insert_reservation(scenario, "BOOKED", 2)
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE reservations SET status = 'NO_SHOW' WHERE id = %s",
            (booked_to_no_show,),
        )
    row = _row(booked_to_no_show)
    assert row[0] == "NO_SHOW"
    assert row[5] > OLD_TIME

    checked_to_completed = _insert_reservation(scenario, "CHECKED_IN", 3)
    day3 = BASE_DAY + timedelta(days=3)
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE reservations SET status = 'COMPLETED', check_out_time = %s WHERE id = %s",
            (_at(day3, 15), checked_to_completed),
        )
    row = _row(checked_to_completed)
    assert row[0] == "COMPLETED"
    assert row[2] == _at(day3, 15)
    assert row[5] > OLD_TIME

    same_status = _insert_reservation(scenario, "BOOKED", 4)
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE reservations SET cancel_reason = 'same status update' WHERE id = %s",
            (same_status,),
        )
    row = _row(same_status)
    assert row[0] == "BOOKED"
    assert row[5] > OLD_TIME

    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "UPDATE users SET real_name = 'M4.4临时用户更新' WHERE id = %s",
            (scenario["user_id"],),
        )
        auto_updated = conn.execute(
            "SELECT updated_at FROM users WHERE id = %s", (scenario["user_id"],)
        ).fetchone()[0]
        conn.execute(
            "UPDATE users SET real_name = 'M4.4显式更新', updated_at = %s WHERE id = %s",
            (EXPLICIT_TIME, scenario["user_id"]),
        )
        explicit_updated = conn.execute(
            "SELECT updated_at FROM users WHERE id = %s", (scenario["user_id"],)
        ).fetchone()[0]
    assert auto_updated > OLD_TIME
    assert explicit_updated == EXPLICIT_TIME


def _expect_rejected(update_sql: str, params: tuple, reservation_id: int, expected_status: str):
    with pytest.raises(psycopg.errors.CheckViolation) as info:
        with database.transaction("test") as conn:
            bind_system(conn)
            conn.execute(update_sql, params)
    assert "禁止" in str(info.value) or "不允许" in str(info.value) or "终态" in str(info.value)
    row = _row(reservation_id)
    assert row[0] == expected_status
    return row


def test_real_db_illegal_transitions_and_terminal_immutability_rejected(scenario):
    day0 = BASE_DAY
    booked = _insert_reservation(scenario, "BOOKED", 0)
    before = _row(booked)
    _expect_rejected(
        "UPDATE reservations SET status = 'COMPLETED', check_in_time = %s, check_out_time = %s WHERE id = %s",
        (_at(day0, 13, 55), _at(day0, 15), booked),
        booked,
        "BOOKED",
    )
    assert _row(booked) == before

    checked_in = _insert_reservation(scenario, "CHECKED_IN", 1)
    day1 = BASE_DAY + timedelta(days=1)
    for sql, params in [
        ("UPDATE reservations SET status = 'BOOKED', check_in_time = NULL WHERE id = %s", (checked_in,)),
        (
            "UPDATE reservations SET status = 'CANCELLED', check_in_time = NULL, cancelled_at = %s WHERE id = %s",
            (_at(day1, 13), checked_in),
        ),
        ("UPDATE reservations SET status = 'NO_SHOW', check_in_time = NULL WHERE id = %s", (checked_in,)),
    ]:
        _expect_rejected(sql, params, checked_in, "CHECKED_IN")

    completed = _insert_reservation(scenario, "COMPLETED", 2)
    completed_before = _row(completed)
    for sql, params in [
        (
            "UPDATE reservations SET status = 'BOOKED', check_in_time = NULL, check_out_time = NULL WHERE id = %s",
            (completed,),
        ),
        ("UPDATE reservations SET cancel_reason = 'tamper' WHERE id = %s", (completed,)),
        ("UPDATE reservations SET updated_at = %s WHERE id = %s", (EXPLICIT_TIME, completed)),
    ]:
        _expect_rejected(sql, params, completed, "COMPLETED")
    assert _row(completed) == completed_before

    cancelled = _insert_reservation(scenario, "CANCELLED", 3)
    cancelled_before = _row(cancelled)
    _expect_rejected(
        "UPDATE reservations SET status = 'BOOKED', cancelled_at = NULL WHERE id = %s",
        (cancelled,),
        cancelled,
        "CANCELLED",
    )
    assert _row(cancelled) == cancelled_before

    no_show = _insert_reservation(scenario, "NO_SHOW", 4)
    _expect_rejected(
        "UPDATE reservations SET status = 'BOOKED' WHERE id = %s",
        (no_show,),
        no_show,
        "NO_SHOW",
    )
