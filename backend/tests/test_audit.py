from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import psycopg
import pytest

from app import database
from app.api import admin as admin_api
from app.api import reservations as reservation_api
from app.main import create_app
from app.repositories import audit as audit_repository
from app.services import admin as admin_service
from app.services import audit as audit_service
from app.services import auth as auth_service
from app.services import expiry as expiry_service
from app.services import reservations as reservation_service
from audit_helpers import (
    CLEANUP_REASON,
    bind_admin,
    bind_student,
    bind_system,
    fixture_record_ids,
    purge_audit_logs,
)

TEST_PASSWORD = "M62-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2027, 1, 5)
NEXT_DAY = date(2027, 1, 6)
LATER_DAY = date(2027, 1, 7)
ROOT = Path(__file__).resolve().parents[2]

TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
SEQUENCES = (
    "users_id_seq", "study_rooms_id_seq", "seats_id_seq", "room_closures_id_seq",
    "reservations_id_seq", "violations_id_seq", "sessions_id_seq", "audit_logs_id_seq",
)
EXPECTED_TRIGGERS = {
    "reservations_state_guard", "reservations_updated_at", "users_updated_at",
    "audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
    "audit_room_closures", "audit_reservations", "audit_violations",
}
WHITELIST_KEYS = {
    "users": {"restricted_until"},
    "study_rooms": {"name", "building", "floor", "description", "status"},
    "seats": {
        "room_id", "seat_number", "position_x", "position_y", "rotation",
        "has_power", "is_window", "is_quiet", "status",
    },
    "room_schedules": {"room_id", "weekday", "open_time", "close_time"},
    "room_closures": {"room_id", "start_time", "end_time"},
    "reservations": {
        "user_id", "seat_id", "start_time", "end_time", "status",
        "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    },
    "violations": {"reservation_id", "type", "created_at"},
}
FORBIDDEN_KEYS = {
    "password_hash", "username", "real_name", "role", "layout_config", "image_url",
    "token_hash", "expires_at",
}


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
            " (SELECT count(*) FROM violations),"
            " (SELECT count(*) FROM room_closures)"
        ).fetchone()
        triggers = {row[0] for row in conn.execute(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
        ).fetchall()}
        functions = {row[0] for row in conn.execute(
            "SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace"
            " AND proname IN ('guard_reservation_transition', 'set_updated_at', 'write_audit_log')"
        ).fetchall()}
    return counts, roles, sequences, demo, triggers, functions


def _create_scenario():
    suffix = uuid.uuid4().hex[:8]
    usernames = {
        "admin1": f"m62a{suffix}",
        "admin2": f"m62b{suffix}",
        "actor": f"m62s{suffix}",
        "other": f"m62t{suffix}",
        "restricted": f"m62r{suffix}",
        "disabled": f"m62d{suffix}",
    }
    building = f"M62楼-{suffix}"
    with database.transaction("test") as conn:
        bind_system(conn)
        user_ids = {}
        for key, username in usernames.items():
            if key.startswith("admin"):
                role = "ADMIN"
            else:
                role = "STUDENT"
            status = "DISABLED" if key == "disabled" else "ACTIVE"
            restricted_until = _at(NEXT_DAY, 10) if key == "restricted" else None
            stored = _hash_password(TEST_PASSWORD, secrets.token_bytes(16))
            user_ids[key] = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status, restricted_until)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (username, stored, f"M62临时-{key}-{suffix}", role, status, restricted_until),
            ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, %s, 3, %s) RETURNING id",
            (f"M62审计室-{suffix}", building, "M62审计临时房间"),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
        seat_ids = {}
        for index in range(1, 6):
            number = f"A{index:02d}"
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, %s, %s, 0) RETURNING id",
                (room_id, number, index - 1),
            ).fetchone()[0]
        purge_audit_logs(conn, **fixture_record_ids(
            conn, user_ids=list(user_ids.values()), room_ids=[room_id],
        ))
    return {
        "suffix": suffix,
        "building": building,
        "room_id": room_id,
        "room_ids": [room_id],
        "seat_ids": seat_ids,
        "user_ids": user_ids,
        "usernames": usernames,
        "all_user_ids": list(user_ids.values()),
        "password": TEST_PASSWORD,
        "extra_record_keys": [],
    }


