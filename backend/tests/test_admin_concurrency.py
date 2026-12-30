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
from app.api import admin as admin_api
from app.api import reservations as reservation_api
from app.main import create_app
from app.repositories import admin as admin_repository
from app.repositories import reservations as reservation_repository
from app.services import reservations as reservation_service
from audit_helpers import (
    CLEANUP_REASON,
    bind_admin,
    bind_student,
    bind_system,
    fixture_record_ids,
    purge_audit_logs,
)

TEST_PASSWORD = "M61-Conc-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
DAY1 = date(2027, 1, 5)
DAY2 = date(2027, 1, 6)
BOOK_NOW = datetime(2027, 1, 4, 9, 0, tzinfo=SHANGHAI)
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
SEQUENCES = (
    "users_id_seq", "study_rooms_id_seq", "seats_id_seq", "room_closures_id_seq",
    "reservations_id_seq", "violations_id_seq", "sessions_id_seq",
)
USERS_PATH = "/api/admin/" + "users"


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
        "admin1": f"m61ca{suffix}",
        "admin2": f"m61cb{suffix}",
        "actor": f"m61cs{suffix}",
        "other": f"m61ct{suffix}",
    }
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, username in usernames.items():
            role = "ADMIN" if key.startswith("admin") else "STUDENT"
            stored = _hash_password(TEST_PASSWORD, secrets.token_bytes(16))
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status)"
                " VALUES (%s, %s, %s, %s, 'ACTIVE') RETURNING id",
                (username, stored, f"M61并发-{key}", role),
            ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, %s, 1, %s) RETURNING id",
            (f"M61并发室-{suffix}", f"M61并发楼-{suffix}", "M61并发临时房间"),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        seat_ids = {}
        for index, number in enumerate(("A01", "A02", "A03")):
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, %s, %s, 0) RETURNING id",
                (room_id, number, index),
            ).fetchone()[0]
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=list(user_ids.values()), room_ids=[room_id],
        ))
    return {
        "suffix": suffix,
        "room_id": room_id,
        "seat_ids": seat_ids,
        "user_ids": user_ids,
        "usernames": usernames,
        "all_user_ids": list(user_ids.values()),
    }


def _cleanup(data: dict) -> None:
    users = data["all_user_ids"]
    room_id = data["room_id"]
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        ids = fixture_record_ids(conn, user_ids=users, room_ids=[room_id])
        conn.execute("DELETE FROM sessions WHERE user_id = ANY(%s)", (users,))
        conn.execute(
            "DELETE FROM violations WHERE reservation_id IN ("
            "SELECT id FROM reservations WHERE user_id = ANY(%s)"
            " OR seat_id IN (SELECT id FROM seats WHERE room_id = %s))",
            (users, room_id),
        )
        conn.execute(
            "DELETE FROM reservations WHERE user_id = ANY(%s)"
            " OR seat_id IN (SELECT id FROM seats WHERE room_id = %s)",
            (users, room_id),
        )
        conn.execute("DELETE FROM room_closures WHERE room_id = %s", (room_id,))
        conn.execute("DELETE FROM room_schedules WHERE room_id = %s", (room_id,))
        conn.execute("DELETE FROM seats WHERE room_id = %s", (room_id,))
        conn.execute("DELETE FROM study_rooms WHERE id = %s", (room_id,))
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


def _make_app(clock):
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    app_instance.dependency_overrides[admin_api.clock_provider] = lambda: (lambda: clock["now"])
    app_instance.dependency_overrides[reservation_api.current_time] = lambda: clock["now"]
    return app_instance


def _client(app_instance):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_instance, raise_app_exceptions=False),
        base_url="http://127.0.0.1",
    )


async def _login(client, username: str) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200


def _insert_reservation(data, user_key, seat_key, start, end, *, status="BOOKED", check_in_time=None):
    with database.transaction("test") as conn:
        bind_system(conn)
        return conn.execute(
            "INSERT INTO reservations"
            " (user_id, seat_id, start_time, end_time, status, check_in_time)"
            " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (
                data["user_ids"][user_key], data["seat_ids"][seat_key], start, end,
                status, check_in_time,
            ),
        ).fetchone()[0]


async def _wait_event(event: threading.Event, timeout: float = 5.0) -> None:
    ok = await asyncio.to_thread(event.wait, timeout)
    assert ok, "同步事件等待超时"


def _target_lock_snapshot(waiter_pid: int, blocker_pid: int, relation: str):
    with database.transaction("test") as conn:
        row = conn.execute(
            "SELECT wait_event_type, wait_event, pg_blocking_pids(pid)"
            " FROM pg_stat_activity WHERE pid = %s",
            (waiter_pid,),
        ).fetchone()
    if row is None:
        return None
    blocking = list(row[2] or [])
    proven = row[0] == "Lock" and blocker_pid in blocking
    return {
        "lock_wait": 1 if proven else 0,
        "waiter_pid": waiter_pid,
        "blocker_pid": blocker_pid,
        "wait_event_type": row[0],
        "wait_event": row[1],
        "blocking_pids": blocking,
        "relation": relation,
    }


