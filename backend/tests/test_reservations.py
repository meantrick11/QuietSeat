from __future__ import annotations

import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app import database
from app.services import reservations as reservations_service
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

SHANGHAI = timezone(timedelta(hours=8))
MONDAY = date(2026, 12, 28) - timedelta(days=date(2026, 12, 28).isoweekday() - 1)
TODAY = MONDAY + timedelta(days=1)
BASE_NOW = datetime(TODAY.year, TODAY.month, TODAY.day, 10, 0, tzinfo=SHANGHAI)
DAY1 = TODAY + timedelta(days=1)
DAY2 = TODAY + timedelta(days=2)
DAY3 = TODAY + timedelta(days=3)
DAY4 = TODAY + timedelta(days=4)
DAY6 = TODAY + timedelta(days=6)
DAY7 = TODAY + timedelta(days=7)
M4_1_TABLES = (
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
    "room_closures_id_seq",
    "reservations_id_seq",
    "violations_id_seq",
)


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in M4_1_TABLES}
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
        "actor": f"m41a{suffix}",
        "other": f"m41b{suffix}",
        "disabled": f"m41d{suffix}",
        "restricted": f"m41r{suffix}",
    }
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, username in usernames.items():
            restricted_until = BASE_NOW + timedelta(days=1) if key == "restricted" else None
            status = "DISABLED" if key == "disabled" else "ACTIVE"
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status, restricted_until)"
                " VALUES (%s, 'unused-hash', 'M4.1临时用户', 'STUDENT', %s, %s) RETURNING id",
                (username, status, restricted_until),
            ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, '测试楼', 1, 'M4.1临时房间') RETURNING id",
            (f"M41测试室-{suffix}",),
        ).fetchone()[0]
        disabled_room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, status)"
            " VALUES (%s, '测试楼', 2, 'M4.1临时停用房间', 'DISABLED') RETURNING id",
            (f"M41停用室-{suffix}",),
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
        ]
        seat_ids = {}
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
        conn.execute(
            "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
            " VALUES (%s, %s, %s, %s)",
            (room_id, _at(DAY1, 18), _at(DAY1, 19), "M4.1临时闭馆"),
        )
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=list(user_ids.values()), room_ids=[room_id, disabled_room_id],
        ))
    return {
        "room_id": room_id,
        "disabled_room_id": disabled_room_id,
        "user_ids": user_ids,
        "seat_ids": seat_ids,
        "disabled_seat_id": disabled_seat_id,
        "room_ids": [room_id, disabled_room_id],
        "all_seat_ids": list(seat_ids.values()) + [disabled_seat_id],
        "all_user_ids": list(user_ids.values()),
    }


def _cleanup(data: dict) -> None:
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=data["all_user_ids"], room_ids=data["room_ids"])
        conn.execute("DELETE FROM sessions WHERE user_id = ANY(%s)", (data["all_user_ids"],))
        conn.execute(
            "DELETE FROM violations WHERE reservation_id IN ("
            "SELECT id FROM reservations WHERE user_id = ANY(%s) OR seat_id = ANY(%s))",
            (data["all_user_ids"], data["all_seat_ids"]),
        )
        conn.execute(
            "DELETE FROM reservations WHERE user_id = ANY(%s) OR seat_id = ANY(%s)",
            (data["all_user_ids"], data["all_seat_ids"]),
        )
        conn.execute("DELETE FROM room_closures WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM room_schedules WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM seats WHERE room_id = ANY(%s)", (data["room_ids"],))
        conn.execute("DELETE FROM study_rooms WHERE id = ANY(%s)", (data["room_ids"],))
        purge_audit_logs(conn, **ids)
        conn.execute("DELETE FROM users WHERE id = ANY(%s)", (data["all_user_ids"],))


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


def _create(scenario, start, end, *, actor="actor", seat="A01", now=BASE_NOW):
    return reservations_service.create_reservation(
        scenario["user_ids"][actor],
        scenario["seat_ids"][seat],
        start,
        end,
        now=now,
        profile="test",
    )


def _expect_error(error_type, code, callable_, *args, **kwargs):
    with pytest.raises(error_type) as info:
        callable_(*args, **kwargs)
    assert info.value.code == code
    return info.value