def _cleanup(data: dict) -> None:
    users = data["all_user_ids"]
    with database.transaction("test") as conn:
        bind_system(conn, CLEANUP_REASON)
        room_ids = [row[0] for row in conn.execute(
            "SELECT id FROM study_rooms WHERE id = ANY(%s) OR building = %s",
            (data["room_ids"], data["building"]),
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
        purge_audit_logs(conn, **ids, record_keys=data.get("extra_record_keys", ()))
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
        assert after[4] == before[4]
        assert after[5] == before[5]
        assert all(after[2][name] >= before[2][name] for name in SEQUENCES)


def _max_audit_id() -> int:
    with database.transaction("test") as conn:
        return conn.execute("SELECT coalesce(max(id), 0) FROM audit_logs").fetchone()[0]


def _audits_after(baseline: int):
    with database.transaction("test") as conn:
        return conn.execute(
            "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
            " FROM audit_logs WHERE id > %s ORDER BY id",
            (baseline,),
        ).fetchall()


def _set_context(conn, *, role=None, operator=None, reason=None) -> None:
    if role is not None:
        conn.execute("SELECT set_config('quietseat.actor_role', %s, true)", (role,))
    if operator is not None:
        conn.execute("SELECT set_config('quietseat.operator_id', %s, true)", (operator,))
    if reason is not None:
        conn.execute("SELECT set_config('quietseat.audit_reason', %s, true)", (reason,))


def _expect_rejected(sql: str, params: tuple, setup=None):
    before = _max_audit_id()
    with pytest.raises(psycopg.errors.CheckViolation) as info:
        with database.transaction("test") as conn:
            if setup is not None:
                setup(conn)
            conn.execute(sql, params)
    assert _audits_after(before) == []
    return info.value


def _seat_status(seat_id: int) -> str:
    with database.transaction("test") as conn:
        return conn.execute("SELECT status FROM seats WHERE id = %s", (seat_id,)).fetchone()[0]


def test_audit_ddl_contract_inventory_and_docs(scenario):
    triggers = (ROOT / "database/06_triggers.sql").read_text(encoding="utf-8")
    init = (ROOT / "database/init.sql").read_text(encoding="utf-8")
    assert "write_audit_log" in triggers
    assert "set_config" in triggers or "current_setting" in triggers
    for name in (
        "audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
        "audit_room_closures", "audit_reservations", "audit_violations",
        "DROP TRIGGER IF EXISTS", "CREATE OR REPLACE FUNCTION",
    ):
        assert name in triggers
    order = [
        init.index("\\ir 01_schema.sql"), init.index("\\ir 02_constraints.sql"),
        init.index("\\ir 05_functions.sql"), init.index("\\ir 06_triggers.sql"),
    ]
    assert order == sorted(order)
    with database.transaction("test") as conn:
        names = {row[0] for row in conn.execute(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
        ).fetchall()}
        unaudited = conn.execute(
            "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
            " WHERE NOT t.tgisinternal AND c.relname IN ('sessions', 'audit_logs')"
        ).fetchall()
        columns = [row[0] for row in conn.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = 'audit_logs'"
            " ORDER BY ordinal_position"
        ).fetchall()]
        table_count = conn.execute(
            "SELECT count(*) FROM information_schema.tables"
            " WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        ).fetchone()[0]
        functions = {row[0] for row in conn.execute(
            "SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace"
            " AND proname IN ('guard_reservation_transition', 'set_updated_at', 'write_audit_log')"
        ).fetchall()}
    assert names == EXPECTED_TRIGGERS
    assert unaudited == []
    assert columns == [
        "id", "operator_id", "operation", "table_name", "record_id",
        "old_data", "new_data", "reason", "created_at",
    ]
    assert table_count == 9
    assert functions == {"guard_reservation_transition", "set_updated_at", "write_audit_log"}
    design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
    readme = (ROOT / "database/README.md").read_text(encoding="utf-8")
    dictionary = (ROOT / "docs/data-dictionary.md").read_text(encoding="utf-8")
    assert "operator_role" in design and "任意数据库权限" in design
    assert "自由文本" in design and "可信边界" in design
    assert "演示数据初始化" in readme and "audit_logs=0" in readme
    assert "write_audit_log" in dictionary and "operator_role" in dictionary


def test_audit_whitelist_changed_fields_and_sensitive_exclusion(scenario):
    admin_id = scenario["user_ids"]["admin1"]
    actor_id = scenario["user_ids"]["actor"]
    other_id = scenario["user_ids"]["other"]
    seat_ids = scenario["seat_ids"]
    start = _max_audit_id()

    created = admin_service.create_room({
        "name": f"M62嵌套室-{scenario['suffix']}",
        "building": scenario["building"],
        "floor": 9,
        "description": "嵌套创建测试",
        "reason": "嵌套创建测试",
        "seats": [
            {"seat_number": "N01", "position_x": 0, "position_y": 0, "has_power": True},
            {"seat_number": "N02", "position_x": 1, "position_y": 0, "is_window": True},
        ],
        "schedules": [
            {"weekday": 1, "open_time": "08:00", "close_time": "21:00"},
            {"weekday": 2, "open_time": "09:00", "close_time": "20:00"},
        ],
    }, operator_id=admin_id, profile="test")
    nested_room_id = created["id"]

    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "白名单写入")
        extra_room = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description, status, image_url, layout_config)"
            " VALUES (%s, %s, 10, %s, 'ACTIVE', %s, %s::jsonb) RETURNING id",
            (
                f"M62哨兵室-{scenario['suffix']}", scenario["building"], "白名单写入",
                "SENTINEL_IMAGE_URL", '{"secret": "SENTINEL_LAYOUT"}',
            ),
        ).fetchone()[0]
        extra_seat = conn.execute(
            "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
            " VALUES (%s, 'S01', 0, 0) RETURNING id",
            (extra_room,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
            " VALUES (%s, 3, '08:00', '22:00')",
            (extra_room,),
        )
        closure_id = conn.execute(
            "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (extra_room, _at(DAY, 18), _at(DAY, 19), "闭馆自由文本"),
        ).fetchone()[0]

    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "局部更新")
        conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat_ids["A01"],))
    no_change_start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "无变化更新")
        conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat_ids["A01"],))
    assert _audits_after(no_change_start) == []

    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "计划局部更新")
        conn.execute(
            "UPDATE room_schedules SET close_time = '20:00' WHERE room_id = %s AND weekday = 3",
            (extra_room,),
        )
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "删除计划")
        conn.execute("DELETE FROM room_schedules WHERE room_id = %s AND weekday = 3", (extra_room,))
    scenario["extra_record_keys"].append(("room_schedules", f"{extra_room}:3"))
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "闭馆更新")
        conn.execute("UPDATE room_closures SET end_time = %s WHERE id = %s", (_at(DAY, 20), closure_id))
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "闭馆删除")
        conn.execute("DELETE FROM room_closures WHERE id = %s", (closure_id,))
    scenario["extra_record_keys"].append(("room_closures", str(closure_id)))

    res_start = _at(LATER_DAY, 10)
    res_end = _at(LATER_DAY, 11)
    with database.transaction("test") as conn:
        bind_student(conn, actor_id, "学生创建预约")
        res_id = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (actor_id, seat_ids["A02"], res_start, res_end),
        ).fetchone()[0]
    with database.transaction("test") as conn:
        bind_student(conn, actor_id, "学生取消预约")
        conn.execute(
            "UPDATE reservations SET status = 'CANCELLED', cancelled_at = %s, cancel_reason = %s"
            " WHERE id = %s",
            (_at(LATER_DAY, 9), "取消原因自由文本", res_id),
        )
    with database.transaction("test") as conn:
        bind_student(conn, actor_id, "学生删除归档")
        conn.execute("DELETE FROM reservations WHERE id = %s", (res_id,))
    scenario["extra_record_keys"].append(("reservations", str(res_id)))

    with database.transaction("test") as conn:
        bind_system(conn, "系统结算测试")
        ns_id = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
            " VALUES (%s, %s, %s, %s, 'NO_SHOW') RETURNING id",
            (other_id, seat_ids["A03"], _at(LATER_DAY, 12), _at(LATER_DAY, 13)),
        ).fetchone()[0]
        viol_id = conn.execute(
            "INSERT INTO violations (reservation_id, type, created_at)"
            " VALUES (%s, 'NO_SHOW', %s) RETURNING id",
            (ns_id, _at(LATER_DAY, 12, 15)),
        ).fetchone()[0]
        conn.execute(
            "UPDATE violations SET created_at = %s WHERE id = %s",
            (_at(LATER_DAY, 12, 16), viol_id),
        )
        conn.execute("DELETE FROM violations WHERE id = %s", (viol_id,))
    scenario["extra_record_keys"].append(("violations", str(viol_id)))

    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "限制更新")
        conn.execute(
            "UPDATE users SET restricted_until = %s, real_name = %s, password_hash = %s WHERE id = %s",
            (_at(LATER_DAY, 10), "SENTINEL_REAL_NAME", "SENTINEL_HASH_VALUE", other_id),
        )
    user_noop_start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "非白名单用户更新")
        conn.execute(
            "UPDATE users SET real_name = %s WHERE id = %s", ("SENTINEL_REAL_NAME_2", other_id),
        )
    assert _audits_after(user_noop_start) == []

    rows = _audits_after(start)

    def matching(reason, table_name=None, operation=None, record_id=None):
        return [
            row for row in rows
            if row[7] == reason
            and (table_name is None or row[3] == table_name)
            and (operation is None or row[2] == operation)
            and (record_id is None or row[4] == record_id)
        ]

    nested = matching("嵌套创建测试")
    counts = {}
    for row in nested:
        counts[(row[3], row[2])] = counts.get((row[3], row[2]), 0) + 1
        assert row[1] == admin_id
        assert row[5] is None
        assert set(row[6]) == WHITELIST_KEYS[row[3]]
    assert counts == {
        ("study_rooms", "INSERT"): 1,
        ("seats", "INSERT"): 2,
        ("room_schedules", "INSERT"): 2,
    }
    schedule_ids = {row[4] for row in nested if row[3] == "room_schedules"}
    assert schedule_ids == {f"{nested_room_id}:1", f"{nested_room_id}:2"}

    room_insert = matching("白名单写入", "study_rooms", "INSERT", str(extra_room))
    assert len(room_insert) == 1
    assert room_insert[0][5] is None
    assert set(room_insert[0][6]) == WHITELIST_KEYS["study_rooms"]
    assert matching("白名单写入", "seats", "INSERT", str(extra_seat))
    assert matching("白名单写入", "room_schedules", "INSERT", f"{extra_room}:3")
    closure_insert = matching("白名单写入", "room_closures", "INSERT", str(closure_id))
    assert len(closure_insert) == 1
    assert set(closure_insert[0][6]) == WHITELIST_KEYS["room_closures"]

    seat_update = matching("局部更新", "seats", "UPDATE", str(seat_ids["A01"]))
    assert len(seat_update) == 1
    assert seat_update[0][5] == {"status": "ACTIVE"}
    assert seat_update[0][6] == {"status": "MAINTENANCE"}

    schedule_update = matching("计划局部更新", "room_schedules", "UPDATE", f"{extra_room}:3")
    assert len(schedule_update) == 1
    assert set(schedule_update[0][5]) == {"close_time"}
    assert set(schedule_update[0][6]) == {"close_time"}
    assert schedule_update[0][6]["close_time"].startswith("20:00")

    schedule_delete = matching("删除计划", "room_schedules", "DELETE", f"{extra_room}:3")
    assert len(schedule_delete) == 1
    assert set(schedule_delete[0][5]) == WHITELIST_KEYS["room_schedules"]
    assert schedule_delete[0][6] is None

    closure_update = matching("闭馆更新", "room_closures", "UPDATE", str(closure_id))
    assert len(closure_update) == 1
    assert set(closure_update[0][5]) == {"end_time"} and set(closure_update[0][6]) == {"end_time"}
    closure_delete = matching("闭馆删除", "room_closures", "DELETE", str(closure_id))
    assert len(closure_delete) == 1
    assert set(closure_delete[0][5]) == WHITELIST_KEYS["room_closures"]
    assert closure_delete[0][6] is None

    res_insert = matching("学生创建预约", "reservations", "INSERT", str(res_id))
    assert len(res_insert) == 1
    assert res_insert[0][1] == actor_id
    assert set(res_insert[0][6]) == WHITELIST_KEYS["reservations"]
    assert res_insert[0][6]["status"] == "BOOKED"
    assert res_insert[0][5] is None
    res_update = matching("学生取消预约", "reservations", "UPDATE", str(res_id))
    assert len(res_update) == 1
    assert set(res_update[0][5]) == {"status", "cancelled_at", "cancel_reason"}
    assert set(res_update[0][6]) == {"status", "cancelled_at", "cancel_reason"}
    assert res_update[0][5]["status"] == "BOOKED" and res_update[0][6]["status"] == "CANCELLED"
    assert res_update[0][6]["cancel_reason"] == "取消原因自由文本"
    res_delete = matching("学生删除归档", "reservations", "DELETE", str(res_id))
    assert len(res_delete) == 1
    assert set(res_delete[0][5]) == WHITELIST_KEYS["reservations"]
    assert res_delete[0][6] is None

    viol_insert = matching("系统结算测试", "violations", "INSERT")
    assert len(viol_insert) == 1
    assert viol_insert[0][1] is None
    assert set(viol_insert[0][6]) == WHITELIST_KEYS["violations"]
    assert viol_insert[0][5] is None
    viol_update = matching("系统结算测试", "violations", "UPDATE", viol_insert[0][4])
    assert len(viol_update) == 1
    assert set(viol_update[0][5]) == {"created_at"} and set(viol_update[0][6]) == {"created_at"}
    viol_delete = matching("系统结算测试", "violations", "DELETE", viol_insert[0][4])
    assert len(viol_delete) == 1
    assert set(viol_delete[0][5]) == WHITELIST_KEYS["violations"]
    assert viol_delete[0][6] is None

    user_update = matching("限制更新", "users", "UPDATE", str(other_id))
    assert len(user_update) == 1
    assert user_update[0][1] == admin_id
    assert user_update[0][5] == {"restricted_until": None}
    assert set(user_update[0][6]) == {"restricted_until"}
    assert matching("非白名单用户更新") == []

    for row in rows:
        table_name = row[3]
        assert table_name in WHITELIST_KEYS
        for data in (row[5], row[6]):
            if data is None:
                continue
            assert set(data) <= WHITELIST_KEYS[table_name], (table_name, data)
            assert set(data).isdisjoint(FORBIDDEN_KEYS), (table_name, data)
            dumped = json.dumps(data, ensure_ascii=False)
            for sentinel in (
                "SENTINEL", "scrypt$", "password_hash", "token_hash",
                "layout_config", "image_url",
            ):
                assert sentinel not in dumped, (sentinel, table_name, dumped)