async def _wait_target_lock(
    waiter_pid: int, blocker_pid: int, relation: str, timeout: float = 5.0,
) -> dict:
    assert waiter_pid and blocker_pid and waiter_pid != blocker_pid, (
        waiter_pid, blocker_pid,
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    last = None
    while loop.time() < deadline:
        snapshot = await asyncio.to_thread(
            _target_lock_snapshot, waiter_pid, blocker_pid, relation,
        )
        if snapshot is not None and snapshot["lock_wait"] == 1:
            return snapshot
        last = snapshot
        await asyncio.sleep(0.01)
    raise AssertionError(
        f"未证明目标锁等待关系 waiter={waiter_pid} blocker={blocker_pid}"
        f" relation={relation} last={last}"
    )


def _capture_lock_attempt(monkeypatch, repository_module, attr):
    capture = {"event": threading.Event(), "pid": None}
    orig = getattr(repository_module, attr)

    def hook(conn, *args, **kwargs):
        capture["pid"] = conn.info.backend_pid
        capture["event"].set()
        return orig(conn, *args, **kwargs)

    monkeypatch.setattr(repository_module, attr, hook)
    return capture


def _reset_capture(capture: dict) -> None:
    capture["event"] = threading.Event()
    capture["pid"] = None


def _reconcile(scenario: dict, *, expected_active: int) -> dict:
    seat_ids = list(scenario["seat_ids"].values())
    with database.transaction("test") as conn:
        active = conn.execute(
            "SELECT count(*) FROM reservations"
            " WHERE seat_id = ANY(%s) AND status IN ('BOOKED', 'CHECKED_IN')",
            (seat_ids,),
        ).fetchone()[0]
        anomalies = conn.execute(
            "SELECT r.id"
            " FROM reservations r"
            " JOIN seats s ON s.id = r.seat_id"
            " JOIN study_rooms rm ON rm.id = s.room_id"
            " LEFT JOIN room_schedules rs"
            "   ON rs.room_id = rm.id"
            "  AND rs.weekday = extract(isodow FROM (r.start_time AT TIME ZONE 'Asia/Shanghai'))"
            " WHERE r.seat_id = ANY(%s)"
            "   AND r.status IN ('BOOKED', 'CHECKED_IN')"
            "   AND (s.status <> 'ACTIVE'"
            "        OR rm.status <> 'ACTIVE'"
            "        OR rs.weekday IS NULL"
            "        OR (r.start_time AT TIME ZONE 'Asia/Shanghai')::time < rs.open_time"
            "        OR (r.end_time AT TIME ZONE 'Asia/Shanghai')::time > rs.close_time"
            "        OR EXISTS (SELECT 1 FROM room_closures c"
            "                   WHERE c.room_id = rm.id"
            "                     AND c.start_time < r.end_time"
            "                     AND c.end_time > r.start_time))",
            (seat_ids,),
        ).fetchall()
    assert active == expected_active, (active, expected_active)
    assert anomalies == [], anomalies
    return {"active": active, "anomalies": len(anomalies)}


def _config_snapshot(scenario: dict) -> dict:
    with database.transaction("test") as conn:
        seat = conn.execute(
            "SELECT status FROM seats WHERE id = %s", (scenario["seat_ids"]["A01"],),
        ).fetchone()[0]
        schedule = conn.execute(
            "SELECT to_char(close_time, 'HH24:MI') FROM room_schedules"
            " WHERE room_id = %s AND weekday = 2",
            (scenario["room_id"],),
        ).fetchone()[0]
        closures = conn.execute(
            "SELECT count(*) FROM room_closures WHERE room_id = %s",
            (scenario["room_id"],),
        ).fetchone()[0]
    return {"seat_status": seat, "schedule_close": schedule, "closures": closures}



def _make_sync() -> dict:
    return {
        "barrier": threading.Barrier(2, timeout=5),
        "lock": threading.Lock(),
        "attempt_pids": [],
        "both_attempting": threading.Event(),
        "first_acquired": threading.Event(),
        "first_release": threading.Event(),
        "blocker_pid": None,
        "order": [],
    }


def _barrier_hook(sync: dict, orig):
    def hook(conn, *args, **kwargs):
        pid = conn.info.backend_pid
        sync["barrier"].wait()
        with sync["lock"]:
            sync["attempt_pids"].append(pid)
            if len(sync["attempt_pids"]) >= 2:
                sync["both_attempting"].set()
        result = orig(conn, *args, **kwargs)
        with sync["lock"]:
            mine = len(sync["order"]) + 1
            sync["order"].append(mine)
            if sync["blocker_pid"] is None:
                sync["blocker_pid"] = pid
                first = True
            else:
                first = False
        if first:
            sync["first_acquired"].set()
            assert sync["first_release"].wait(8)
        return result

    return hook


def _barrier_lock_hook(monkeypatch, repository_module, attr):
    sync = _make_sync()
    orig = getattr(repository_module, attr)
    monkeypatch.setattr(repository_module, attr, _barrier_hook(sync, orig))
    return sync


async def _run_barrier_pair(sync: dict, relation: str, coro_factory):
    async def runner():
        return await coro_factory()

    task = asyncio.create_task(runner())
    await _wait_event(sync["first_acquired"])
    await _wait_event(sync["both_attempting"])
    with sync["lock"]:
        blocker = sync["blocker_pid"]
        waiter = next(pid for pid in sync["attempt_pids"] if pid != blocker)
    lock_evidence = await _wait_target_lock(waiter, blocker, relation)
    sync["first_release"].set()
    responses = await asyncio.wait_for(task, timeout=15)
    return responses, lock_evidence, sync["order"]


def _log(kind: str, phase: str, **details):
    print("CONCURRENCY " + json.dumps(
        {"kind": kind, "phase": phase, **details}, ensure_ascii=False, sort_keys=True,
    ))


def _admin_request(kind: str, scenario: dict, payload_clock: dict):
    if kind == "seat":
        return (
            "PATCH", f"/api/admin/seats/{scenario['seat_ids']['A01']}",
            {"changes": {"status": "MAINTENANCE"}, "expected": {"status": "ACTIVE"}, "reason": "并发维修"},
            "seat_updated",
        )
    if kind == "schedule":
        return (
            "PUT", f"/api/admin/rooms/{scenario['room_id']}/schedules/2",
            {
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "15:00"},
                "reason": "并发缩短计划",
            },
            "schedule_updated",
        )
    return (
        "POST", f"/api/admin/rooms/{scenario['room_id']}/closures",
        {
            "start_time": _at(DAY1, 14).isoformat(), "end_time": _at(DAY1, 16).isoformat(),
            "reason": "并发闭馆",
        },
        "closure_inserted",
    )


def _expected_config(kind: str, changed: bool) -> dict:
    if kind == "seat":
        return {"seat_status": "MAINTENANCE" if changed else "ACTIVE", "schedule_close": "22:00", "closures": 0}
    if kind == "schedule":
        return {"seat_status": "ACTIVE", "schedule_close": "15:00" if changed else "22:00", "closures": 0}
    return {"seat_status": "ACTIVE", "schedule_close": "22:00", "closures": 1 if changed else 0}