def test_real_db_a08_time_and_eligibility_rules(scenario):
    valid_specs = [
        (_at(TODAY, 11), _at(TODAY, 12), "A01"),
        (_at(DAY6, 10), _at(DAY6, 11), "A01"),
        (_at(DAY1, 8), _at(DAY1, 12), "A01"),
        (_at(DAY1, 13), _at(DAY1, 13, 30), "A01"),
        (_at(DAY1, 17), _at(DAY1, 18), "A01"),
    ]
    created = []
    for start, end, seat in valid_specs:
        row = _create(scenario, start, end, seat=seat)
        assert row["status"] == "BOOKED"
        assert row["start_time"] == start
        assert row["end_time"] == end
        created.append(row)
    assert len({row["id"] for row in created}) == len(valid_specs)

    invalid_specs = [
        (_at(TODAY, 9), _at(TODAY, 10), "A01"),
        (_at(DAY7, 10), _at(DAY7, 11), "A01"),
        (_at(DAY1, 21, 30), _at(DAY2, 0), "A01"),
        (_at(DAY1, 8), _at(DAY1, 12, 30), "A01"),
        (_at(DAY1, 21, 30), _at(DAY1, 22, 30), "A01"),
        (_at(DAY1, 20), _at(DAY1, 20), "A01"),
        (_at(DAY1, 8, 15), _at(DAY1, 9, 15), "A01"),
        (_at(DAY1, 20), _at(DAY1, 20, 45), "A01"),
        (_at(DAY4, 10), _at(DAY4, 11), "A01"),
        (_at(DAY1, 18, 30), _at(DAY1, 19, 30), "A01"),
        (_at(DAY1, 10), _at(DAY1, 11), "A04"),
    ]
    for start, end, seat in invalid_specs:
        _expect_error(
            reservations_service.ReservationValidationError,
            "INVALID_RESERVATION",
            _create,
            scenario,
            start,
            end,
            seat=seat,
        )
    _expect_error(
        reservations_service.ReservationValidationError,
        "INVALID_RESERVATION",
        reservations_service.create_reservation,
        scenario["user_ids"]["actor"],
        scenario["disabled_seat_id"],
        _at(DAY1, 10),
        _at(DAY1, 11),
        now=BASE_NOW,
        profile="test",
    )
    _expect_error(
        reservations_service.AccountNotEligible,
        "ACCOUNT_DISABLED",
        _create,
        scenario,
        _at(DAY1, 10),
        _at(DAY1, 11),
        actor="disabled",
    )
    _expect_error(
        reservations_service.AccountNotEligible,
        "ACCOUNT_RESTRICTED",
        _create,
        scenario,
        _at(DAY1, 10),
        _at(DAY1, 11),
        actor="restricted",
    )
    with database.transaction("test") as conn:
        count = conn.execute(
            "SELECT count(*) FROM reservations WHERE user_id = ANY(%s)",
            (scenario["all_user_ids"],),
        ).fetchone()[0]
    assert count == len(valid_specs)


def test_real_db_a09_quota_and_conflict_mapping(scenario):
    first = _create(scenario, _at(DAY1, 8), _at(DAY1, 12), seat="A01")
    second = _create(scenario, _at(DAY1, 13), _at(DAY1, 17), seat="A02")
    _expect_error(
        reservations_service.ReservationConflict,
        "DAILY_QUOTA_EXCEEDED",
        _create,
        scenario,
        _at(DAY1, 17, 30),
        _at(DAY1, 18),
        seat="A02",
    )
    cancelled = reservations_service.cancel_reservation(
        scenario["user_ids"]["actor"], second["id"], now=BASE_NOW, profile="test"
    )
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["cancelled_at"] == BASE_NOW
    repeated_cancel = reservations_service.cancel_reservation(
        scenario["user_ids"]["actor"], second["id"],
        now=_at(DAY1, 9), profile="test",
    )
    assert repeated_cancel == cancelled
    retried = _create(scenario, _at(DAY1, 17, 30), _at(DAY1, 18), seat="A02")
    assert retried["status"] == "BOOKED"

    _expect_error(
        reservations_service.ReservationConflict,
        "SEAT_TIME_CONFLICT",
        _create,
        scenario,
        _at(DAY1, 9),
        _at(DAY1, 10),
        actor="other",
        seat="A01",
    )
    control = _create(scenario, _at(DAY1, 9), _at(DAY1, 10), actor="other", seat="A03")
    assert control["status"] == "BOOKED"
    _expect_error(
        reservations_service.ReservationConflict,
        "USER_TIME_CONFLICT",
        _create,
        scenario,
        _at(DAY1, 9),
        _at(DAY1, 10),
        actor="actor",
        seat="A02",
    )
    with database.transaction("test") as conn:
        actor_count = conn.execute(
            "SELECT count(*) FROM reservations WHERE user_id = %s",
            (scenario["user_ids"]["actor"],),
        ).fetchone()[0]
        other_rows = conn.execute(
            "SELECT count(*) FROM reservations WHERE user_id = %s",
            (scenario["user_ids"]["other"],),
        ).fetchone()[0]
    assert actor_count == 3
    assert other_rows == 1