def test_audit_context_rejections_and_business_attribution(scenario):
    admin_id = scenario["user_ids"]["admin1"]
    actor_id = scenario["user_ids"]["actor"]
    other_id = scenario["user_ids"]["other"]
    room_id = scenario["room_id"]
    seat = scenario["seat_ids"]["A01"]
    seat_update = "UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s"
    res_insert = (
        "INSERT INTO reservations (user_id, seat_id, start_time, end_time)"
        " VALUES (%s, %s, %s, %s)"
    )

    _expect_rejected(seat_update, (seat,))
    assert _seat_status(seat) == "ACTIVE"
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="", operator=str(admin_id), reason="空白角色"))
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="ROOT", operator=str(admin_id), reason="未知角色"))
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="ADMIN", operator=str(admin_id), reason="   "))
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="ADMIN", operator="abc", reason="非数字操作者"))
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="ADMIN", operator=str(actor_id), reason="角色不匹配"))
    _expect_rejected(res_insert, (actor_id, scenario["seat_ids"]["A02"], _at(LATER_DAY, 10), _at(LATER_DAY, 11)),
                     lambda c: _set_context(c, role="STUDENT", operator=str(admin_id), reason="角色不匹配"))
    _expect_rejected(seat_update, (seat,), lambda c: _set_context(
        c, role="ADMIN", operator="999999999", reason="不存在的用户"))
    assert _seat_status(seat) == "ACTIVE"

    with database.transaction("test") as conn:
        bind_system(conn, "夹具建预约")
        stale_res = conn.execute(
            res_insert + " RETURNING id",
            (actor_id, scenario["seat_ids"]["A02"], _at(LATER_DAY, 10), _at(LATER_DAY, 11)),
        ).fetchone()[0]
    _expect_rejected(
        "UPDATE reservations SET status = 'NO_SHOW' WHERE id = %s",
        (stale_res,),
        lambda c: _set_context(c, role="SYSTEM", operator=str(admin_id), reason="系统过期结算"),
    )
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT status FROM reservations WHERE id = %s", (stale_res,)
        ).fetchone()[0] == "BOOKED"
        assert conn.execute(
            "SELECT count(*) FROM violations WHERE reservation_id = %s", (stale_res,)
        ).fetchone()[0] == 0

    def student_ctx(c):
        _set_context(c, role="STUDENT", operator=str(actor_id), reason="学生越权")

    _expect_rejected(seat_update, (seat,), student_ctx)
    _expect_rejected("UPDATE study_rooms SET description = '越权' WHERE id = %s", (room_id,), student_ctx)
    _expect_rejected(
        "UPDATE room_schedules SET close_time = '21:00' WHERE room_id = %s AND weekday = 7",
        (room_id,), student_ctx,
    )
    _expect_rejected(
        "UPDATE users SET restricted_until = %s WHERE id = %s",
        (_at(LATER_DAY, 10), actor_id), student_ctx,
    )
    _expect_rejected(
        "INSERT INTO violations (reservation_id, type, created_at) VALUES (%s, 'NO_SHOW', %s)",
        (stale_res, _at(LATER_DAY, 10, 15)), student_ctx,
    )
    assert _seat_status(seat) == "ACTIVE"

    def other_ctx(c):
        _set_context(c, role="STUDENT", operator=str(other_id), reason="错误归属")

    _expect_rejected(
        res_insert, (actor_id, scenario["seat_ids"]["A03"], _at(LATER_DAY, 12), _at(LATER_DAY, 13)), other_ctx,
    )
    own_start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_student(conn, actor_id, "学生本人创建")
        own_res = conn.execute(
            res_insert + " RETURNING id",
            (actor_id, scenario["seat_ids"]["A03"], _at(LATER_DAY, 14), _at(LATER_DAY, 15)),
        ).fetchone()[0]
    own_rows = _audits_after(own_start)
    assert len(own_rows) == 1
    assert own_rows[0][1] == actor_id and own_rows[0][2] == "INSERT"
    assert own_rows[0][3] == "reservations" and own_rows[0][4] == str(own_res)
    assert own_rows[0][7] == "学生本人创建"
    _expect_rejected(
        "UPDATE reservations SET status = 'CANCELLED', cancelled_at = %s WHERE id = %s",
        (_at(LATER_DAY, 9), own_res), other_ctx,
    )
    _expect_rejected("DELETE FROM reservations WHERE id = %s", (own_res,), other_ctx)
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT status FROM reservations WHERE id = %s", (own_res,)
        ).fetchone()[0] == "BOOKED"

    control_start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_admin(conn, admin_id, "管理员维护允许")
        conn.execute(seat_update, (seat,))
    control_rows = _audits_after(control_start)
    assert len(control_rows) == 1
    assert control_rows[0][1] == admin_id and control_rows[0][2] == "UPDATE"
    assert control_rows[0][3] == "seats" and control_rows[0][4] == str(seat)
    assert control_rows[0][7] == "管理员维护允许"

    system_start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_system(conn, "系统过期结算")
        conn.execute("UPDATE reservations SET status = 'NO_SHOW' WHERE id = %s", (stale_res,))
    system_rows = _audits_after(system_start)
    assert len(system_rows) == 1
    assert system_rows[0][1] is None and system_rows[0][2] == "UPDATE"
    assert system_rows[0][3] == "reservations" and system_rows[0][4] == str(stale_res)
    assert system_rows[0][7] == "系统过期结算"
    assert system_rows[0][6] == {"status": "NO_SHOW"}