def _student_payload(scenario: dict):
    return {
        "seat_id": scenario["seat_ids"]["A01"],
        "start_time": _at(DAY1, 14).isoformat(),
        "end_time": _at(DAY1, 16).isoformat(),
    }


async def _run_student_first(kind: str, scenario: dict, monkeypatch):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin = _client(app_instance)
    student = _client(app_instance)
    try:
        await _login(admin, scenario["usernames"]["admin1"])
        await _login(student, scenario["usernames"]["actor"])
        locked = threading.Event()
        release = threading.Event()
        admin_attempting = threading.Event()
        pids = {}
        order = []
        orig_student_lock = reservation_repository.lock_room
        orig_admin_lock = admin_repository.lock_room

        def student_hook(conn, room_id):
            row = orig_student_lock(conn, room_id)
            pids["student"] = conn.info.backend_pid
            order.append("student_room_lock")
            locked.set()
            assert release.wait(8)
            return row

        def admin_hook(conn, room_id):
            pids["admin"] = conn.info.backend_pid
            admin_attempting.set()
            return orig_admin_lock(conn, room_id)

        monkeypatch.setattr(reservation_repository, "lock_room", student_hook)
        monkeypatch.setattr(admin_repository, "lock_room", admin_hook)
        student_task = asyncio.create_task(student.post("/api/reservations", json=_student_payload(scenario)))
        await _wait_event(locked)
        method, path, payload, _ = _admin_request(kind, scenario, _at(DAY1, 9))
        admin_task = asyncio.create_task(admin.request(method, path, json=payload))
        await _wait_event(admin_attempting)
        lock_evidence = await _wait_target_lock(pids["admin"], pids["student"], "study_rooms")
        order.append("admin_lock_wait_proven")
        release.set()
        student_response = await asyncio.wait_for(student_task, timeout=15)
        admin_response = await asyncio.wait_for(admin_task, timeout=15)
        order.append("student_released")
        assert student_response.status_code == 201, student_response.text
        assert admin_response.status_code == 409, admin_response.text
        admin_body = admin_response.json()
        assert admin_body["code"] == "ACTIVE_RESERVATION_CONFLICT"
        assert admin_body["conflict_count"] == 1
        assert admin_body["conflicts"][0]["reservation_id"] == student_response.json()["id"]
        assert _config_snapshot(scenario) == _expected_config(kind, False)
        reconcile = _reconcile(scenario, expected_active=1)
        _log(kind, "student_first", student_status=201, admin_status=409,
             order=order, config=_config_snapshot(scenario), **lock_evidence, **reconcile)
    finally:
        await admin.aclose()
        await student.aclose()


@pytest.mark.parametrize("kind", ["seat", "schedule", "closure"])
def test_a14_concurrency_student_first(scenario, monkeypatch, kind):
    asyncio.run(_run_student_first(kind, scenario, monkeypatch))


async def _run_admin_first(kind: str, scenario: dict, monkeypatch):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin = _client(app_instance)
    student = _client(app_instance)
    try:
        await _login(admin, scenario["usernames"]["admin1"])
        await _login(student, scenario["usernames"]["actor"])
        locked = threading.Event()
        release = threading.Event()
        student_attempting = threading.Event()
        pids = {}
        order = []
        orig_student_lock = reservation_repository.lock_room
        orig_admin_lock = admin_repository.lock_room

        def admin_hook(conn, room_id):
            row = orig_admin_lock(conn, room_id)
            pids["admin"] = conn.info.backend_pid
            order.append("admin_room_lock")
            locked.set()
            assert release.wait(8)
            return row

        def student_hook(conn, room_id):
            pids["student"] = conn.info.backend_pid
            student_attempting.set()
            return orig_student_lock(conn, room_id)

        monkeypatch.setattr(reservation_repository, "lock_room", student_hook)
        monkeypatch.setattr(admin_repository, "lock_room", admin_hook)
        method, path, payload, _ = _admin_request(kind, scenario, _at(DAY1, 9))
        admin_task = asyncio.create_task(admin.request(method, path, json=payload))
        await _wait_event(locked)
        student_task = asyncio.create_task(student.post("/api/reservations", json=_student_payload(scenario)))
        await _wait_event(student_attempting)
        lock_evidence = await _wait_target_lock(pids["student"], pids["admin"], "study_rooms")
        order.append("student_lock_wait_proven")
        release.set()
        admin_response = await asyncio.wait_for(admin_task, timeout=15)
        student_response = await asyncio.wait_for(student_task, timeout=15)
        order.append("admin_released")
        assert admin_response.status_code in {200, 201}, admin_response.text
        assert student_response.status_code == 422, student_response.text
        assert student_response.json()["code"] == "INVALID_RESERVATION"
        assert _config_snapshot(scenario) == _expected_config(kind, True)
        reconcile = _reconcile(scenario, expected_active=0)
        _log(kind, "admin_first", admin_status=admin_response.status_code, student_status=422,
             student_code=student_response.json()["code"], order=order,
             config=_config_snapshot(scenario), **lock_evidence, **reconcile)
    finally:
        await admin.aclose()
        await student.aclose()


@pytest.mark.parametrize("kind", ["seat", "schedule", "closure"])
def test_a14_concurrency_admin_first(scenario, monkeypatch, kind):
    asyncio.run(_run_admin_first(kind, scenario, monkeypatch))