def test_real_db_r05_quota_counts_statuses(scenario):
    user_id = scenario["user_ids"]["actor"]
    seat_id = scenario["seat_ids"]["A01"]
    with database.transaction("test") as conn:
        bind_system(conn)
        conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)"
            " VALUES (%s, %s, %s, %s, 'COMPLETED', %s, %s)",
            (user_id, seat_id, _at(DAY2, 8), _at(DAY2, 12), _at(DAY2, 8), _at(DAY2, 9)),
        )
        conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, cancelled_at)"
            " VALUES (%s, %s, %s, %s, 'CANCELLED', %s)",
            (user_id, seat_id, _at(DAY2, 9), _at(DAY2, 13), _at(DAY2, 8, 30)),
        )
        conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status)"
            " VALUES (%s, %s, %s, %s, 'NO_SHOW')",
            (user_id, seat_id, _at(DAY2, 14), _at(DAY2, 18)),
        )
    now = _at(DAY2, 7)
    booked = reservations_service.create_reservation(
        user_id, seat_id, _at(DAY2, 13), _at(DAY2, 17), now=now, profile="test"
    )
    assert booked["status"] == "BOOKED"
    extra = reservations_service.create_reservation(
        user_id, seat_id, _at(DAY2, 17, 30), _at(DAY2, 18), now=now, profile="test"
    )
    assert extra["status"] == "BOOKED"


def test_real_db_a10_check_in_window_and_idempotent(scenario):
    actor = scenario["user_ids"]["actor"]
    seat_id = scenario["seat_ids"]["A01"]
    days = [DAY1, DAY2, DAY3, DAY6]
    reservation_ids = []
    for day in days:
        row = _create(scenario, _at(day, 14), _at(day, 17), seat="A01")
        reservation_ids.append(row["id"])

    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.check_in_reservation,
        actor,
        reservation_ids[0],
        now=_at(DAY1, 13, 49, 59),
        profile="test",
    )
    first_check = reservations_service.check_in_reservation(
        actor, reservation_ids[1], now=_at(DAY2, 13, 50), profile="test"
    )
    assert first_check["status"] == "CHECKED_IN"
    assert first_check["check_in_time"] == _at(DAY2, 13, 50)
    last_valid = reservations_service.check_in_reservation(
        actor, reservation_ids[2], now=_at(DAY3, 14, 14, 59), profile="test"
    )
    assert last_valid["status"] == "CHECKED_IN"
    assert last_valid["check_in_time"] == _at(DAY3, 14, 14, 59)
    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.check_in_reservation,
        actor,
        reservation_ids[3],
        now=_at(DAY6, 14, 15),
        profile="test",
    )
    repeated = reservations_service.check_in_reservation(
        actor, reservation_ids[1], now=_at(DAY2, 14, 0), profile="test"
    )
    assert repeated == first_check
    with database.transaction("test") as conn:
        statuses = {
            row[0]: (row[1], row[2])
            for row in conn.execute(
                "SELECT id, status, check_in_time FROM reservations WHERE id = ANY(%s)",
                (reservation_ids,),
            ).fetchall()
        }
    assert statuses[reservation_ids[0]] == ("BOOKED", None)
    assert statuses[reservation_ids[1]] == ("CHECKED_IN", _at(DAY2, 13, 50))
    assert statuses[reservation_ids[2]] == ("CHECKED_IN", _at(DAY3, 14, 14, 59))
    assert statuses[reservation_ids[3]] == ("BOOKED", None)


