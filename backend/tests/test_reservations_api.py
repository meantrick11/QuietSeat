from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app import database
from app.api.reservations import current_time
from app.main import create_app
from audit_helpers import CLEANUP_REASON, bind_system, fixture_record_ids, purge_audit_logs

TEST_PASSWORD = "M42-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
MONDAY = date(2026, 12, 28) - timedelta(days=date(2026, 12, 28).isoweekday() - 1)
TODAY = MONDAY + timedelta(days=1)
BASE_NOW = datetime(TODAY.year, TODAY.month, TODAY.day, 10, 0, tzinfo=SHANGHAI)
DAY1 = TODAY + timedelta(days=1)
DAY2 = TODAY + timedelta(days=2)
DAY3 = TODAY + timedelta(days=3)
DAY7 = TODAY + timedelta(days=7)
M4_2_TABLES = (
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
    "sessions_id_seq",
)
RESERVATION_KEYS = {
    "id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    "created_at", "updated_at",
}


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in M4_2_TABLES}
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
        "actor": f"m42a{suffix}",
        "other": f"m42b{suffix}",
        "restricted": f"m42r{suffix}",
    }
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, username in usernames.items():
            stored = _hash_password(TEST_PASSWORD, secrets.token_bytes(16))
            restricted_until = BASE_NOW + timedelta(days=1) if key == "restricted" else None
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status, restricted_until)"
                " VALUES (%s, %s, 'M4.2临时用户', 'STUDENT', 'ACTIVE', %s) RETURNING id",
                (username, stored, restricted_until),
            ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, '测试楼', 1, 'M4.2临时房间') RETURNING id",
            (f"M42测试室-{suffix}",),
        ).fetchone()[0]
        for weekday in range(1, 6):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        seat_ids = {}
        seat_specs = [
            ("A01", 0, 0, True, True, False, "ACTIVE"),
            ("A02", 1, 0, False, False, True, "ACTIVE"),
            ("A03", 2, 0, True, False, True, "ACTIVE"),
            ("A04", 0, 1, True, True, True, "MAINTENANCE"),
        ]
        for number, x, y, power, window, quiet, status in seat_specs:
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y, has_power, is_window, is_quiet, status)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (room_id, number, x, y, power, window, quiet, status),
            ).fetchone()[0]
        conn.execute(
            "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
            " VALUES (%s, %s, %s, %s)",
            (room_id, _at(DAY1, 18), _at(DAY1, 19), "M4.2临时闭馆"),
        )
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=list(user_ids.values()), room_ids=[room_id],
        ))
    return {
        "room_id": room_id,
        "user_ids": user_ids,
        "usernames": usernames,
        "seat_ids": seat_ids,
        "all_seat_ids": list(seat_ids.values()),
        "all_user_ids": list(user_ids.values()),
    }


def _cleanup(data: dict) -> None:
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=data["all_user_ids"], room_ids=[data["room_id"]])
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
        conn.execute("DELETE FROM room_closures WHERE room_id = %s", (data["room_id"],))
        conn.execute("DELETE FROM room_schedules WHERE room_id = %s", (data["room_id"],))
        conn.execute("DELETE FROM seats WHERE room_id = %s", (data["room_id"],))
        conn.execute("DELETE FROM study_rooms WHERE id = %s", (data["room_id"],))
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


def _make_app():
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    clock = {"now": BASE_NOW}
    app_instance.dependency_overrides[current_time] = lambda: clock["now"]
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_instance), base_url="http://127.0.0.1")
    return client, clock


async def _login(client, username: str) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200


async def _create(client, seat_id: int, start: datetime, end: datetime):
    return await client.post(
        "/api/reservations",
        json={"seat_id": seat_id, "start_time": start.isoformat(), "end_time": end.isoformat()},
    )