async def _run_admin_rollback(kind: str, scenario: dict, monkeypatch):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin = _client(app_instance)
    student = _client(app_instance)
    try:
        await _login(admin, scenario["usernames"]["admin1"])
        await _login(student, scenario["usernames"]["actor"])
        updated = threading.Event()
        release = threading.Event()
        student_attempting = threading.Event()
        pids = {}
        order = []
        with database.transaction("test") as conn:
            baseline_audit = {
                row[0]: row for row in conn.execute(
                    "SELECT id, operator_id, operation, table_name, record_id,"
                    " old_data, new_data, reason FROM audit_logs"
                ).fetchall()
            }
        if kind == "seat":
            attr = "update_seat_fields"
        elif kind == "schedule":
            attr = "upsert_schedule"
        else:
            attr = "insert_closure"
        orig_write = getattr(admin_repository, attr)
        orig_student_lock = reservation_repository.lock_room

        def hook(conn, *args, **kwargs):
            result = orig_write(conn, *args, **kwargs)
            pids["admin"] = conn.info.backend_pid
            order.append(f"admin_{attr}_done")
            updated.set()
            assert release.wait(8)
            raise RuntimeError("forced rollback for M6.1 concurrency test")

        def student_hook(conn, room_id):
            pids["student"] = conn.info.backend_pid
            student_attempting.set()
            return orig_student_lock(conn, room_id)

        monkeypatch.setattr(admin_repository, attr, hook)
        monkeypatch.setattr(reservation_repository, "lock_room", student_hook)
        method, path, payload, _ = _admin_request(kind, scenario, _at(DAY1, 9))
        admin_task = asyncio.create_task(admin.request(method, path, json=payload))
        await _wait_event(updated)
        student_task = asyncio.create_task(student.post("/api/reservations", json=_student_payload(scenario)))
        await _wait_event(student_attempting)
        lock_evidence = await _wait_target_lock(pids["student"], pids["admin"], "study_rooms")
        order.append("student_lock_wait_proven")
        release.set()
        admin_response = await asyncio.wait_for(admin_task, timeout=15)
        student_response = await asyncio.wait_for(student_task, timeout=15)
        order.append("admin_forced_rollback")
        assert admin_response.status_code == 500
        assert student_response.status_code == 201, student_response.text
        assert _config_snapshot(scenario) == _expected_config(kind, False)
        reconcile = _reconcile(scenario, expected_active=1)
        with database.transaction("test") as conn:
            current_rows = conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason FROM audit_logs ORDER BY id"
            ).fetchall()
        current_audit = {row[0]: row for row in current_rows}
        assert set(baseline_audit) <= set(current_audit)
        for row_id, row in baseline_audit.items():
            assert current_audit[row_id] == row
        new_rows = [row for row_id, row in current_audit.items() if row_id not in baseline_audit]
        admin_id = scenario["user_ids"]["admin1"]
        actor_id = scenario["user_ids"]["actor"]
        student_reservation_id = student_response.json()["id"]
        assert len(new_rows) == 1
        audit = new_rows[0]
        assert audit[1] == actor_id
        assert audit[2] == "INSERT"
        assert audit[3] == "reservations"
        assert audit[4] == str(student_reservation_id)
        assert audit[5] is None
        assert audit[7] == "学生创建预约"
        assert set(audit[6]) <= {
            "user_id", "seat_id", "start_time", "end_time", "status",
            "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
        }
        assert audit[6]["user_id"] == actor_id
        assert audit[6]["seat_id"] == scenario["seat_ids"]["A01"]
        assert audit[6]["status"] == "BOOKED"
        assert not any(row[1] == admin_id for row in new_rows)
        if kind == "seat":
            assert not any(
                row[3] == "seats" and row[4] == str(scenario["seat_ids"]["A01"]) and row[2] == "UPDATE"
                for row in new_rows
            )
        elif kind == "schedule":
            assert not any(
                row[3] == "room_schedules" and row[4] == f"{scenario['room_id']}:2" and row[2] == "UPDATE"
                for row in new_rows
            )
        else:
            assert not any(row[3] == "room_closures" for row in new_rows)
        assert [row[0] for row in new_rows] == [audit[0]]
        audit_count = len(current_audit)
        _log(kind, "admin_rollback", admin_status=500, student_status=201,
             order=order, audit_logs=audit_count, audit_new=len(new_rows),
             student_audit_operator=audit[1], student_audit_record_id=audit[4],
             config=_config_snapshot(scenario), **lock_evidence, **reconcile)
    finally:
        await admin.aclose()
        await student.aclose()


@pytest.mark.parametrize("kind", ["seat", "schedule", "closure"])
def test_a14_concurrency_admin_rollback(scenario, monkeypatch, kind):
    asyncio.run(_run_admin_rollback(kind, scenario, monkeypatch))


async def _run_two_admin_expected(kind: str, scenario: dict, monkeypatch):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin1 = _client(app_instance)
    admin2 = _client(app_instance)
    try:
        await _login(admin1, scenario["usernames"]["admin1"])
        await _login(admin2, scenario["usernames"]["admin2"])
        sync = _barrier_lock_hook(monkeypatch, admin_repository, "lock_room")
        if kind == "seat":
            method = "PATCH"
            path = f"/api/admin/seats/{scenario['seat_ids']['A01']}"
            payload1 = {"changes": {"status": "MAINTENANCE"}, "expected": {"status": "ACTIVE"}, "reason": "甲修改"}
            payload2 = {"changes": {"status": "DISABLED"}, "expected": {"status": "ACTIVE"}, "reason": "乙修改"}
        else:
            method = "PUT"
            path = f"/api/admin/rooms/{scenario['room_id']}/schedules/2"
            payload1 = {
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "08:00", "close_time": "15:00"}, "reason": "甲缩短",
            }
            payload2 = {
                "expected": {"open_time": "08:00", "close_time": "22:00"},
                "schedule": {"open_time": "09:00", "close_time": "22:00"}, "reason": "乙缩短",
            }
        responses, lock_evidence, order = await _run_barrier_pair(
            sync, "study_rooms",
            lambda: asyncio.gather(
                admin1.request(method, path, json=payload1),
                admin2.request(method, path, json=payload2),
            ),
        )
        statuses = [r.status_code for r in responses]
        assert sorted(statuses) == [200, 409], [(r.status_code, r.text) for r in responses]
        loser = responses[0] if responses[0].status_code == 409 else responses[1]
        assert loser.json()["code"] == "STALE_WRITE"
        assert set(loser.json()["current"]) >= ({"status"} if kind == "seat" else {"weekday", "open_time", "close_time"})
        config = _config_snapshot(scenario)
        if kind == "seat":
            assert config["seat_status"] in {"MAINTENANCE", "DISABLED"}
        else:
            assert config["schedule_close"] in {"15:00", "22:00"}
        _log(kind, "two_admins_expected", statuses=statuses, loser_code=loser.json()["code"],
             lock_order=order, config=config, db_check="config_and_loser_current",
             **lock_evidence)
    finally:
        await admin1.aclose()
        await admin2.aclose()