def test_connection_reuse_rollback_and_context_isolation(scenario):
    admin1 = scenario["user_ids"]["admin1"]
    admin2 = scenario["user_ids"]["admin2"]
    actor = scenario["user_ids"]["actor"]
    other = scenario["user_ids"]["other"]
    seat1 = scenario["seat_ids"]["A01"]
    url = database.resolve_database_url("test")
    start = _max_audit_id()
    conn = psycopg.connect(url, autocommit=True)

    def settings():
        return conn.execute(
            "SELECT current_setting('quietseat.actor_role', true),"
            " current_setting('quietseat.operator_id', true),"
            " current_setting('quietseat.audit_reason', true)"
        ).fetchone()

    try:
        with conn.transaction():
            audit_repository.bind_actor(conn, "ADMIN", admin1, "管理员甲修改")
            conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat1,))
        assert settings() in ((None, None, None), ("", "", ""))
        with conn.transaction():
            audit_repository.bind_actor(conn, "ADMIN", admin2, "管理员乙修改")
            conn.execute("UPDATE seats SET status = 'ACTIVE' WHERE id = %s", (seat1,))
        assert settings() in ((None, None, None), ("", "", ""))
        with conn.transaction():
            audit_repository.bind_actor(conn, "SYSTEM", None, "系统过期结算")
            conn.execute(
                "UPDATE users SET restricted_until = %s WHERE id = %s", (_at(LATER_DAY, 10), other),
            )
        assert settings() in ((None, None, None), ("", "", ""))
        rows = _audits_after(start)
        assert len(rows) == 3
        assert [row[1] for row in rows] == [admin1, admin2, None]
        assert [row[7] for row in rows] == ["管理员甲修改", "管理员乙修改", "系统过期结算"]
        assert rows[0][3] == "seats" and rows[0][4] == str(seat1)
        assert rows[0][5] == {"status": "ACTIVE"} and rows[0][6] == {"status": "MAINTENANCE"}
        assert rows[1][5] == {"status": "MAINTENANCE"} and rows[1][6] == {"status": "ACTIVE"}
        assert rows[2][3] == "users" and rows[2][4] == str(other)
        assert rows[2][5] == {"restricted_until": None}

        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.transaction():
                conn.execute("UPDATE seats SET status = 'DISABLED' WHERE id = %s", (seat1,))
        assert settings() in ((None, None, None), ("", "", ""))
        assert _seat_status(seat1) == "ACTIVE"

        before_rollback = _max_audit_id()
        with pytest.raises(RuntimeError):
            with conn.transaction():
                audit_repository.bind_actor(conn, "ADMIN", admin1, "管理员甲回滚")
                conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat1,))
                raise RuntimeError("forced rollback")
        assert settings() in ((None, None, None), ("", "", ""))
        assert _seat_status(seat1) == "ACTIVE"
        assert _audits_after(before_rollback) == []

        with conn.transaction():
            audit_repository.bind_actor(conn, "STUDENT", actor, "学生创建预约")
            res_id = conn.execute(
                "INSERT INTO reservations (user_id, seat_id, start_time, end_time)"
                " VALUES (%s, %s, %s, %s) RETURNING id",
                (actor, scenario["seat_ids"]["A02"], _at(LATER_DAY, 10), _at(LATER_DAY, 11)),
            ).fetchone()[0]
        student_rows = _audits_after(before_rollback)
        assert len(student_rows) == 1
        assert student_rows[0][1] == actor and student_rows[0][3] == "reservations"
        assert student_rows[0][4] == str(res_id) and student_rows[0][7] == "学生创建预约"
        assert settings() in ((None, None, None), ("", "", ""))
    finally:
        conn.close()

    barrier = threading.Barrier(2, timeout=5)
    reason_a = f"并发甲-{scenario['suffix']}"
    reason_b = f"并发乙-{scenario['suffix']}"
    errors = []

    def worker(user_id, reason, seat_id):
        worker_conn = psycopg.connect(url, autocommit=True)
        try:
            barrier.wait()
            with worker_conn.transaction():
                audit_repository.bind_actor(worker_conn, "ADMIN", user_id, reason)
                worker_conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat_id,))
            leaked = worker_conn.execute(
                "SELECT current_setting('quietseat.actor_role', true),"
                " current_setting('quietseat.operator_id', true)"
            ).fetchone()
            assert leaked in ((None, None), ("", ""))
        except BaseException as exc:
            errors.append(exc)
        finally:
            worker_conn.close()

    before_conc = _max_audit_id()
    threads = [
        threading.Thread(target=worker, args=(admin1, reason_a, scenario["seat_ids"]["A03"])),
        threading.Thread(target=worker, args=(admin2, reason_b, scenario["seat_ids"]["A04"])),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not errors, errors
    assert all(not thread.is_alive() for thread in threads)
    conc_rows = _audits_after(before_conc)
    assert len(conc_rows) == 2
    mapping = {row[4]: (row[1], row[7], row[3], row[2]) for row in conc_rows}
    assert mapping == {
        str(scenario["seat_ids"]["A03"]): (admin1, reason_a, "seats", "UPDATE"),
        str(scenario["seat_ids"]["A04"]): (admin2, reason_b, "seats", "UPDATE"),
    }


def test_transaction_atomicity_and_reauditable_fault_injection(scenario):
    admin_id = scenario["user_ids"]["admin1"]
    seat = scenario["seat_ids"]

    before_a = _max_audit_id()
    updated = admin_service.patch_seat(
        seat["A01"], {"status": "MAINTENANCE"}, {"status": "ACTIVE"},
        "正常提交测试", operator_id=admin_id, profile="test",
    )
    assert updated["status"] == "MAINTENANCE"
    rows_a = _audits_after(before_a)
    assert len(rows_a) == 1
    row = rows_a[0]
    assert row[1] == admin_id and row[2] == "UPDATE" and row[3] == "seats"
    assert row[4] == str(seat["A01"]) and row[7] == "正常提交测试"
    assert row[5] == {"status": "ACTIVE"} and row[6] == {"status": "MAINTENANCE"}
    assert _seat_status(seat["A01"]) == "MAINTENANCE"

    before_b = _max_audit_id()
    with pytest.raises(RuntimeError):
        with database.transaction("test") as conn:
            bind_admin(conn, admin_id, "业务后抛错测试")
            conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat["A02"],))
            inside = conn.execute(
                "SELECT count(*) FROM audit_logs WHERE reason = %s", ("业务后抛错测试",),
            ).fetchone()[0]
            assert inside == 1
            raise RuntimeError("forced rollback after audit")
    assert _seat_status(seat["A02"]) == "ACTIVE"
    assert _audits_after(before_b) == []

    marker = uuid.uuid4().hex[:12]
    func_name = f"m62_fault_audit_{marker}"
    trig_name = f"m62_fault_audit_{marker}"
    reason_c = f"审计故障注入-{marker}"
    before_c = _max_audit_id()
    with pytest.raises(psycopg.errors.CheckViolation) as info:
        with database.transaction("test") as conn:
            conn.execute(
                "CREATE FUNCTION " + func_name + "() RETURNS trigger LANGUAGE plpgsql AS $$"
                " BEGIN RAISE EXCEPTION 'M6.2 注入的审计写入失败' USING ERRCODE = 'check_violation';"
                " END; $$"
            )
            conn.execute(
                "CREATE TRIGGER " + trig_name + " BEFORE INSERT ON audit_logs FOR EACH ROW"
                " WHEN (NEW.table_name = 'seats' AND NEW.record_id = '" + str(seat["A03"]) + "'"
                " AND NEW.reason = '" + reason_c + "')"
                " EXECUTE FUNCTION " + func_name + "()"
            )
            bind_admin(conn, admin_id, reason_c)
            conn.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (seat["A03"],))
    assert "审计写入失败" in str(info.value)
    assert _seat_status(seat["A03"]) == "ACTIVE"
    assert _audits_after(before_c) == []
    with database.transaction("test") as conn:
        obj_count = conn.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = %s", (func_name,),
        ).fetchone()[0]
        trig_count = conn.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname = %s", (trig_name,),
        ).fetchone()[0]
        names = {r[0] for r in conn.execute(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
        ).fetchall()}
    assert obj_count == 0 and trig_count == 0 and names == EXPECTED_TRIGGERS

    control_start = _max_audit_id()
    admin_service.patch_seat(
        seat["A03"], {"status": "MAINTENANCE"}, {"status": "ACTIVE"},
        "故障后正常审计", operator_id=admin_id, profile="test",
    )
    control_rows = _audits_after(control_start)
    assert len(control_rows) == 1 and control_rows[0][7] == "故障后正常审计"
    assert _seat_status(seat["A03"]) == "MAINTENANCE"

    marker2 = uuid.uuid4().hex[:12]
    seq_name = f"m62_multi_seq_{marker2}"
    func2 = f"m62_multi_audit_{marker2}"
    trig2 = f"m62_multi_audit_{marker2}"
    reason_d = f"多行故障-{marker2}"
    before_d = _max_audit_id()
    with pytest.raises(psycopg.errors.CheckViolation) as info2:
        with database.transaction("test") as conn:
            conn.execute("CREATE SEQUENCE " + seq_name)
            conn.execute(
                "CREATE FUNCTION " + func2 + "() RETURNS trigger LANGUAGE plpgsql AS $$"
                " DECLARE n bigint; BEGIN"
                " n := nextval('" + seq_name + "');"
                " IF n >= 2 THEN RAISE EXCEPTION 'M6.2 多行中途审计失败'"
                " USING ERRCODE = 'check_violation'; END IF;"
                " RETURN NEW; END; $$"
            )
            conn.execute(
                "CREATE TRIGGER " + trig2 + " BEFORE INSERT ON audit_logs FOR EACH ROW"
                " WHEN (NEW.table_name = 'seats' AND NEW.reason = '" + reason_d + "')"
                " EXECUTE FUNCTION " + func2 + "()"
            )
            bind_admin(conn, admin_id, reason_d)
            conn.execute(
                "UPDATE seats SET status = 'MAINTENANCE' WHERE id IN (%s, %s)",
                (seat["A02"], seat["A05"]),
            )
    assert "多行中途审计失败" in str(info2.value)
    with database.transaction("test") as conn:
        statuses = dict(conn.execute(
            "SELECT id, status FROM seats WHERE id IN (%s, %s)", (seat["A02"], seat["A05"]),
        ).fetchall())
        residual_proc = conn.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = %s", (func2,),
        ).fetchone()[0]
        residual_trig = conn.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname = %s", (trig2,),
        ).fetchone()[0]
        residual_seq = conn.execute(
            "SELECT count(*) FROM pg_class WHERE relkind = 'S' AND relname = %s", (seq_name,),
        ).fetchone()[0]
        names = {r[0] for r in conn.execute(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
        ).fetchall()}
    assert statuses == {seat["A02"]: "ACTIVE", seat["A05"]: "ACTIVE"}
    assert residual_proc == 0 and residual_trig == 0 and residual_seq == 0
    assert names == EXPECTED_TRIGGERS
    assert _audits_after(before_d) == []

    before_e = _max_audit_id()
    with pytest.raises(psycopg.errors.UniqueViolation):
        with database.transaction("test") as conn:
            bind_admin(conn, admin_id, "多行约束失败")
            conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, 'B91', 20, 0), (%s, 'B91', 21, 0)",
                (scenario["room_id"], scenario["room_id"]),
            )
    with database.transaction("test") as conn:
        partial = conn.execute(
            "SELECT count(*) FROM seats WHERE room_id = %s AND seat_number = 'B91'",
            (scenario["room_id"],),
        ).fetchone()[0]
    assert partial == 0
    assert _audits_after(before_e) == []