def test_real_db_api_auth_and_create_validation(scenario):
    seat = scenario["seat_ids"]
    user_ids = scenario["user_ids"]

    async def run():
        anonymous, _ = _make_app()
        async with anonymous:
            unauth_create = await _create(anonymous, seat["A01"], _at(DAY1, 10), _at(DAY1, 11))
            assert unauth_create.status_code == 401
            assert unauth_create.json() == {"code": "UNAUTHENTICATED", "message": "请先登录"}
            unauth_list = await anonymous.get("/api/reservations")
            assert unauth_list.status_code == 401
            unauth_detail = await anonymous.get("/api/reservations/999999")
            assert unauth_detail.status_code == 401
            unauth_cancel = await anonymous.post("/api/reservations/999999/cancel")
            assert unauth_cancel.status_code == 401

        actor, clock = _make_app()
        async with actor:
            await _login(actor, scenario["usernames"]["actor"])
            created = await _create(actor, seat["A01"], _at(DAY1, 10), _at(DAY1, 11))
            assert created.status_code == 201
            body = created.json()
            assert set(body) == RESERVATION_KEYS
            assert "user_id" not in body
            assert body["seat_id"] == seat["A01"]
            assert body["status"] == "BOOKED"
            assert body["check_in_time"] is None
            assert datetime.fromisoformat(body["start_time"]) == _at(DAY1, 10)
            assert datetime.fromisoformat(body["end_time"]) == _at(DAY1, 11)
            assert "password" not in created.text.lower()
            assert "token" not in created.text.lower()

            extra = await actor.post(
                "/api/reservations",
                json={
                    "seat_id": seat["A01"],
                    "start_time": _at(DAY1, 12).isoformat(),
                    "end_time": _at(DAY1, 13).isoformat(),
                    "user_id": user_ids["other"],
                },
            )
            assert extra.status_code == 422
            assert extra.json()["code"] == "VALIDATION_ERROR"

            bad_requests = [
                (seat["A01"], _at(DAY1, 12), _at(DAY1, 13), "2026-12-30T12:00:00", "2026-12-30T13:00:00"),
                (seat["A01"], _at(DAY7, 10), _at(DAY7, 11), None, None),
                (seat["A01"], _at(DAY1, 12, 30), _at(DAY1, 17, 30), None, None),
                (seat["A01"], _at(DAY1, 18, 30), _at(DAY1, 19, 30), None, None),
                (seat["A04"], _at(DAY1, 12), _at(DAY1, 13), None, None),
            ]
            for seat_id, start, end, start_text, end_text in bad_requests:
                payload = {
                    "seat_id": seat_id,
                    "start_time": start_text or start.isoformat(),
                    "end_time": end_text or end.isoformat(),
                }
                response = await actor.post("/api/reservations", json=payload)
                assert response.status_code == 422
                assert response.json()["code"] == "INVALID_RESERVATION"

        restricted, _ = _make_app()
        async with restricted:
            await _login(restricted, scenario["usernames"]["restricted"])
            denied = await _create(restricted, seat["A01"], _at(DAY1, 12), _at(DAY1, 13))
            assert denied.status_code == 403
            assert denied.json()["code"] == "ACCOUNT_RESTRICTED"

        with database.transaction("test") as conn:
            rows = conn.execute(
                "SELECT user_id, seat_id, start_time, end_time, status FROM reservations"
                " WHERE user_id = ANY(%s)",
                (scenario["all_user_ids"],),
            ).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == user_ids["actor"]
        assert rows[0][4] == "BOOKED"

    asyncio.run(run())


def test_real_db_api_list_detail_pagination_and_ownership(scenario):
    seat = scenario["seat_ids"]

    async def run():
        actor, _ = _make_app()
        async with actor:
            await _login(actor, scenario["usernames"]["actor"])
            created_ids = []
            for day in (DAY1, DAY2, DAY3):
                response = await _create(actor, seat["A01"], _at(day, 8), _at(day, 9))
                assert response.status_code == 201
                created_ids.append(response.json()["id"])
            listing = await actor.get("/api/reservations")
            assert listing.status_code == 200
            payload = listing.json()
            assert set(payload) == {"items", "total"}
            assert payload["total"] == 3
            assert [item["id"] for item in payload["items"]] == list(reversed(created_ids))
            for item in payload["items"]:
                assert set(item) == RESERVATION_KEYS
            first_page = (await actor.get("/api/reservations", params={"page": 1, "page_size": 2})).json()
            assert first_page["total"] == 3
            assert [item["id"] for item in first_page["items"]] == [created_ids[2], created_ids[1]]
            second_page = (await actor.get("/api/reservations", params={"page": 2, "page_size": 2})).json()
            assert [item["id"] for item in second_page["items"]] == [created_ids[0]]
            third_page = (await actor.get("/api/reservations", params={"page": 3, "page_size": 2})).json()
            assert third_page["items"] == []
            assert third_page["total"] == 3
            for params in ({"page": 0}, {"page_size": 101}):
                invalid_page = await actor.get("/api/reservations", params=params)
                assert invalid_page.status_code == 422
                assert invalid_page.json()["code"] == "VALIDATION_ERROR"
            detail = await actor.get(f"/api/reservations/{created_ids[0]}")
            assert detail.status_code == 200
            assert set(detail.json()) == RESERVATION_KEYS
            assert detail.json()["id"] == created_ids[0]
            missing = await actor.get("/api/reservations/999999999")
            assert missing.status_code == 404
            assert missing.json() == {"code": "NOT_FOUND", "message": "预约不存在"}

        other, _ = _make_app()
        async with other:
            await _login(other, scenario["usernames"]["other"])
            other_list = await other.get("/api/reservations")
            assert other_list.status_code == 200
            assert other_list.json() == {"items": [], "total": 0}
            foreign_detail = await other.get(f"/api/reservations/{created_ids[0]}")
            assert foreign_detail.status_code == 404
            assert foreign_detail.json() == {"code": "NOT_FOUND", "message": "预约不存在"}

    asyncio.run(run())