@pytest.mark.parametrize("kind", ["seat", "schedule"])
def test_two_admins_expected_concurrency(scenario, monkeypatch, kind):
    asyncio.run(_run_two_admin_expected(kind, scenario, monkeypatch))


async def _run_closure_concurrency(scenario: dict, monkeypatch, *, identical: bool):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin1 = _client(app_instance)
    admin2 = _client(app_instance)
    try:
        await _login(admin1, scenario["usernames"]["admin1"])
        await _login(admin2, scenario["usernames"]["admin2"])
        sync = _barrier_lock_hook(monkeypatch, admin_repository, "lock_room")
        path = f"/api/admin/rooms/{scenario['room_id']}/closures"
        payload1 = {
            "start_time": _at(DAY1, 16).isoformat(), "end_time": _at(DAY1, 17).isoformat(),
            "reason": "闭馆一",
        }
        payload2 = {
            "start_time": _at(DAY1, 16).isoformat() if identical else _at(DAY1, 16, 30).isoformat(),
            "end_time": _at(DAY1, 17).isoformat() if identical else _at(DAY1, 17, 30).isoformat(),
            "reason": "闭馆二",
        }
        responses, lock_evidence, order = await _run_barrier_pair(
            sync, "study_rooms",
            lambda: asyncio.gather(
                admin1.post(path, json=payload1), admin2.post(path, json=payload2),
            ),
        )
        statuses = [r.status_code for r in responses]
        with database.transaction("test") as conn:
            closure_count = conn.execute(
                "SELECT count(*) FROM room_closures WHERE room_id = %s", (scenario["room_id"],),
            ).fetchone()[0]
        if identical:
            assert sorted(statuses) == [201, 409], [(r.status_code, r.text) for r in responses]
            loser = responses[0] if responses[0].status_code == 409 else responses[1]
            winner = responses[0] if responses[0].status_code == 201 else responses[1]
            assert loser.json()["code"] == "DUPLICATE_RESOURCE"
            assert loser.json()["existing_id"] == winner.json()["id"]
            assert closure_count == 1
            _log("closure", "two_admins_identical", statuses=statuses,
                 loser_code=loser.json()["code"], lock_order=order, closures=closure_count,
                 db_check="closure_row_count_and_existing_id", **lock_evidence)
        else:
            assert statuses == [201, 201], [(r.status_code, r.text) for r in responses]
            assert responses[0].json()["id"] != responses[1].json()["id"]
            assert closure_count == 2
            _log("closure", "two_admins_different_legal", statuses=statuses,
                 lock_order=order, closures=closure_count,
                 db_check="closure_row_count_and_distinct_ids", **lock_evidence)
    finally:
        await admin1.aclose()
        await admin2.aclose()


def test_two_admins_identical_closure_duplicate(scenario, monkeypatch):
    asyncio.run(_run_closure_concurrency(scenario, monkeypatch, identical=True))


def test_two_admins_different_legal_closures_both_succeed(scenario, monkeypatch):
    asyncio.run(_run_closure_concurrency(scenario, monkeypatch, identical=False))


async def _run_restriction_vs_create(scenario: dict, monkeypatch, *, admin_first: bool):
    app_instance = _make_app({"now": _at(DAY1, 9)})
    admin = _client(app_instance)
    student = _client(app_instance)
    try:
        await _login(admin, scenario["usernames"]["admin1"])
        await _login(student, scenario["usernames"]["actor"])
        actor_id = scenario["user_ids"]["actor"]
        with database.transaction("test") as conn:
            updated_at = conn.execute("SELECT updated_at FROM users WHERE id = %s", (actor_id,)).fetchone()[0]
        locked = threading.Event()
        release = threading.Event()
        other_attempting = threading.Event()
        pids = {}
        order = []
        orig_admin = admin_repository.lock_user_for_update
        orig_student = reservation_repository.lock_user
        if admin_first:
            def admin_hook(conn, user_id):
                row = orig_admin(conn, user_id)
                pids["admin"] = conn.info.backend_pid
                order.append("admin_user_lock")
                locked.set()
                assert release.wait(8)
                return row

            def student_hook(conn, user_id):
                pids["student"] = conn.info.backend_pid
                other_attempting.set()
                return orig_student(conn, user_id)

            monkeypatch.setattr(admin_repository, "lock_user_for_update", admin_hook)
            monkeypatch.setattr(reservation_repository, "lock_user", student_hook)
            admin_task = asyncio.create_task(admin.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": _at(DAY2, 10).isoformat(),
                "expected_updated_at": updated_at.isoformat(),
                "reason": "并发限制先提交",
            }))
            await _wait_event(locked)
            student_task = asyncio.create_task(student.post("/api/reservations", json=_student_payload(scenario)))
            await _wait_event(other_attempting)
            lock_evidence = await _wait_target_lock(pids["student"], pids["admin"], "users")
            order.append("student_user_wait_proven")
            release.set()
            admin_response = await asyncio.wait_for(admin_task, timeout=15)
            student_response = await asyncio.wait_for(student_task, timeout=15)
            assert admin_response.status_code == 200, admin_response.text
            assert student_response.status_code == 403, student_response.text
            assert student_response.json()["code"] == "ACCOUNT_RESTRICTED"
            reconcile = _reconcile(scenario, expected_active=0)
            with database.transaction("test") as conn:
                restricted_until = conn.execute(
                    "SELECT restricted_until FROM users WHERE id = %s", (actor_id,),
                ).fetchone()[0]
            assert restricted_until is not None
            _log("restriction", "admin_first", admin_status=200, student_status=403,
                 student_code="ACCOUNT_RESTRICTED", order=order, **lock_evidence, **reconcile)
        else:
            def student_hook(conn, user_id):
                row = orig_student(conn, user_id)
                pids["student"] = conn.info.backend_pid
                order.append("student_user_lock")
                locked.set()
                assert release.wait(8)
                return row

            def admin_hook(conn, user_id):
                pids["admin"] = conn.info.backend_pid
                other_attempting.set()
                return orig_admin(conn, user_id)

            monkeypatch.setattr(reservation_repository, "lock_user", student_hook)
            monkeypatch.setattr(admin_repository, "lock_user_for_update", admin_hook)
            student_task = asyncio.create_task(student.post("/api/reservations", json=_student_payload(scenario)))
            await _wait_event(locked)
            admin_task = asyncio.create_task(admin.patch(f"{USERS_PATH}/{actor_id}", json={
                "restricted_until": _at(DAY2, 10).isoformat(),
                "expected_updated_at": updated_at.isoformat(),
                "reason": "并发限制后提交",
            }))
            await _wait_event(other_attempting)
            lock_evidence = await _wait_target_lock(pids["admin"], pids["student"], "users")
            order.append("admin_user_wait_proven")
            release.set()
            student_response = await asyncio.wait_for(student_task, timeout=15)
            admin_response = await asyncio.wait_for(admin_task, timeout=15)
            assert student_response.status_code == 201, student_response.text
            assert admin_response.status_code == 200, admin_response.text
            with database.transaction("test") as conn:
                row = conn.execute(
                    "SELECT status, restricted_until FROM users WHERE id = %s", (actor_id,),
                ).fetchone()
                active_count = conn.execute(
                    "SELECT count(*) FROM reservations WHERE user_id = %s AND status = 'BOOKED'",
                    (actor_id,),
                ).fetchone()[0]
            assert row[0] == "ACTIVE" and row[1] is not None
            assert active_count == 1
            reconcile = _reconcile(scenario, expected_active=1)
            _log("restriction", "student_first", student_status=201, admin_status=200,
                 order=order, **lock_evidence, **reconcile)
    finally:
        await admin.aclose()
        await student.aclose()