def test_real_db_a11_early_finish_rebook_and_state(scenario):
    actor = scenario["user_ids"]["actor"]
    other = scenario["user_ids"]["other"]
    seat_id = scenario["seat_ids"]["A01"]
    room_id = scenario["room_id"]
    reservation = _create(scenario, _at(DAY1, 14), _at(DAY1, 17), seat="A01")
    checked = reservations_service.check_in_reservation(
        actor, reservation["id"], now=_at(DAY1, 13, 55), profile="test"
    )
    assert checked["status"] == "CHECKED_IN"
    finished = reservations_service.finish_reservation(
        actor, reservation["id"], now=_at(DAY1, 15), profile="test"
    )
    assert finished["status"] == "COMPLETED"
    assert finished["check_out_time"] == _at(DAY1, 15)
    study_start = max(finished["start_time"], finished["check_in_time"])
    study_end = min(finished["end_time"], finished["check_out_time"])
    assert int((study_end - study_start).total_seconds() // 60) == 60
    repeated = reservations_service.finish_reservation(
        actor, reservation["id"], now=_at(DAY1, 15, 30), profile="test"
    )
    assert repeated == finished
    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.cancel_reservation,
        actor,
        reservation["id"],
        now=_at(DAY1, 15, 40),
        profile="test",
    )
    with database.transaction("test") as conn:
        available_after = conn.execute(
            "SELECT count(*) FROM get_available_seats(%s, %s, %s) WHERE seat_id = %s",
            (room_id, _at(DAY1, 15, 30), _at(DAY1, 16, 30), seat_id),
        ).fetchone()[0]
    assert available_after == 1
    rebooked = reservations_service.create_reservation(
        other, seat_id, _at(DAY1, 15, 30), _at(DAY1, 16, 30),
        now=_at(DAY1, 15), profile="test",
    )
    assert rebooked["status"] == "BOOKED"
    with database.transaction("test") as conn:
        available_later = conn.execute(
            "SELECT count(*) FROM get_available_seats(%s, %s, %s) WHERE seat_id = %s",
            (room_id, _at(DAY1, 15, 30), _at(DAY1, 16, 30), seat_id),
        ).fetchone()[0]
    assert available_later == 0


def test_real_db_ownership_and_state_conflicts(scenario):
    actor = scenario["user_ids"]["actor"]
    other = scenario["user_ids"]["other"]
    reservation = _create(scenario, _at(DAY1, 14), _at(DAY1, 17), seat="A01")
    own = reservations_service.get_reservation(actor, reservation["id"], profile="test")
    assert own == reservation
    own_list = reservations_service.list_reservations(actor, profile="test")
    assert [row["id"] for row in own_list] == [reservation["id"]]
    other_list = reservations_service.list_reservations(other, profile="test")
    assert other_list == []
    _expect_error(
        reservations_service.ReservationNotFound,
        "NOT_FOUND",
        reservations_service.get_reservation,
        other,
        reservation["id"],
        profile="test",
    )
    for operation in (
        lambda: reservations_service.cancel_reservation(other, reservation["id"], now=_at(DAY1, 9), profile="test"),
        lambda: reservations_service.check_in_reservation(other, reservation["id"], now=_at(DAY1, 13, 55), profile="test"),
        lambda: reservations_service.finish_reservation(other, reservation["id"], now=_at(DAY1, 14, 30), profile="test"),
    ):
        _expect_error(reservations_service.ReservationNotFound, "NOT_FOUND", operation)
    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.cancel_reservation,
        actor,
        reservation["id"],
        now=_at(DAY1, 14),
        profile="test",
    )
    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.finish_reservation,
        actor,
        reservation["id"],
        now=_at(DAY1, 14, 30),
        profile="test",
    )
    cancelled = reservations_service.cancel_reservation(
        actor, reservation["id"], now=_at(DAY1, 9), profile="test"
    )
    assert cancelled["status"] == "CANCELLED"
    _expect_error(
        reservations_service.ReservationConflict,
        "RESERVATION_STATE_CONFLICT",
        reservations_service.check_in_reservation,
        actor,
        reservation["id"],
        now=_at(DAY1, 13, 55),
        profile="test",
    )
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT status, cancelled_at FROM reservations WHERE id = %s",
            (reservation["id"],),
        ).fetchone()
    assert row == ("CANCELLED", _at(DAY1, 9))