def _expected_demo_audit_baseline(gen) -> tuple[dict, int, int, int]:
    base = gen.build_plan(20261225, date(2026, 12, 25))
    plan = gen.build_reservation_plan(20261225, date(2026, 12, 25), 840)
    gen.validate_reservation_plan(plan)
    room_count = len(base["rooms"])
    seat_count = sum(len(room["seats"]) for room in base["rooms"])
    schedule_count = room_count * 7
    reservation_count = len(plan["reservations"])
    violation_count = len(plan["violations"])
    restricted_count = sum(1 for value in plan["restricted_until"] if value is not None)
    maintenance_count = len(plan["maintenance_seats"])
    components = {
        "study_rooms INSERT": room_count,
        "seats INSERT": seat_count,
        "room_schedules INSERT": schedule_count,
        "reservations INSERT": reservation_count,
        "violations INSERT": violation_count,
        "users restricted_until UPDATE": restricted_count,
        "seats status UPDATE": maintenance_count,
    }
    base_total = room_count + seat_count + schedule_count
    history_total = reservation_count + violation_count + restricted_count + maintenance_count
    return components, base_total, history_total, base_total + history_total


def test_demo_generator_compatibility_and_dual_baselines(scenario, monkeypatch, capsys):
    script_path = ROOT / "scripts/generate_demo_data.py"
    spec = importlib.util.spec_from_file_location("m62_demo_generator", script_path)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    text = script_path.read_text(encoding="utf-8")
    assert gen.AUDIT_REASON == "演示数据初始化"
    calls = re.findall(r"^\s+bind_system_audit_context\(cur\)$", text, re.M)
    assert len(calls) == 3
    assert "set_config(%s, %s, true)" in text
    lowered = text.lower()
    for forbidden in ("disable trigger", "session_replication_role", "audit_skip", "skip_audit"):
        assert forbidden not in lowered
    apply_plan_src = text[text.index("def apply_plan"):text.index("def apply_reservations")]
    apply_res_src = text[text.index("def apply_reservations"):text.index("def rollback_check")]
    rollback_src = text[text.index("def rollback_check"):text.index("def parse_args")]
    assert apply_plan_src.index("bind_system_audit_context(cur)") < apply_plan_src.index("INSERT INTO study_rooms")
    assert apply_res_src.index("bind_system_audit_context(cur)") < apply_res_src.index("load_mapping(cur)")
    assert rollback_src.index("bind_system_audit_context(cur)") < rollback_src.index("load_mapping(cur)")

    base = gen.build_plan(20261225, date(2026, 12, 25))
    assert len(base["rooms"]) == 5
    assert sum(len(room["seats"]) for room in base["rooms"]) == 216
    assert len(base["accounts"]) == 302
    assert [account["username"] for account in base["accounts"][:2]] == ["student001", "student002"]
    assert [account["username"] for account in base["accounts"][-2:]] == ["admin01", "admin02"]
    plan = gen.build_reservation_plan(20261225, date(2026, 12, 25), 840)
    stats = gen.validate_reservation_plan(plan)
    assert len(plan["reservations"]) == 10000
    assert len(plan["violations"]) == 800
    assert sum(1 for value in plan["restricted_until"] if value is not None) == 60
    assert len(plan["maintenance_seats"]) == 4
    status_counts = {}
    for record in plan["reservations"]:
        status_counts[record["status"]] = status_counts.get(record["status"], 0) + 1
    assert status_counts == {
        "COMPLETED": 8000, "CANCELLED": 800, "NO_SHOW": 800, "BOOKED": 300, "CHECKED_IN": 100,
    }
    assert stats["restricted_users"] == 60
    assert stats["r06_violations"] == 0 and stats["overlaps"] == 0
    for name in ("PGPASSWORD", "QUIETSEAT_DEMO_PASSWORD", "DATABASE_URL", "TEST_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    assert gen.main(["--seed", "20261225", "--base-date", "2026-12-25"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["mode"] == "preview"
    assert preview["counts"]["seats"] == 216 and preview["counts"]["users"] == 302
    monkeypatch.undo()

    components, base_total, history_total, expected_total = _expected_demo_audit_baseline(gen)
    assert components == {
        "study_rooms INSERT": 5,
        "seats INSERT": 216,
        "room_schedules INSERT": 35,
        "reservations INSERT": 10000,
        "violations INSERT": 800,
        "users restricted_until UPDATE": 60,
        "seats status UPDATE": 4,
    }
    assert base_total == 256 and history_total == 10864 and expected_total == 11120
    assert components["users restricted_until UPDATE"] == stats["restricted_users"] == 60
    assert components["seats status UPDATE"] == len(plan["maintenance_seats"]) == 4
    assert components["reservations INSERT"] == sum(status_counts.values()) == 10000
    db_readme = (ROOT / "database/README.md").read_text(encoding="utf-8")
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for doc in (db_readme, root_readme):
        assert str(expected_total) in doc
        assert str(base_total) in doc and str(history_total) in doc
        assert "11116" not in doc
        assert "未执行真实全新空库重建" in doc
    assert "演示数据初始化" in db_readme
    assert "用户 INSERT 不设审计触发" in db_readme or "users 为 INSERT 不设审计触发" in db_readme
    assert "operator_id" in db_readme and "NULL" in db_readme

    captured = {}
    marker = uuid.uuid4().hex[:8]

    class InjectedFailure(RuntimeError):
        pass

    with pytest.raises(InjectedFailure):
        with database.transaction("test") as conn:
            cur = conn.cursor()
            gen.bind_system_audit_context(cur)
            settings = conn.execute(
                "SELECT current_setting('quietseat.actor_role', true),"
                " current_setting('quietseat.operator_id', true),"
                " current_setting('quietseat.audit_reason', true)"
            ).fetchone()
            assert settings == ("SYSTEM", "", "演示数据初始化")
            temp_room = conn.execute(
                "INSERT INTO study_rooms (name, building, floor, description)"
                " VALUES (%s, %s, 9, %s) RETURNING id",
                (f"M62演示导入-{marker}", scenario["building"], "模拟演示导入"),
            ).fetchone()[0]
            temp_seat = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, 'D01', 0, 0) RETURNING id",
                (temp_room,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, 1, '08:00', '22:00')",
                (temp_room,),
            )
            res_id = conn.execute(
                "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
                " VALUES (%s, %s, %s, %s, 'NO_SHOW') RETURNING id",
                (scenario["user_ids"]["actor"], temp_seat, _at(DAY, 10), _at(DAY, 11)),
            ).fetchone()[0]
            viol_id = conn.execute(
                "INSERT INTO violations (reservation_id, type, created_at)"
                " VALUES (%s, 'NO_SHOW', %s) RETURNING id",
                (res_id, _at(DAY, 10, 15)),
            ).fetchone()[0]
            conn.execute(
                "UPDATE users SET restricted_until = %s WHERE id = %s",
                (_at(LATER_DAY, 10), scenario["user_ids"]["other"]),
            )
            conn.execute(
                "UPDATE seats SET status = 'MAINTENANCE' WHERE id = %s", (temp_seat,),
            )
            inside = conn.execute(
                "SELECT table_name, operation, operator_id, reason, record_id, old_data, new_data, id"
                " FROM audit_logs WHERE"
                " (table_name = 'study_rooms' AND record_id = %s)"
                " OR (table_name = 'seats' AND record_id = %s)"
                " OR (table_name = 'room_schedules' AND record_id = %s)"
                " OR (table_name = 'reservations' AND record_id = %s)"
                " OR (table_name = 'violations' AND record_id = %s)"
                " OR (table_name = 'users' AND record_id = %s)"
                " ORDER BY id",
                (
                    str(temp_room), str(temp_seat), f"{temp_room}:1", str(res_id),
                    str(viol_id), str(scenario["user_ids"]["other"]),
                ),
            ).fetchall()
            assert [(row[0], row[1]) for row in inside] == [
                ("study_rooms", "INSERT"), ("seats", "INSERT"), ("room_schedules", "INSERT"),
                ("reservations", "INSERT"), ("violations", "INSERT"),
                ("users", "UPDATE"), ("seats", "UPDATE"),
            ]
            assert all(row[2] is None and row[3] == "演示数据初始化" for row in inside)
            assert set(inside[0][6]) == WHITELIST_KEYS["study_rooms"]
            assert set(inside[5][5]) == {"restricted_until"} and set(inside[5][6]) == {"restricted_until"}
            assert inside[6][5] == {"status": "ACTIVE"} and inside[6][6] == {"status": "MAINTENANCE"}
            captured["audit_ids"] = [row[7] for row in inside]
            captured["refs"] = (
                str(temp_room), str(temp_seat), f"{temp_room}:1", str(res_id),
                str(viol_id), str(scenario["user_ids"]["other"]),
            )
            raise InjectedFailure("演示导入回滚演练")
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT count(*) FROM study_rooms WHERE name = %s", (f"M62演示导入-{marker}",)
        ).fetchone()[0] == 0
        assert len(captured["audit_ids"]) == 7
        assert conn.execute(
            "SELECT count(*) FROM audit_logs WHERE id = ANY(%s)", (captured["audit_ids"],),
        ).fetchone()[0] == 0
        room_ref, seat_ref, schedule_ref, res_ref, viol_ref, user_ref = captured["refs"]
        assert conn.execute(
            "SELECT count(*) FROM audit_logs WHERE"
            " (table_name = 'study_rooms' AND record_id = %s)"
            " OR (table_name = 'seats' AND record_id = %s)"
            " OR (table_name = 'room_schedules' AND record_id = %s)"
            " OR (table_name = 'reservations' AND record_id = %s)"
            " OR (table_name = 'violations' AND record_id = %s)"
            " OR (table_name = 'users' AND record_id = %s)",
            (room_ref, seat_ref, schedule_ref, res_ref, viol_ref, user_ref),
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT restricted_until FROM users WHERE id = %s", (scenario["user_ids"]["other"],)
        ).fetchone()[0] is None
    with pytest.raises(psycopg.errors.CheckViolation):
        with database.transaction("test") as conn:
            conn.execute(
                "INSERT INTO study_rooms (name, building, floor, description) VALUES (%s, %s, 9, %s)",
                (f"M62无上下文-{marker}", scenario["building"], "无上下文"),
            )
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT count(*) FROM study_rooms WHERE name = %s", (f"M62无上下文-{marker}",)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT count(*) FROM audit_logs WHERE table_name = 'study_rooms' AND new_data ->> 'name' = %s",
            (f"M62无上下文-{marker}",),
        ).fetchone()[0] == 0