def test_restriction_vs_create_admin_first(scenario, monkeypatch):
    asyncio.run(_run_restriction_vs_create(scenario, monkeypatch, admin_first=True))


def test_restriction_vs_create_student_first(scenario, monkeypatch):
    asyncio.run(_run_restriction_vs_create(scenario, monkeypatch, admin_first=False))


def test_same_student_two_admin_restrictions_expected_conflict(scenario, monkeypatch):
    async def run():
        app_instance = _make_app({"now": _at(DAY1, 9)})
        admin1 = _client(app_instance)
        admin2 = _client(app_instance)
        try:
            await _login(admin1, scenario["usernames"]["admin1"])
            await _login(admin2, scenario["usernames"]["admin2"])
            actor_id = scenario["user_ids"]["actor"]
            with database.transaction("test") as conn:
                updated_at = conn.execute("SELECT updated_at FROM users WHERE id = %s", (actor_id,)).fetchone()[0]
            sync = _barrier_lock_hook(monkeypatch, admin_repository, "lock_user_for_update")
            responses, lock_evidence, order = await _run_barrier_pair(
                sync, "users",
                lambda: asyncio.gather(
                    admin1.patch(f"{USERS_PATH}/{actor_id}", json={
                        "restricted_until": _at(DAY2, 10).isoformat(),
                        "expected_updated_at": updated_at.isoformat(), "reason": "甲限制",
                    }),
                    admin2.patch(f"{USERS_PATH}/{actor_id}", json={
                        "restricted_until": _at(DAY2, 12).isoformat(),
                        "expected_updated_at": updated_at.isoformat(), "reason": "乙限制",
                    }),
                ),
            )
            statuses = [r.status_code for r in responses]
            assert sorted(statuses) == [200, 409], [(r.status_code, r.text) for r in responses]
            loser = responses[0] if responses[0].status_code == 409 else responses[1]
            assert loser.json()["code"] == "STALE_WRITE"
            with database.transaction("test") as conn:
                final = conn.execute(
                    "SELECT restricted_until FROM users WHERE id = %s", (actor_id,),
                ).fetchone()[0]
            assert final is not None
            _log("restriction", "two_admins_expected", statuses=statuses,
                 loser_code=loser.json()["code"], lock_order=order,
                 final_restricted_until=final.isoformat(),
                 db_check="final_row_and_loser_current", **lock_evidence)
        finally:
            await admin1.aclose()
            await admin2.aclose()
    asyncio.run(run())