def test_real_db_api_cancel_checkin_checkout_and_idempotency(scenario):
    seat = scenario["seat_ids"]

    async def run():
        actor, clock = _make_app()
        async with actor:
            await _login(actor, scenario["usernames"]["actor"])
            created = await _create(actor, seat["A01"], _at(DAY1, 14), _at(DAY1, 17))
            assert created.status_code == 201
            first_id = created.json()["id"]
            cancelled = await actor.post(f"/api/reservations/{first_id}/cancel")
            assert cancelled.status_code == 200
            cancelled_body = cancelled.json()
            assert cancelled_body["status"] == "CANCELLED"
            assert datetime.fromisoformat(cancelled_body["cancelled_at"]) == BASE_NOW
            clock["now"] = _at(DAY1, 9)
            repeated_cancel = await actor.post(f"/api/reservations/{first_id}/cancel")
            assert repeated_cancel.status_code == 200
            assert repeated_cancel.json() == cancelled_body
            clock["now"] = _at(DAY1, 13, 55)
            cancelled_check_in = await actor.post(f"/api/reservations/{first_id}/check-in")
            assert cancelled_check_in.status_code == 409
            assert cancelled_check_in.json()["code"] == "RESERVATION_STATE_CONFLICT"
            cancelled_check_out = await actor.post(f"/api/reservations/{first_id}/check-out")
            assert cancelled_check_out.status_code == 409
            assert cancelled_check_out.json()["code"] == "RESERVATION_STATE_CONFLICT"

            clock["now"] = BASE_NOW
            second = await _create(actor, seat["A02"], _at(DAY1, 14), _at(DAY1, 17))
            assert second.status_code == 201
            second_id = second.json()["id"]
            clock["now"] = _at(DAY1, 13, 49, 59)
            too_early = await actor.post(f"/api/reservations/{second_id}/check-in")
            assert too_early.status_code == 409
            assert too_early.json()["code"] == "RESERVATION_STATE_CONFLICT"
            clock["now"] = _at(DAY1, 13, 50)
            checked_in = await actor.post(f"/api/reservations/{second_id}/check-in")
            assert checked_in.status_code == 200
            checked_body = checked_in.json()
            assert checked_body["status"] == "CHECKED_IN"
            assert datetime.fromisoformat(checked_body["check_in_time"]) == _at(DAY1, 13, 50)
            clock["now"] = _at(DAY1, 14)
            repeated_check_in = await actor.post(f"/api/reservations/{second_id}/check-in")
            assert repeated_check_in.status_code == 200
            assert repeated_check_in.json() == checked_body
            cancel_checked_in = await actor.post(f"/api/reservations/{second_id}/cancel")
            assert cancel_checked_in.status_code == 409
            assert cancel_checked_in.json()["code"] == "RESERVATION_STATE_CONFLICT"
            clock["now"] = _at(DAY1, 14, 30)
            finished = await actor.post(f"/api/reservations/{second_id}/check-out")
            assert finished.status_code == 200
            finished_body = finished.json()
            assert finished_body["status"] == "COMPLETED"
            assert datetime.fromisoformat(finished_body["check_out_time"]) == _at(DAY1, 14, 30)
            clock["now"] = _at(DAY1, 15)
            repeated_finish = await actor.post(f"/api/reservations/{second_id}/check-out")
            assert repeated_finish.status_code == 200
            assert repeated_finish.json() == finished_body
            cancel_completed = await actor.post(f"/api/reservations/{second_id}/cancel")
            assert cancel_completed.status_code == 409
            checkin_completed = await actor.post(f"/api/reservations/{second_id}/check-in")
            assert checkin_completed.status_code == 409

        other, other_clock = _make_app()
        async with other:
            await _login(other, scenario["usernames"]["other"])
            other_clock["now"] = _at(DAY1, 15)
            foreign_cancel = await other.post(f"/api/reservations/{first_id}/cancel")
            assert foreign_cancel.status_code == 404
            assert foreign_cancel.json() == {"code": "NOT_FOUND", "message": "预约不存在"}
            foreign_finish = await other.post(f"/api/reservations/{second_id}/check-out")
            assert foreign_finish.status_code == 404
            rebooked = await _create(other, seat["A02"], _at(DAY1, 15, 30), _at(DAY1, 16, 30))
            assert rebooked.status_code == 201
            assert rebooked.json()["status"] == "BOOKED"

        with database.transaction("test") as conn:
            first_row = conn.execute(
                "SELECT status, cancelled_at, check_in_time, check_out_time FROM reservations WHERE id = %s",
                (first_id,),
            ).fetchone()
            second_row = conn.execute(
                "SELECT status, cancelled_at, check_in_time, check_out_time FROM reservations WHERE id = %s",
                (second_id,),
            ).fetchone()
        assert first_row == ("CANCELLED", BASE_NOW, None, None)
        assert second_row == ("COMPLETED", None, _at(DAY1, 13, 50), _at(DAY1, 14, 30))

    asyncio.run(run())