def test_ddl_idempotent_reapply_and_transaction_rollback(scenario):
    psql = shutil.which("psql")
    if not psql:
        pytest.fail("DDL 用例需要本机 psql")
    url = database.resolve_database_url("test")
    base = _snapshot()
    env = os.environ.copy()
    env["PGCLIENTENCODING"] = "UTF8"
    script = ROOT / "database/06_triggers.sql"

    def run_psql(args, input_text=None):
        return subprocess.run(
            [psql, url, "-X", "-v", "ON_ERROR_STOP=1", *args],
            input=input_text, cwd=ROOT, env=env, capture_output=True,
            encoding="utf-8", errors="replace", timeout=60,
        )

    first = run_psql(["-1", "-f", str(script)])
    assert first.returncode == 0, first.stderr
    second = run_psql(["-1", "-f", str(script)])
    assert second.returncode == 0, second.stderr
    after_reapply = _snapshot()
    assert after_reapply[0] == base[0]
    assert after_reapply[1] == base[1]
    assert after_reapply[3] == base[3]
    assert after_reapply[4] == EXPECTED_TRIGGERS
    assert after_reapply[5] == base[5]

    marker = uuid.uuid4().hex[:10]
    seq_name = f"m62_rollback_seq_{marker}"
    func_name = f"m62_rollback_fn_{marker}"
    trig_name = f"m62_rollback_tr_{marker}"
    failing_sql = (
        "\\i database/06_triggers.sql\n"
        "DROP TRIGGER audit_seats ON seats;\n"
        f"CREATE SEQUENCE {seq_name};\n"
        f"CREATE FUNCTION {func_name}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END; $$;\n"
        f"CREATE TRIGGER {trig_name} BEFORE UPDATE ON seats FOR EACH ROW EXECUTE FUNCTION {func_name}();\n"
        "SELECT 1 / 0;\n"
    )
    failed = run_psql(["-1"], input_text=failing_sql)
    assert failed.returncode != 0
    after_failed = _snapshot()
    assert after_failed[0] == base[0]
    assert after_failed[1] == base[1]
    assert after_failed[3] == base[3]
    assert after_failed[4] == EXPECTED_TRIGGERS
    assert after_failed[5] == base[5]
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = %s", (func_name,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname = %s", (trig_name,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT count(*) FROM pg_class WHERE relkind = 'S' AND relname = %s", (seq_name,)
        ).fetchone()[0] == 0


def _make_app(clock):
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    app_instance.dependency_overrides[reservation_api.current_time] = lambda: clock["now"]
    app_instance.dependency_overrides[admin_api.clock_provider] = lambda: (lambda: clock["now"])
    return app_instance


def _client(app_instance):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_instance, raise_app_exceptions=False),
        base_url="http://127.0.0.1",
    )


async def _login(client, username: str, password: str = TEST_PASSWORD):
    response = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response


def _manual_session(user_id: int, *, expired: bool = False) -> str:
    token = "m62-" + secrets.token_urlsafe(24)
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