def test_admin_cancel_waits_cross_deadline_checkin_terminal(scenario, monkeypatch):
    async def run():
        clock = {"now": _at(DAY1, 13, 30)}
        app_instance = _make_app(clock)
        admin = _client(app_instance)
        url = database.resolve_database_url("test")
        capture = _capture_lock_attempt(
            monkeypatch, admin_repository, "lock_reservation_for_update",
        )
        try:
            await _login(admin, scenario["usernames"]["admin1"])

            # 1) 截止前发起，等待锁期间跨过签到截止。
            res_deadline = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 14), _at(DAY1, 15))
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM reservations WHERE id = %s FOR UPDATE", (res_deadline,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.post(
                    f"/api/admin/reservations/{res_deadline}/cancel",
                    json={"reason": "等待跨截止", "expected_status": "BOOKED"},
                ))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "reservations")
                clock["now"] = _at(DAY1, 14, 15)
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 409, response.text
                assert response.json()["code"] == "RESERVATION_STATE_CONFLICT"
                assert "待结算" in response.json()["message"]
                with database.transaction("test") as conn:
                    assert conn.execute(
                        "SELECT status FROM reservations WHERE id = %s", (res_deadline,),
                    ).fetchone()[0] == "BOOKED"
                _log("cancel_time", "deadline_crossed_during_wait", status=409,
                     final_status="BOOKED", db_check="reservation_status",
                     **lock_evidence)
            finally:
                holder.close()

            # 2) 等待期间学生完成签到。
            clock["now"] = _at(DAY1, 13, 30)
            res_checkin = _insert_reservation(scenario, "other", "A02", _at(DAY1, 14), _at(DAY1, 15))
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM reservations WHERE id = %s FOR UPDATE", (res_checkin,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.post(
                    f"/api/admin/reservations/{res_checkin}/cancel",
                    json={"reason": "等待签到", "expected_status": "BOOKED"},
                ))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "reservations")
                bind_student(holder, scenario["user_ids"]["other"], "并发测试用户签到")
                holder.execute(
                    "UPDATE reservations SET status = 'CHECKED_IN', check_in_time = %s WHERE id = %s",
                    (_at(DAY1, 13, 55), res_checkin),
                )
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 409, response.text
                assert response.json()["code"] == "RESERVATION_STATE_CONFLICT"
                with database.transaction("test") as conn:
                    assert conn.execute(
                        "SELECT status FROM reservations WHERE id = %s", (res_checkin,),
                    ).fetchone()[0] == "CHECKED_IN"
                _log("cancel_time", "checked_in_during_wait", status=409,
                     final_status="CHECKED_IN", db_check="reservation_status",
                     **lock_evidence)
            finally:
                holder.close()

            # 3) 等待期间预约进入终态（NO_SHOW）。
            res_terminal = _insert_reservation(scenario, "actor", "A03", _at(DAY2, 14), _at(DAY2, 15))
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM reservations WHERE id = %s FOR UPDATE", (res_terminal,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.post(
                    f"/api/admin/reservations/{res_terminal}/cancel",
                    json={"reason": "等待终态", "expected_status": "BOOKED"},
                ))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "reservations")
                bind_student(holder, scenario["user_ids"]["actor"], "并发测试终态更新")
                holder.execute("UPDATE reservations SET status = 'NO_SHOW' WHERE id = %s", (res_terminal,))
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 409, response.text
                assert response.json()["code"] == "RESERVATION_STATE_CONFLICT"
                with database.transaction("test") as conn:
                    assert conn.execute(
                        "SELECT status FROM reservations WHERE id = %s", (res_terminal,),
                    ).fetchone()[0] == "NO_SHOW"
                _log("cancel_time", "terminal_during_wait", status=409,
                     final_status="NO_SHOW", db_check="reservation_status",
                     **lock_evidence)
            finally:
                holder.close()
        finally:
            await admin.aclose()
    asyncio.run(run())


def test_admin_cancel_waiting_cancelled_is_idempotent_without_rewriting(scenario, monkeypatch):
    async def run():
        clock = {"now": _at(DAY1, 13, 30)}
        app_instance = _make_app(clock)
        admin = _client(app_instance)
        url = database.resolve_database_url("test")
        capture = _capture_lock_attempt(
            monkeypatch, admin_repository, "lock_reservation_for_update",
        )
        try:
            await _login(admin, scenario["usernames"]["admin1"])
            res_id = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 14), _at(DAY1, 15))
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM reservations WHERE id = %s FOR UPDATE", (res_id,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.post(
                    f"/api/admin/reservations/{res_id}/cancel",
                    json={"reason": "等待已取消", "expected_status": "BOOKED"},
                ))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "reservations")
                bind_student(holder, scenario["user_ids"]["actor"], "并发测试先行取消")
                holder.execute(
                    "UPDATE reservations SET status = 'CANCELLED', cancelled_at = %s, cancel_reason = %s WHERE id = %s",
                    (_at(DAY1, 13, 20), "先行取消", res_id),
                )
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 200, response.text
                assert response.json()["status"] == "CANCELLED"
                assert response.json()["cancel_reason"] == "先行取消"
                assert datetime.fromisoformat(response.json()["cancelled_at"]) == _at(DAY1, 13, 20)
                with database.transaction("test") as conn:
                    row = conn.execute(
                        "SELECT status, cancelled_at, cancel_reason FROM reservations WHERE id = %s",
                        (res_id,),
                    ).fetchone()
                assert row == ("CANCELLED", _at(DAY1, 13, 20), "先行取消")
                _log("cancel_time", "already_cancelled_during_wait", status=200,
                     final_reason=row[2], db_check="cancelled_fields_preserved",
                     **lock_evidence)
            finally:
                holder.close()
        finally:
            await admin.aclose()
    asyncio.run(run())


def test_admin_restriction_wait_clock_cross_and_stale_updated(scenario, monkeypatch):
    async def run():
        clock = {"now": _at(DAY1, 13, 30)}
        app_instance = _make_app(clock)
        admin = _client(app_instance)
        url = database.resolve_database_url("test")
        capture = _capture_lock_attempt(
            monkeypatch, admin_repository, "lock_user_for_update",
        )
        try:
            await _login(admin, scenario["usernames"]["admin1"])
            actor_id = scenario["user_ids"]["actor"]
            with database.transaction("test") as conn:
                updated_at = conn.execute("SELECT updated_at FROM users WHERE id = %s", (actor_id,)).fetchone()[0]

            # 等待锁期间提交的限制截止时间失效，锁后必须重新验证未来时间。
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (actor_id,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.patch(f"{USERS_PATH}/{actor_id}", json={
                    "restricted_until": _at(DAY1, 14).isoformat(),
                    "expected_updated_at": updated_at.isoformat(),
                    "reason": "等待期间限制到期",
                }))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "users")
                clock["now"] = _at(DAY1, 14)
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 422, response.text
                assert response.json()["code"] == "VALIDATION_ERROR"
                with database.transaction("test") as conn:
                    assert conn.execute(
                        "SELECT restricted_until FROM users WHERE id = %s", (actor_id,),
                    ).fetchone()[0] is None
                _log("restriction_time", "deadline_expired_during_wait", status=422,
                     final="unchanged", db_check="user_row_unchanged", **lock_evidence)
            finally:
                holder.close()

            # 等待锁期间用户行被更新，expected_updated_at 旧值返回 STALE_WRITE。
            clock["now"] = _at(DAY1, 13, 30)
            holder = psycopg.connect(url)
            try:
                holder.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (actor_id,))
                holder_pid = holder.info.backend_pid
                _reset_capture(capture)
                task = asyncio.create_task(admin.patch(f"{USERS_PATH}/{actor_id}", json={
                    "restricted_until": _at(DAY2, 10).isoformat(),
                    "expected_updated_at": updated_at.isoformat(),
                    "reason": "等待期间行更新",
                }))
                await _wait_event(capture["event"])
                lock_evidence = await _wait_target_lock(capture["pid"], holder_pid, "users")
                bind_admin(holder, scenario["user_ids"]["admin1"], "并发测试用户更新")
                holder.execute(
                    "UPDATE users SET restricted_until = %s, updated_at = %s WHERE id = %s",
                    (_at(DAY1, 15), _at(DAY1, 13, 40), actor_id),
                )
                holder.commit()
                response = await asyncio.wait_for(task, timeout=15)
                assert response.status_code == 409, response.text
                assert response.json()["code"] == "STALE_WRITE"
                assert "restricted_until" in response.json()["current"]
                _log("restriction_time", "row_updated_during_wait", status=409,
                     code=response.json()["code"], db_check="stale_current_fields",
                     **lock_evidence)
            finally:
                holder.close()
        finally:
            await admin.aclose()
    asyncio.run(run())