def test_real_db_api_conflict_and_quota_mapping(scenario):
    seat = scenario["seat_ids"]

    async def run():
        actor, _ = _make_app()
        async with actor:
            await _login(actor, scenario["usernames"]["actor"])
            first = await _create(actor, seat["A01"], _at(DAY2, 8), _at(DAY2, 12))
            assert first.status_code == 201
            second = await _create(actor, seat["A02"], _at(DAY2, 13), _at(DAY2, 17))
            assert second.status_code == 201
            quota = await _create(actor, seat["A02"], _at(DAY2, 17, 30), _at(DAY2, 18))
            assert quota.status_code == 409
            assert quota.json()["code"] == "DAILY_QUOTA_EXCEEDED"
            conflict_base = await _create(actor, seat["A01"], _at(DAY1, 8), _at(DAY1, 12))
            assert conflict_base.status_code == 201
            user_conflict = await _create(actor, seat["A03"], _at(DAY1, 9), _at(DAY1, 10))
            assert user_conflict.status_code == 409
            assert user_conflict.json()["code"] == "USER_TIME_CONFLICT"
            for response in (quota, user_conflict):
                assert set(response.json()) == {"code", "message"}
                assert "Traceback" not in response.text
                assert "psycopg" not in response.text

        other, _ = _make_app()
        async with other:
            await _login(other, scenario["usernames"]["other"])
            seat_conflict = await _create(other, seat["A01"], _at(DAY2, 9), _at(DAY2, 10))
            assert seat_conflict.status_code == 409
            assert seat_conflict.json()["code"] == "SEAT_TIME_CONFLICT"

        restricted, _ = _make_app()
        async with restricted:
            await _login(restricted, scenario["usernames"]["restricted"])
            denied = await _create(restricted, seat["A03"], _at(DAY2, 10), _at(DAY2, 11))
            assert denied.status_code == 403
            assert denied.json()["code"] == "ACCOUNT_RESTRICTED"

        with database.transaction("test") as conn:
            actor_count = conn.execute(
                "SELECT count(*) FROM reservations WHERE user_id = %s",
                (scenario["user_ids"]["actor"],),
            ).fetchone()[0]
            other_count = conn.execute(
                "SELECT count(*) FROM reservations WHERE user_id = %s",
                (scenario["user_ids"]["other"],),
            ).fetchone()[0]
        assert actor_count == 3
        assert other_count == 0

    asyncio.run(run())