def test_admin_audit_and_violation_readonly_api(scenario):
    clock = {"now": _at(date(2027, 1, 4), 9)}
    admin_id = scenario["user_ids"]["admin1"]
    actor_id = scenario["user_ids"]["actor"]
    other_id = scenario["user_ids"]["other"]
    disabled_id = scenario["user_ids"]["disabled"]
    restricted_id = scenario["user_ids"]["restricted"]
    marker = f"m62date-{scenario['suffix']}"
    page_marker = f"m62page-{scenario['suffix']}"
    page_interference = f"m62pageother-{scenario['suffix']}"
    markers = [
        ("reservations", marker),
        ("reservations", page_marker),
        ("reservations", page_interference),
    ]
    boundary_times = (
        _at(DAY, 0, 0, 0), _at(DAY, 23, 59, 59), _at(NEXT_DAY, 0, 0, 0),
    )
    page_specs = (
        (_at(DAY, 8, 0, 0), "分页夹具-1"),
        (_at(DAY, 8, 0, 0), "分页夹具-2"),
        (_at(DAY, 9, 0, 0), "分页夹具-3"),
        (_at(NEXT_DAY, 8, 0, 0), "分页夹具-4"),
        (_at(NEXT_DAY, 9, 0, 0), "分页夹具-5"),
    )
    try:
        marker_ids = []
        page_expect = []
        with database.transaction("test") as conn:
            for created_at in boundary_times:
                marker_ids.append(conn.execute(
                    "INSERT INTO audit_logs (operator_id, operation, table_name, record_id,"
                    " old_data, new_data, reason, created_at)"
                    " VALUES (NULL, 'INSERT', 'reservations', %s, NULL, '{}'::jsonb, %s, %s)"
                    " RETURNING id",
                    (marker, "日期边界夹具", created_at),
                ).fetchone()[0])
            for created_at, reason in page_specs:
                inserted = conn.execute(
                    "INSERT INTO audit_logs (operator_id, operation, table_name, record_id,"
                    " old_data, new_data, reason, created_at)"
                    " VALUES (NULL, 'INSERT', 'reservations', %s, NULL, '{}'::jsonb, %s, %s)"
                    " RETURNING id",
                    (page_marker, reason, created_at),
                ).fetchone()[0]
                page_expect.append((created_at, inserted))
            page_interference_id = conn.execute(
                "INSERT INTO audit_logs (operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason, created_at)"
                " VALUES (NULL, 'INSERT', 'reservations', %s, NULL, '{}'::jsonb, %s, %s)"
                " RETURNING id",
                (page_interference, "分页干扰", _at(DAY, 8, 30, 0)),
            ).fetchone()[0]
        with database.transaction("test") as conn:
            bind_system(conn, "独立违约干扰夹具")
            inter_res_id = conn.execute(
                "INSERT INTO reservations (user_id, seat_id, start_time, end_time)"
                " VALUES (%s, %s, %s, %s) RETURNING id",
                (restricted_id, scenario["seat_ids"]["A03"],
                 _at(LATER_DAY, 10), _at(LATER_DAY, 11)),
            ).fetchone()[0]
            inter_viol_id = conn.execute(
                "INSERT INTO violations (reservation_id, type, created_at)"
                " VALUES (%s, 'NO_SHOW', %s) RETURNING id",
                (inter_res_id, _at(LATER_DAY, 10, 15)),
            ).fetchone()[0]

        async def run():
            app_instance = _make_app(clock)
            anon = _client(app_instance)
            admin = _client(app_instance)
            student = _client(app_instance)
            restricted = _client(app_instance)
            expired = _client(app_instance)
            disabled = _client(app_instance)
            try:
                no_auth = await anon.get("/api/admin/audit-logs", params={"table_name": "bogus"})
                assert no_auth.status_code == 401
                assert no_auth.json()["code"] == "UNAUTHENTICATED"
                no_auth_v = await anon.get("/api/admin/violations", params={"user_id": 0})
                assert no_auth_v.status_code == 401

                await _login(admin, scenario["usernames"]["admin1"])
                await _login(student, scenario["usernames"]["actor"])
                await _login(restricted, scenario["usernames"]["restricted"])
                expired.cookies.set("quietseat_session", _manual_session(actor_id, expired=True))
                disabled.cookies.set("quietseat_session", _manual_session(disabled_id))
                for client in (student, restricted):
                    assert (await client.get("/api/admin/audit-logs")).status_code == 403
                    assert (await client.get("/api/admin/violations")).status_code == 403
                for client in (expired, disabled):
                    assert (await client.get("/api/admin/audit-logs")).status_code == 401
                    assert (await client.get("/api/admin/violations")).status_code == 401

                patched = await admin.patch(
                    f"/api/admin/seats/{scenario['seat_ids']['A01']}",
                    json={
                        "changes": {"status": "MAINTENANCE"},
                        "expected": {"status": "ACTIVE"},
                        "reason": "自由文本说明-哨兵",
                    },
                )
                assert patched.status_code == 200, patched.text
                created = await student.post("/api/reservations", json={
                    "seat_id": scenario["seat_ids"]["A02"],
                    "start_time": _at(DAY, 10).isoformat(),
                    "end_time": _at(DAY, 11).isoformat(),
                })
                assert created.status_code == 201, created.text
                res_id = created.json()["id"]
                expired_result = expiry_service.process_expired_reservations(
                    now=_at(DAY, 10, 15), user_id=actor_id, profile="test",
                )
                assert expired_result == {
                    "no_show_count": 1, "completed_count": 0, "restricted_count": 0,
                }
                with database.transaction("test") as conn:
                    target_violation = conn.execute(
                        "SELECT id FROM violations WHERE reservation_id = %s", (res_id,),
                    ).fetchone()
                assert target_violation is not None
                viol_id = target_violation[0]

                resp = await admin.get("/api/admin/audit-logs", params={
                    "operator_id": admin_id, "table_name": "seats",
                    "record_id": str(scenario["seat_ids"]["A01"]),
                })
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["page"] == 1 and body["page_size"] == 20
                assert body["total"] == 1
                admin_item = body["items"][0]
                assert admin_item["operator_role"] == "ADMIN"
                assert admin_item["operation"] == "UPDATE"
                assert admin_item["reason"] == "自由文本说明-哨兵"
                assert admin_item["old_data"] == {"status": "ACTIVE"}
                assert admin_item["new_data"] == {"status": "MAINTENANCE"}

                resp = await admin.get("/api/admin/audit-logs", params={
                    "operator_id": actor_id, "table_name": "reservations",
                    "operation": "INSERT", "record_id": str(res_id),
                })
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["total"] == 1
                item = body["items"][0]
                assert set(item) == {
                    "id", "operator_id", "operator_role", "operation", "table_name",
                    "record_id", "old_data", "new_data", "reason", "created_at",
                }
                assert item["operator_role"] == "STUDENT" and item["reason"] == "学生创建预约"
                assert item["old_data"] is None
                assert set(item["new_data"]) == WHITELIST_KEYS["reservations"]

                resp = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "violations", "operation": "INSERT",
                    "record_id": str(viol_id),
                })
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["total"] == 1
                system_item = body["items"][0]
                assert system_item["operator_id"] is None
                assert system_item["operator_role"] == "SYSTEM"
                assert system_item["reason"] == "系统过期结算"
                assert system_item["old_data"] is None
                assert set(system_item["new_data"]) == WHITELIST_KEYS["violations"]
                assert system_item["new_data"]["reservation_id"] == res_id
                assert system_item["new_data"]["type"] == "NO_SHOW"
                assert datetime.fromisoformat(
                    str(system_item["new_data"]["created_at"])
                ).astimezone(SHANGHAI) == _at(DAY, 10, 15)

                resp = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "violations", "operation": "INSERT",
                    "record_id": str(inter_viol_id),
                })
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["total"] == 1
                inter_item = body["items"][0]
                assert inter_item["id"] != system_item["id"]
                assert inter_item["operator_id"] is None
                assert inter_item["operator_role"] == "SYSTEM"
                assert inter_item["reason"] == "独立违约干扰夹具"
                assert inter_item["new_data"]["reservation_id"] == inter_res_id
                assert inter_item["new_data"]["type"] == "NO_SHOW"
                assert datetime.fromisoformat(
                    str(inter_item["new_data"]["created_at"])
                ).astimezone(SHANGHAI) == _at(LATER_DAY, 10, 15)

                resp = await admin.get("/api/admin/audit-logs", params={
                    "operator_id": other_id, "table_name": "seats",
                    "record_id": str(scenario["seat_ids"]["A01"]),
                })
                assert resp.status_code == 200
                assert resp.json()["total"] == 0 and resp.json()["items"] == []

                all_items = []
                page_sizes = []
                page = 1
                total = None
                while True:
                    resp = await admin.get("/api/admin/audit-logs", params={
                        "table_name": "reservations", "record_id": page_marker,
                        "page": page, "page_size": 2,
                    })
                    assert resp.status_code == 200, resp.text
                    data = resp.json()
                    if total is None:
                        total = data["total"]
                    assert data["total"] == total
                    if not data["items"]:
                        break
                    page_sizes.append(len(data["items"]))
                    all_items.extend(data["items"])
                    page += 1
                    assert page < 20
                expected_page_ids = [
                    item_id for _, item_id in sorted(
                        page_expect, key=lambda item: (item[0], item[1]), reverse=True,
                    )
                ]
                assert total == 5
                assert page_sizes == [2, 2, 1]
                ids = [row["id"] for row in all_items]
                assert len(ids) == 5 and len(set(ids)) == 5
                assert ids == expected_page_ids
                assert all(row["record_id"] == page_marker for row in all_items)
                keys = [
                    (datetime.fromisoformat(row["created_at"]), row["id"]) for row in all_items
                ]
                assert keys == sorted(keys, key=lambda key: (key[0], key[1]), reverse=True)
                assert page_interference_id not in ids
                interference = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": page_interference,
                })
                assert interference.status_code == 200
                assert interference.json()["total"] == 1
                assert interference.json()["items"][0]["id"] == page_interference_id
                beyond = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": page_marker,
                    "page": 99, "page_size": 2,
                })
                assert beyond.json()["items"] == [] and beyond.json()["total"] == 5

                same_day = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": marker,
                    "from": "2027-01-05", "to": "2027-01-05",
                })
                assert same_day.status_code == 200 and same_day.json()["total"] == 2
                assert [row["id"] for row in same_day.json()["items"]] == [
                    marker_ids[1], marker_ids[0],
                ]
                next_day = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": marker,
                    "from": "2027-01-06", "to": "2027-01-06",
                })
                assert next_day.json()["total"] == 1
                assert [row["id"] for row in next_day.json()["items"]] == [marker_ids[2]]
                both_days = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": marker,
                    "from": "2027-01-05", "to": "2027-01-06",
                })
                assert both_days.json()["total"] == 3
                assert [row["id"] for row in both_days.json()["items"]] == [
                    marker_ids[2], marker_ids[1], marker_ids[0],
                ]
                from_only = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": marker, "from": "2027-01-06",
                })
                assert from_only.json()["total"] == 1
                assert [row["id"] for row in from_only.json()["items"]] == [marker_ids[2]]
                to_only = await admin.get("/api/admin/audit-logs", params={
                    "table_name": "reservations", "record_id": marker, "to": "2027-01-05",
                })
                assert to_only.json()["total"] == 2
                assert [row["id"] for row in to_only.json()["items"]] == [
                    marker_ids[1], marker_ids[0],
                ]

                invalid_audit_params = [
                    {"table_name": "sessions"}, {"table_name": "audit_logs"},
                    {"table_name": "unknown"}, {"operation": "TRUNCATE"},
                    {"operator_id": 0}, {"operator_id": "abc"}, {"page": 0},
                    {"page_size": 101}, {"from": "2027-1-5"}, {"from": "bad"},
                    {"from": "2027-01-06", "to": "2027-01-05"},
                    {"to": "9999-12-31"}, {"from": "9999-12-31"},
                    {"record_id": ""}, {"record_id": "x" * 101},
                ]
                for params in invalid_audit_params:
                    resp = await admin.get("/api/admin/audit-logs", params=params)
                    assert resp.status_code == 422, (params, resp.status_code, resp.text)
                    assert resp.json()["code"] == "VALIDATION_ERROR"

                violations_resp = await admin.get(
                    "/api/admin/violations", params={"reservation_id": res_id},
                )
                assert violations_resp.status_code == 200, violations_resp.text
                vbody = violations_resp.json()
                assert vbody["total"] == 1
                vitem = vbody["items"][0]
                assert set(vitem) == {
                    "id", "reservation_id", "user_id", "username", "real_name", "type", "created_at",
                }
                assert vitem["reservation_id"] == res_id and vitem["user_id"] == actor_id
                assert vitem["username"] == scenario["usernames"]["actor"]
                assert vitem["type"] == "NO_SHOW"
                assert datetime.fromisoformat(vitem["created_at"]) == _at(DAY, 10, 15)
                by_user = await admin.get("/api/admin/violations", params={"user_id": actor_id})
                assert by_user.status_code == 200
                assert by_user.json()["total"] == 1
                assert by_user.json()["items"][0]["reservation_id"] == res_id
                empty_user = await admin.get("/api/admin/violations", params={"user_id": other_id})
                assert empty_user.json()["total"] == 0 and empty_user.json()["items"] == []
                by_date = await admin.get("/api/admin/violations", params={
                    "user_id": actor_id, "from": "2027-01-05", "to": "2027-01-05",
                })
                assert by_date.status_code == 200
                assert by_date.json()["total"] == 1
                assert by_date.json()["items"][0]["reservation_id"] == res_id
                interference_by_user = await admin.get(
                    "/api/admin/violations", params={"user_id": restricted_id},
                )
                assert interference_by_user.status_code == 200
                assert interference_by_user.json()["total"] == 1
                assert interference_by_user.json()["items"][0]["reservation_id"] == inter_res_id
                empty_date = await admin.get("/api/admin/violations", params={
                    "user_id": actor_id, "from": "2027-01-06", "to": "2027-01-06",
                })
                assert empty_date.status_code == 200
                assert empty_date.json()["total"] == 0 and empty_date.json()["items"] == []
                for params in [
                    {"user_id": 0}, {"user_id": "abc"}, {"reservation_id": 0},
                    {"page": 0}, {"page_size": 101}, {"from": "bad"},
                    {"from": "2027-01-06", "to": "2027-01-05"},
                    {"to": "9999-12-31"}, {"from": "9999-12-31"},
                ]:
                    resp = await admin.get("/api/admin/violations", params=params)
                    assert resp.status_code == 422, (params, resp.status_code, resp.text)
                    assert resp.json()["code"] == "VALIDATION_ERROR"

                for method in ("POST", "PUT", "PATCH", "DELETE"):
                    for path in ("/api/admin/audit-logs", "/api/admin/violations"):
                        resp = await admin.request(method, path, json={})
                        assert resp.status_code == 405, (method, path, resp.status_code, resp.text)
                        assert resp.json()["code"] == "METHOD_NOT_ALLOWED"

                audit_text = (await admin.get(
                    "/api/admin/audit-logs", params={"page_size": 100},
                )).text
                assert "scrypt$" not in audit_text
                assert "password_hash" not in audit_text and "token_hash" not in audit_text
                assert scenario["usernames"]["actor"] not in audit_text
                assert "M62临时-actor" not in audit_text
                assert "Traceback" not in audit_text and "SELECT " not in audit_text
                violation_text = (await admin.get(
                    "/api/admin/violations", params={"page_size": 100},
                )).text
                assert "scrypt$" not in violation_text
                assert "password_hash" not in violation_text
                assert "token_hash" not in violation_text
                error_text = (await admin.get(
                    "/api/admin/audit-logs", params={"table_name": "bogus"},
                )).text
                assert "Traceback" not in error_text and "SELECT " not in error_text
                assert "scrypt$" not in error_text
            finally:
                for client in (anon, admin, student, restricted, expired, disabled):
                    await client.aclose()

        asyncio.run(run())
    finally:
        with database.transaction("test") as conn:
            purge_audit_logs(conn, record_keys=markers)