def test_check_in_vs_admin_cancel_concurrent_barrier(scenario, monkeypatch):
    async def run():
        clock = {"now": _at(DAY1, 13, 55)}
        app_instance = _make_app(clock)
        admin = _client(app_instance)
        student = _client(app_instance)
        try:
            await _login(admin, scenario["usernames"]["admin1"])
            await _login(student, scenario["usernames"]["actor"])
            res_id = _insert_reservation(scenario, "actor", "A01", _at(DAY1, 14), _at(DAY1, 15))
            sync = _make_sync()
            orig_admin = admin_repository.lock_reservation_for_update
            orig_student = reservation_repository.find_own_reservation
            admin_hook = _barrier_hook(sync, orig_admin)

            def student_orig(conn, user_id, reservation_id, *, for_update=False):
                return orig_student(conn, user_id, reservation_id, for_update=for_update)

            student_guarded = _barrier_hook(sync, student_orig)

            def student_hook(conn, user_id, reservation_id, *, for_update=False):
                if not for_update:
                    return orig_student(conn, user_id, reservation_id, for_update=for_update)
                return student_guarded(conn, user_id, reservation_id, for_update=for_update)

            monkeypatch.setattr(admin_repository, "lock_reservation_for_update", admin_hook)
            monkeypatch.setattr(reservation_repository, "find_own_reservation", student_hook)
            responses, lock_evidence, order = await _run_barrier_pair(
                sync, "reservations",
                lambda: asyncio.gather(
                    admin.post(
                        f"/api/admin/reservations/{res_id}/cancel",
                        json={"reason": "签到竞态取消", "expected_status": "BOOKED"},
                    ),
                    student.post(f"/api/reservations/{res_id}/check-in"),
                ),
            )
            statuses = [r.status_code for r in responses]
            assert sorted(statuses) == [200, 409], [(r.status_code, r.text) for r in responses]
            winner = "cancel" if responses[0].status_code == 200 else "checkin"
            loser = responses[1] if winner == "cancel" else responses[0]
            assert loser.json()["code"] == "RESERVATION_STATE_CONFLICT"
            with database.transaction("test") as conn:
                row = conn.execute(
                    "SELECT status, check_in_time, cancelled_at, cancel_reason"
                    " FROM reservations WHERE id = %s", (res_id,),
                ).fetchone()
            if winner == "cancel":
                assert row[0] == "CANCELLED" and row[1] is None and row[2] is not None
                assert row[3] == "签到竞态取消"
            else:
                assert row[0] == "CHECKED_IN" and row[1] is not None and row[2] is None
                assert row[3] is None
            _log("checkin_race", "admin_cancel_vs_student_checkin", statuses=statuses,
                 winner=winner, winner_status=row[0], loser_code=loser.json()["code"],
                 lock_order=order, db_check="single_transition_and_timestamps",
                 **lock_evidence)
        finally:
            await admin.aclose()
            await student.aclose()
    asyncio.run(run())


def test_lock_wait_target_relation_rejects_unrelated_wait(scenario):
    async def run():
        url = database.resolve_database_url("test")
        holder = psycopg.connect(url)
        waiter = psycopg.connect(url)
        thread = None
        try:
            holder_pid = holder.info.backend_pid
            waiter_pid = waiter.info.backend_pid
            holder.execute(
                "SELECT id FROM study_rooms WHERE id = %s FOR UPDATE",
                (scenario["room_id"],),
            )

            def waiter_exec():
                try:
                    waiter.execute(
                        "SELECT id FROM study_rooms WHERE id = %s FOR UPDATE",
                        (scenario["room_id"],),
                    )
                    waiter.commit()
                except Exception:
                    waiter.rollback()

            thread = threading.Thread(target=waiter_exec, daemon=True)
            thread.start()
            evidence = await _wait_target_lock(waiter_pid, holder_pid, "study_rooms", timeout=5)
            assert holder_pid in evidence["blocking_pids"]
            assert evidence["lock_wait"] == 1
            with database.transaction("test") as conn:
                other_pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
                global_lock_wait = conn.execute(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE datname = current_database() AND wait_event_type = 'Lock'"
                ).fetchone()[0]
            assert other_pid != holder_pid and other_pid != waiter_pid
            assert global_lock_wait >= 1
            wrong = _target_lock_snapshot(waiter_pid, other_pid, "study_rooms")
            assert wrong is None or wrong["lock_wait"] == 0
            with pytest.raises(AssertionError):
                await _wait_target_lock(waiter_pid, other_pid, "study_rooms", timeout=0.3)
            holder.commit()
            await asyncio.to_thread(thread.join, 5)
            assert not thread.is_alive()
            print("LOCK_HELPER " + json.dumps(
                {
                    "global_lock_wait": global_lock_wait,
                    "wrong_blocker_pid": other_pid,
                    "target_relation_proven": True,
                    "evidence": evidence,
                },
                ensure_ascii=False, sort_keys=True,
            ))
        finally:
            try:
                holder.rollback()
            except Exception:
                pass
            try:
                waiter.rollback()
            except Exception:
                pass
            if thread is not None:
                thread.join(timeout=2)
            holder.close()
            waiter.close()
    asyncio.run(run())