def test_operator_role_derived_from_current_user_role(scenario):
    other_id = scenario["user_ids"]["other"]
    seat_id = scenario["seat_ids"]["A02"]
    start = _max_audit_id()
    with database.transaction("test") as conn:
        bind_student(conn, other_id, "角色推导夹具")
        res_id = conn.execute(
            "INSERT INTO reservations (user_id, seat_id, start_time, end_time)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (other_id, seat_id, _at(LATER_DAY, 10), _at(LATER_DAY, 11)),
        ).fetchone()[0]
    first = audit_service.list_audit_logs(operator_id=other_id, record_id=str(res_id), profile="test")
    assert first["total"] == 1
    assert first["items"][0]["operator_role"] == "STUDENT"
    try:
        with database.transaction("test") as conn:
            bind_system(conn, "角色变更夹具")
            conn.execute("UPDATE users SET role = 'ADMIN' WHERE id = %s", (other_id,))
        promoted = audit_service.list_audit_logs(operator_id=other_id, record_id=str(res_id), profile="test")
        assert promoted["items"][0]["operator_role"] == "ADMIN"
        with database.transaction("test") as conn:
            role_audits = conn.execute(
                "SELECT count(*) FROM audit_logs WHERE id > %s AND table_name = 'users' AND record_id = %s",
                (start, str(other_id)),
            ).fetchone()[0]
        assert role_audits == 0
    finally:
        with database.transaction("test") as conn:
            bind_system(conn, "角色恢复夹具")
            conn.execute("UPDATE users SET role = 'STUDENT' WHERE id = %s", (other_id,))
    restored = audit_service.list_audit_logs(operator_id=other_id, record_id=str(res_id), profile="test")
    assert restored["items"][0]["operator_role"] == "STUDENT"


def test_fixture_cleanup_preserves_other_session_audit_rows(scenario):
    admin_id = scenario["user_ids"]["admin1"]
    seat_id = scenario["seat_ids"]["A01"]
    updated = admin_service.patch_seat(
        seat_id, {"status": "MAINTENANCE"}, {"status": "ACTIVE"},
        "清理边界本测试夹具", operator_id=admin_id, profile="test",
    )
    assert updated["status"] == "MAINTENANCE"
    with database.transaction("test") as conn:
        own = conn.execute(
            "SELECT id, operator_id, operation, table_name, record_id,"
            " old_data, new_data, reason, created_at FROM audit_logs"
            " WHERE operator_id = %s AND table_name = 'seats' AND record_id = %s"
            " ORDER BY id DESC LIMIT 1",
            (admin_id, str(seat_id)),
        ).fetchone()
    assert own is not None and own[7] == "清理边界本测试夹具"

    marker = uuid.uuid4().hex[:12]
    url = database.resolve_database_url("test")
    other = psycopg.connect(url, autocommit=True)
    other_room = None
    try:
        with other.transaction():
            audit_repository.bind_actor(other, "SYSTEM", None, f"独立会话合法夹具-{marker}")
            other_room = other.execute(
                "INSERT INTO study_rooms (name, building, floor, description)"
                " VALUES (%s, %s, 1, %s) RETURNING id",
                (f"独立会话室-{marker}", f"独立会话楼-{marker}", f"独立会话审计-{marker}"),
            ).fetchone()[0]
        with other.transaction():
            other_rows = other.execute(
                "SELECT id, operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason, created_at FROM audit_logs"
                " WHERE table_name = 'study_rooms' AND record_id = %s ORDER BY id",
                (str(other_room),),
            ).fetchall()
        assert len(other_rows) == 1
        other_row = other_rows[0]
        assert other_row[1] is None and other_row[2] == "INSERT" and other_row[3] == "study_rooms"
        assert other_row[4] == str(other_room) and marker in other_row[7]

        _cleanup(scenario)
        with database.transaction("test") as conn:
            assert conn.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s", (own[0],),
            ).fetchone()[0] == 0
            assert conn.execute(
                "SELECT count(*) FROM seats WHERE id = %s", (seat_id,),
            ).fetchone()[0] == 0
            assert conn.execute(
                "SELECT count(*) FROM users WHERE id = %s", (admin_id,),
            ).fetchone()[0] == 0
            preserved = conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id,"
                " old_data, new_data, reason, created_at FROM audit_logs WHERE id = %s",
                (other_row[0],),
            ).fetchone()
            assert preserved == other_row
            assert conn.execute(
                "SELECT count(*) FROM study_rooms WHERE id = %s", (other_room,),
            ).fetchone()[0] == 1
    finally:
        try:
            with other.transaction():
                audit_repository.bind_actor(other, "SYSTEM", None, "独立会话夹具清理")
                if other_room is not None:
                    other.execute("DELETE FROM study_rooms WHERE id = %s", (other_room,))
                    purge_audit_logs(other, record_keys=[("study_rooms", str(other_room))])
        finally:
            other.close()
    with database.transaction("test") as conn:
        assert conn.execute(
            "SELECT count(*) FROM study_rooms WHERE id = %s", (other_room,),
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT count(*) FROM audit_logs WHERE table_name = 'study_rooms' AND record_id = %s",
            (str(other_room),),
        ).fetchone()[0] == 0
