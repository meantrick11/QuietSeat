"""M8.2 A18 事务原子性与故障注入实验（真实 PostgreSQL 与预约创建链路）。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import psycopg
import pytest
from psycopg import conninfo

from app import database
from app.api.reservations import current_time
from app.main import create_app
from app.repositories import reservations as reservation_repository
from app.services import reservations as reservation_service
from audit_helpers import CLEANUP_REASON, FIXTURE_REASON, bind_system

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import concurrency_checks as concurrency_checks  # noqa: E402

TEST_PASSWORD = "M82-Test-Pass-1234"
SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2027, 1, 5)
BASE_NOW = datetime(DAY.year, DAY.month, DAY.day, 9, 0, tzinfo=SHANGHAI)
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
SEQUENCES = (
    "users_id_seq", "study_rooms_id_seq", "seats_id_seq", "room_closures_id_seq",
    "reservations_id_seq", "violations_id_seq", "audit_logs_id_seq", "sessions_id_seq",
)
EXPECTED_TRIGGERS = {
    "reservations_state_guard", "reservations_updated_at", "users_updated_at",
    "audit_users", "audit_study_rooms", "audit_seats", "audit_room_schedules",
    "audit_room_closures", "audit_reservations", "audit_violations",
}
FORMAL_VIEWS = {
    "v_reservation_details", "v_room_capacity", "v_user_study_stats", "v_daily_room_stats",
}
AUDIT_NEW_DATA_KEYS = {
    "user_id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
}
STUDENT_REASON = "学生创建预约"
DDL_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


class InjectedTransactionFailure(RuntimeError):
    """测试注入的主事务异常，仅用于验证事务原子性。"""


class FaultNotTriggered(RuntimeError):
    """注入点未命中却发生成功写入时的保护性异常，确保事务回滚。"""


class CleanupOwnershipError(RuntimeError):
    """关联记录归属无法证明或目标/事务状态不安全，禁止业务清理。"""


def validate_target_values(database_name, host, port) -> None:
    """复用 M8.1 纯函数：仅允许 127.0.0.1:5432/quietseat_test。"""
    concurrency_checks.validate_target(database_name, host, port)


def parse_target_config(url: str) -> dict:
    try:
        params = conninfo.conninfo_to_dict(url)
    except psycopg.Error:
        raise ValueError("连接串格式无效") from None
    database_name = params.get("dbname")
    host = params.get("host")
    raw_port = params.get("port")
    try:
        port = int(raw_port) if raw_port is not None else None
    except (TypeError, ValueError):
        raise ValueError("端口无效") from None
    try:
        validate_target_values(database_name, host, port)
    except ValueError:
        raise
    return {"database": database_name, "host": host, "port": port}


def strict_target_config() -> tuple:
    url = database.resolve_database_url("test")
    try:
        target = parse_target_config(url)
    except ValueError as exc:
        raise CleanupOwnershipError(f"严格目标配置不符合授权: {exc}") from None
    return url, target


def _assert_actual_target(conn) -> dict:
    row = conn.execute(
        "SELECT current_database(), host(inet_server_addr()), inet_server_port()"
    ).fetchone()
    try:
        validate_target_values(row[0], row[1], row[2])
    except ValueError as exc:
        raise CleanupOwnershipError(f"实际连接目标不符合授权: {exc}") from None
    return {"database": row[0], "host": row[1], "port": row[2]}


def _raw_connection(url: str, app_name: str):
    return psycopg.connect(url, connect_timeout=5, application_name=app_name[:63])


def assert_target_ready() -> dict:
    """首次写入与关键阶段前：严格校验配置目标并核对实际连接目标。"""
    url, target = strict_target_config()
    conn = _raw_connection(url, "m82-target-guard")
    try:
        actual = _assert_actual_target(conn)
        conn.rollback()
    finally:
        conn.close()
    assert actual == target
    return actual


def evaluate_cleanup_preconditions(state: dict) -> list:
    """纯函数：异常/未知状态下阻止业务清理。"""
    issues = []
    if state.get("preserve_cleanup"):
        issues.append("preserve_requested")
    if state.get("target_ok") is not True:
        issues.append("target_unverified")
    if state.get("unsettled_pids"):
        issues.append("transaction_unsettled")
    if state.get("ddl_ownership_unproven"):
        issues.append("ddl_ownership_unproven")
    return issues


def _at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=SHANGHAI)


def _instant(value) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return parsed.astimezone(timezone.utc)


def _hash_password(plain: str, salt: bytes) -> str:
    digest = hashlib.scrypt(plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def _evidence(kind: str, **details) -> None:
    print("M82_EVIDENCE " + json.dumps(
        {"kind": kind, **details}, ensure_ascii=False, sort_keys=True, default=str,
    ))


def _counts() -> dict:
    with database.transaction("test") as conn:
        return {
            table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }


def _sequences() -> dict:
    with database.transaction("test") as conn:
        return {
            name: conn.execute(f"SELECT last_value FROM {name}").fetchone()[0]
            for name in SEQUENCES
        }


def _trigger_names() -> set:
    with database.transaction("test") as conn:
        return {
            row[0] for row in conn.execute(
                "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
            ).fetchall()
        }


def _view_names() -> set:
    with database.transaction("test") as conn:
        return {
            row[0] for row in conn.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relkind = 'v'"
            ).fetchall()
        }


def _psql_env(url: str) -> dict:
    params = conninfo.conninfo_to_dict(url)
    env = os.environ.copy()
    for key, name in (("host", "PGHOST"), ("port", "PGPORT"), ("dbname", "PGDATABASE"), ("user", "PGUSER")):
        if params.get(key) is not None:
            env[name] = str(params[key])
    if params.get("password") is not None:
        env["PGPASSWORD"] = str(params["password"])
    return env


def _run_digest() -> dict:
    psql = shutil.which("psql")
    if not psql:
        raise RuntimeError("缺少 psql，无法只读执行 views_digest.sql")
    url, target = strict_target_config()
    env = _psql_env(url)
    target_proc = subprocess.run(
        [psql, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-tA", "-c",
         "SELECT current_database() || '|' || host(inet_server_addr()) || '|' || inet_server_port()"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=30,
    )
    if target_proc.returncode != 0:
        raise CleanupOwnershipError(f"psql 目标核验失败: {target_proc.stderr[:200]}")
    parts = target_proc.stdout.strip().split("|")
    try:
        if len(parts) != 3:
            raise ValueError("格式无效")
        validate_target_values(parts[0], parts[1], int(parts[2]))
    except ValueError as exc:
        raise CleanupOwnershipError(f"psql 实际目标不符合授权: {exc}") from None
    if (parts[0], parts[1], int(parts[2])) != (target["database"], target["host"], target["port"]):
        raise CleanupOwnershipError("psql 摘要连接目标与实验配置不一致")
    proc = subprocess.run(
        [psql, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f",
         str(ROOT / "database" / "tests" / "views_digest.sql")],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"views_digest.sql 失败: {proc.stderr[:200]}")
    return concurrency_checks.parse_digest(proc.stdout)


def _object_sections(parsed: dict) -> dict:
    return {
        name: value for name, value in parsed["stable"].items()
        if name.startswith("existing_") or name == "allowed_new_formal_views"
    }


def _create_scenario():
    assert_target_ready()
    suffix = uuid.uuid4().hex[:8]
    username = f"m82s{suffix}"
    schedule_keys = []
    fixture_audit_ids = []
    with database.transaction("test") as conn:
        bind_system(conn, FIXTURE_REASON)
        user_id = conn.execute(
            "INSERT INTO users (username, password_hash, real_name, role, status)"
            " VALUES (%s, %s, 'M82临时学生', 'STUDENT', 'ACTIVE') RETURNING id",
            (username, _hash_password(TEST_PASSWORD, secrets.token_bytes(16))),
        ).fetchone()[0]
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, %s, 1, 'M82事务实验临时房间') RETURNING id",
            (f"M82事务室-{suffix}", f"M82事务楼-{suffix}"),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, '08:00', '22:00')",
                (room_id, weekday),
            )
            schedule_keys.append(f"{room_id}:{weekday}")
        seat_ids = {}
        for number, position in (("A01", 0), ("A02", 1)):
            seat_ids[number] = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, %s, %s, 0) RETURNING id",
                (room_id, number, position),
            ).fetchone()[0]
        seat_texts = [str(value) for value in seat_ids.values()]
        fixture_audit_ids = [
            row[0] for row in conn.execute(
                "SELECT id FROM audit_logs WHERE operator_id IS NULL AND reason = %s AND ("
                " (table_name = 'study_rooms' AND record_id = %s)"
                " OR (table_name = 'seats' AND record_id = ANY(%s))"
                " OR (table_name = 'room_schedules' AND record_id = ANY(%s))"
                ") ORDER BY id",
                (FIXTURE_REASON, str(room_id), seat_texts, schedule_keys),
            ).fetchall()
        ]
        assert len(fixture_audit_ids) == 10, fixture_audit_ids
    owned = {
        "label": suffix,
        "usernames": [username],
        "user_ids": [user_id],
        "room_ids": [room_id],
        "seat_ids": [seat_ids["A01"], seat_ids["A02"]],
        "schedule_keys": schedule_keys,
        "closure_ids": [],
        "fixture_reservation_ids": [],
        "request_reservation_ids": [],
        "controlled_reservation_ids": [],
        "shared_seat_ids": [],
        "fixture_violation_ids": [],
        "fixture_audit_ids": fixture_audit_ids,
        "generated_audit_ids": [],
        "sessions_expected": 0,
    }
    return {
        "suffix": suffix,
        "username": username,
        "user_id": user_id,
        "room_id": room_id,
        "room_ids": [room_id],
        "seat_ids": seat_ids,
        "all_user_ids": [user_id],
        "owned": owned,
        "tracked_pids": [],
        "cleaned": False,
        "preserve_cleanup": False,
        "injected_ddl": [],
    }


def _track_pid(data: dict, pid) -> None:
    if isinstance(pid, int) and pid > 0 and pid not in data["tracked_pids"]:
        data["tracked_pids"].append(pid)


def _register_created(data: dict, reservation_id: int, audit_id=None) -> None:
    owned = data["owned"]
    if int(reservation_id) not in owned["request_reservation_ids"]:
        owned["request_reservation_ids"].append(int(reservation_id))
    if audit_id is not None and int(audit_id) not in owned["generated_audit_ids"]:
        owned["generated_audit_ids"].append(int(audit_id))


def _drop_injected_ddl(data: dict) -> None:
    """优先依靠事务回滚；如发现意外残留，必须证明对象归属后才精确删除。"""
    entries = list(data.get("injected_ddl", []))
    if not entries:
        return
    conn = _open_connection(f"m82-ddl-check-{data['owned']['label']}")
    try:
        bind_system(conn, CLEANUP_REASON)
        for kind, name, marker in entries:
            if not DDL_NAME.fullmatch(name):
                raise CleanupOwnershipError(f"非法临时对象名: {name}")
            if kind == "function":
                rows = conn.execute(
                    "SELECT p.prosrc FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
                    " WHERE n.nspname = 'public' AND p.proname = %s", (name,),
                ).fetchall()
                if not rows:
                    continue
                if len(rows) != 1 or marker not in rows[0][0] or "check_violation" not in rows[0][0].lower():
                    raise CleanupOwnershipError(f"测试函数残留归属无法证明: {name}")
                conn.execute(f"DROP FUNCTION {name}()")
            elif kind == "trigger":
                rows = conn.execute(
                    "SELECT c.relname, pg_get_triggerdef(t.oid), p.prosrc"
                    " FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
                    " JOIN pg_proc p ON p.oid = t.tgfoid"
                    " WHERE t.tgname = %s AND NOT t.tgisinternal", (name,),
                ).fetchall()
                if not rows:
                    continue
                if (
                    len(rows) != 1 or rows[0][0] != "audit_logs"
                    or name not in rows[0][1] or marker not in rows[0][2]
                ):
                    raise CleanupOwnershipError(f"测试触发器残留归属无法证明: {name}")
                conn.execute(f"DROP TRIGGER {name} ON audit_logs")
            else:
                raise CleanupOwnershipError(f"未知测试对象类型: {kind}")
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _unsettled_tracked_pids(data: dict, timeout: float = 5.0) -> list:
    pids = [pid for pid in data.get("tracked_pids", []) if isinstance(pid, int)]
    if not pids:
        return []
    deadline = time.time() + timeout
    while True:
        conn = _open_connection(f"m82-settle-{secrets.token_hex(3)}")
        try:
            unsettled = []
            for pid in pids:
                row = conn.execute(
                    "SELECT state FROM pg_stat_activity WHERE pid = %s AND datname = current_database()",
                    (pid,),
                ).fetchone()
                locks = conn.execute(
                    "SELECT count(*) FROM pg_locks WHERE pid = %s AND NOT granted", (pid,),
                ).fetchone()[0]
                if row is None and locks == 0:
                    continue
                if (
                    row is not None
                    and row[0] not in ("active", "idle in transaction", "idle in transaction (aborted)")
                    and locks == 0
                ):
                    continue
                unsettled.append(pid)
            conn.rollback()
        finally:
            conn.close()
        if not unsettled or time.time() >= deadline:
            return unsettled
        time.sleep(0.05)


def _cleanup_preconditions(data: dict) -> None:
    preserve = bool(data.get("preserve_cleanup"))
    target_ok = False
    try:
        assert_target_ready()
        target_ok = True
    except Exception:
        target_ok = False
    unsettled = _unsettled_tracked_pids(data) if target_ok else list(data.get("tracked_pids", []))
    state = {
        "preserve_cleanup": preserve,
        "target_ok": target_ok,
        "unsettled_pids": unsettled,
        "ddl_ownership_unproven": bool(data.get("ddl_ownership_unproven")),
    }
    issues = evaluate_cleanup_preconditions(state)
    if issues:
        data["preserve_cleanup"] = True
        _evidence(
            "cleanup_blocked", label=data["owned"]["label"],
            issues=issues, unsettled_pids=unsettled,
        )
        raise CleanupOwnershipError("清理前置条件不满足，保留现场: " + ",".join(issues))
    _drop_injected_ddl(data)


def _related_audit_rows(conn, owned: dict, owned_reservation_ids: list):
    return [
        row["id"] for row in _related_audit_records(conn, owned, owned_reservation_ids)
    ]


def _related_audit_records(conn, owned: dict, owned_reservation_ids: list):
    users = sorted(int(v) for v in owned["user_ids"])
    rooms = sorted(int(v) for v in owned["room_ids"])
    seat_ids = sorted(int(v) for v in owned["seat_ids"])
    schedule_keys = sorted(str(v) for v in owned["schedule_keys"])
    closure_ids = sorted(int(v) for v in owned["closure_ids"])
    violation_ids = sorted(int(v) for v in owned["fixture_violation_ids"])
    reservation_texts = [str(v) for v in owned_reservation_ids]
    clauses = []
    params = []
    if users:
        clauses.append("operator_id = ANY(%s)")
        params.append(users)
        clauses.append("(table_name = 'users' AND record_id = ANY(%s))")
        params.append([str(v) for v in users])
    if rooms:
        clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
        params.append([str(v) for v in rooms])
    if seat_ids:
        clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
        params.append([str(v) for v in seat_ids])
    if schedule_keys:
        clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
        params.append(schedule_keys)
    if closure_ids:
        clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
        params.append([str(v) for v in closure_ids])
    if reservation_texts:
        clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
        params.append(reservation_texts)
    if violation_ids:
        clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
        params.append([str(v) for v in violation_ids])
    if not clauses:
        return []
    return [
        {
            "id": row[0], "operator_id": row[1], "operation": row[2],
            "table_name": row[3], "record_id": row[4], "reason": row[5],
        }
        for row in conn.execute(
            "SELECT id, operator_id, operation, table_name, record_id, reason"
            " FROM audit_logs WHERE " + " OR ".join(clauses) + " ORDER BY id",
            tuple(params),
        ).fetchall()
    ]


def _cleanup(data: dict) -> None:
    """按精确归属核验并清理本次夹具；外部关联记录或未证明安全时回滚保留现场。"""
    if data.get("cleaned"):
        return
    _cleanup_preconditions(data)
    owned = data["owned"]
    label = owned["label"]
    users = sorted(int(v) for v in owned["user_ids"])
    rooms = sorted(int(v) for v in owned["room_ids"])
    seat_ids = sorted(int(v) for v in owned["seat_ids"])
    schedule_keys = sorted(str(v) for v in owned["schedule_keys"])
    closure_ids = sorted(int(v) for v in owned["closure_ids"])
    reservation_ids = sorted(set(
        int(v) for v in list(owned["fixture_reservation_ids"])
        + list(owned["request_reservation_ids"])
        + list(owned["controlled_reservation_ids"])
    ))
    violation_ids = sorted(int(v) for v in owned["fixture_violation_ids"])
    owned_audit_ids = sorted(set(
        int(v) for v in list(owned["fixture_audit_ids"]) + list(owned["generated_audit_ids"])
    ))
    sessions_expected = int(owned["sessions_expected"])
    conn = _open_connection(f"m82-clean-{label}")
    cleanup_ids = []
    all_audit_ids = []
    try:
        bind_system(conn, CLEANUP_REASON)
        conflicts = []

        def lock_exact(sql, ids, name):
            if not ids:
                return
            locked = [row[0] for row in conn.execute(sql, (ids,)).fetchall()]
            if locked != sorted(ids):
                conflicts.append(f"{name} missing {sorted(set(ids) - set(locked))}")

        lock_exact("SELECT id FROM users WHERE id = ANY(%s) ORDER BY id FOR UPDATE", users, "users")
        lock_exact("SELECT id FROM study_rooms WHERE id = ANY(%s) ORDER BY id FOR UPDATE", rooms, "rooms")
        lock_exact("SELECT id FROM seats WHERE id = ANY(%s) ORDER BY id FOR UPDATE", seat_ids, "seats")
        lock_exact(
            "SELECT id FROM reservations WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
            reservation_ids, "reservations",
        )
        if rooms:
            conn.execute(
                "SELECT room_id, weekday FROM room_schedules"
                " WHERE room_id = ANY(%s) ORDER BY room_id, weekday FOR UPDATE", (rooms,),
            )
            conn.execute(
                "SELECT id FROM room_closures WHERE room_id = ANY(%s) ORDER BY id FOR UPDATE",
                (rooms,),
            )
        if violation_ids:
            conn.execute(
                "SELECT id FROM violations WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (violation_ids,),
            )
        reservation_rows = [
            {"id": row[0], "user_id": row[1], "seat_id": row[2]}
            for row in conn.execute(
                "SELECT id, user_id, seat_id FROM reservations"
                " WHERE user_id = ANY(%s) OR seat_id = ANY(%s) ORDER BY id",
                (users, seat_ids),
            ).fetchall()
        ] if users or seat_ids else []
        violation_rows = [
            {"id": row[0], "reservation_id": row[1]}
            for row in conn.execute(
                "SELECT id, reservation_id FROM violations WHERE reservation_id = ANY(%s) ORDER BY id",
                (reservation_ids,),
            ).fetchall()
        ] if reservation_ids else []
        room_seats = [
            row[0] for row in conn.execute(
                "SELECT id FROM seats WHERE room_id = ANY(%s) ORDER BY id", (rooms,),
            ).fetchall()
        ] if rooms else []
        room_schedules = [
            f"{row[0]}:{row[1]}" for row in conn.execute(
                "SELECT room_id, weekday FROM room_schedules WHERE room_id = ANY(%s)"
                " ORDER BY room_id, weekday", (rooms,),
            ).fetchall()
        ] if rooms else []
        room_closures = [
            {"id": row[0], "room_id": row[1]} for row in conn.execute(
                "SELECT id, room_id FROM room_closures WHERE room_id = ANY(%s) ORDER BY id",
                (rooms,),
            ).fetchall()
        ] if rooms else []
        sessions_count = conn.execute(
            "SELECT count(*) FROM sessions WHERE user_id = ANY(%s)", (users,),
        ).fetchone()[0] if users else 0
        audit_rows = _related_audit_records(conn, owned, reservation_ids)
        observed = {
            "reservations": reservation_rows,
            "violations": violation_rows,
            "seats": room_seats,
            "schedules": room_schedules,
            "closures": room_closures,
            "sessions_count": sessions_count,
            "audits": [{"id": row["id"]} for row in audit_rows],
        }
        ownership = concurrency_checks.ownership_conflicts(owned, observed)
        conflicts.extend(ownership["conflicts"])
        fixture_audit_ids = set(int(v) for v in owned["fixture_audit_ids"])
        generated_audit_ids = set(int(v) for v in owned["generated_audit_ids"])
        room_texts = {str(v) for v in rooms}
        seat_texts = {str(v) for v in seat_ids}
        schedule_key_set = set(schedule_keys)
        reservation_texts = {str(v) for v in reservation_ids}
        for row in audit_rows:
            if row["id"] in fixture_audit_ids:
                key_ok = (
                    (row["table_name"] == "study_rooms" and row["record_id"] in room_texts)
                    or (row["table_name"] == "seats" and row["record_id"] in seat_texts)
                    or (row["table_name"] == "room_schedules" and row["record_id"] in schedule_key_set)
                )
                if not (
                    row["operator_id"] is None and row["operation"] == "INSERT"
                    and row["reason"] == FIXTURE_REASON and key_ok
                ):
                    conflicts.append(f"fixture audit {row['id']} field ownership mismatch")
            elif row["id"] in generated_audit_ids:
                if not (
                    row["operator_id"] in users and row["operation"] == "INSERT"
                    and row["table_name"] == "reservations"
                    and row["record_id"] in reservation_texts
                    and row["reason"] == STUDENT_REASON
                ):
                    conflicts.append(f"generated audit {row['id']} field ownership mismatch")
            else:
                conflicts.append(f"unregistered related audit {row['id']}")
        if conflicts:
            conn.rollback()
            data["preserve_cleanup"] = True
            data["last_cleanup_conflict"] = conflicts
            _evidence("cleanup_ownership_conflict", label=label, conflicts=conflicts)
            raise CleanupOwnershipError(
                "清理归属核验失败，回滚且保留现场: " + "; ".join(conflicts[:10])
            )
        deleted = {}
        deleted["sessions_users"] = conn.execute(
            "DELETE FROM sessions WHERE user_id = ANY(%s)", (users,),
        ).rowcount if users else 0
        deleted["violations"] = conn.execute(
            "DELETE FROM violations WHERE id = ANY(%s)", (violation_ids,),
        ).rowcount if violation_ids else 0
        deleted["reservations"] = conn.execute(
            "DELETE FROM reservations WHERE id = ANY(%s)", (reservation_ids,),
        ).rowcount if reservation_ids else 0
        deleted["room_closures"] = conn.execute(
            "DELETE FROM room_closures WHERE id = ANY(%s)", (closure_ids,),
        ).rowcount if closure_ids else 0
        deleted["room_schedules"] = conn.execute(
            "DELETE FROM room_schedules WHERE room_id = ANY(%s)", (rooms,),
        ).rowcount if rooms else 0
        deleted["seats"] = conn.execute(
            "DELETE FROM seats WHERE id = ANY(%s)", (seat_ids,),
        ).rowcount if seat_ids else 0
        deleted["study_rooms"] = conn.execute(
            "DELETE FROM study_rooms WHERE id = ANY(%s)", (rooms,),
        ).rowcount if rooms else 0
        expected_deleted = {
            "sessions_users": sessions_expected,
            "violations": len(violation_ids),
            "reservations": len(reservation_ids),
            "room_closures": len(closure_ids),
            "room_schedules": len(schedule_keys),
            "seats": len(seat_ids),
            "study_rooms": len(rooms),
        }
        mismatches = [
            f"deleted {key} {deleted[key]} != {value}"
            for key, value in expected_deleted.items() if deleted[key] != value
        ]
        expected_cleanup_audits = (
            len(reservation_ids) + len(violation_ids) + len(closure_ids)
            + len(schedule_keys) + len(seat_ids) + len(rooms)
        )
        cleanup_clauses = []
        cleanup_params = []
        if rooms:
            cleanup_clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
            cleanup_params.append([str(v) for v in rooms])
        if seat_ids:
            cleanup_clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
            cleanup_params.append([str(v) for v in seat_ids])
        if schedule_keys:
            cleanup_clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
            cleanup_params.append(schedule_keys)
        if closure_ids:
            cleanup_clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
            cleanup_params.append([str(v) for v in closure_ids])
        if reservation_ids:
            cleanup_clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
            cleanup_params.append([str(v) for v in reservation_ids])
        if violation_ids:
            cleanup_clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
            cleanup_params.append([str(v) for v in violation_ids])
        cleanup_rows = conn.execute(
            "SELECT id, operation FROM audit_logs"
            " WHERE reason = %s AND operator_id IS NULL AND ("
            + " OR ".join(cleanup_clauses) + ") ORDER BY id",
            tuple([CLEANUP_REASON] + cleanup_params),
        ).fetchall() if cleanup_clauses else []
        cleanup_ids = [row[0] for row in cleanup_rows]
        if len(cleanup_ids) != expected_cleanup_audits or any(row[1] != "DELETE" for row in cleanup_rows):
            mismatches.append(f"cleanup audit count/op {len(cleanup_ids)} != {expected_cleanup_audits}")
        all_audit_ids = sorted(set(owned_audit_ids) | set(cleanup_ids))
        if all_audit_ids:
            audit_deleted = conn.execute(
                "DELETE FROM audit_logs WHERE id = ANY(%s)", (all_audit_ids,),
            ).rowcount
            if audit_deleted != len(all_audit_ids):
                mismatches.append(f"audit delete {audit_deleted} != {len(all_audit_ids)}")
        if users:
            conn.execute("DELETE FROM users WHERE id = ANY(%s)", (users,))
        residual_objects = {
            "users": conn.execute(
                "SELECT count(*) FROM users WHERE id = ANY(%s)", (users,),
            ).fetchone()[0] if users else 0,
            "study_rooms": conn.execute(
                "SELECT count(*) FROM study_rooms WHERE id = ANY(%s)", (rooms,),
            ).fetchone()[0] if rooms else 0,
            "seats": conn.execute(
                "SELECT count(*) FROM seats WHERE id = ANY(%s)", (seat_ids,),
            ).fetchone()[0] if seat_ids else 0,
            "reservations": conn.execute(
                "SELECT count(*) FROM reservations WHERE id = ANY(%s)", (reservation_ids,),
            ).fetchone()[0] if reservation_ids else 0,
        }
        residual_audits = _related_audit_rows(conn, owned, reservation_ids)
        if mismatches or residual_audits or any(residual_objects.values()):
            conn.rollback()
            data["preserve_cleanup"] = True
            data["last_cleanup_conflict"] = mismatches
            raise CleanupOwnershipError(
                "清理后残留或计数不一致，回滚且保留现场: "
                + "; ".join(mismatches + [f"audits={len(residual_audits)} objects={residual_objects}"])
            )
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    verify = _open_oracle(f"m82-cleancheck-{label}", repeatable=False)
    try:
        verify_residual = verify.execute(
            "SELECT count(*) FROM reservations WHERE id = ANY(%s)", (reservation_ids,),
        ).fetchone()[0] if reservation_ids else 0
        verify_audit = verify.execute(
            "SELECT count(*) FROM audit_logs WHERE id = ANY(%s)", (all_audit_ids,),
        ).fetchone()[0] if all_audit_ids else 0
        verify_related = len(_related_audit_rows(verify, owned, reservation_ids))
        verify.rollback()
    finally:
        verify.close()
    assert verify_residual == 0 and verify_audit == 0 and verify_related == 0
    data["cleaned"] = True
    _evidence(
        "fixture_cleanup", label=label, deleted=deleted,
        cleanup_audits=len(cleanup_ids), residual=0, audit_residual=0,
    )


@pytest.fixture
def scenario():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("真实数据库用例需要临时环境变量 TEST_DATABASE_URL 与 PGPASSWORD，未提供时不跳过")
    assert_target_ready()
    before_counts = _counts()
    before_sequences = _sequences()
    before_triggers = _trigger_names()
    before_views = _view_names()
    before_digest = _run_digest()
    data = _create_scenario()
    data["baseline_objects"] = _object_sections(before_digest)
    data["baseline_digest"] = before_digest
    try:
        yield data
    finally:
        _cleanup(data)
        after_counts = _counts()
        after_sequences = _sequences()
        after_triggers = _trigger_names()
        after_views = _view_names()
        after_digest = _run_digest()
        assert after_counts == before_counts, (after_counts, before_counts)
        assert all(after_sequences[name] >= before_sequences[name] for name in SEQUENCES)
        assert before_triggers == EXPECTED_TRIGGERS and after_triggers == EXPECTED_TRIGGERS
        assert before_views == FORMAL_VIEWS and after_views == FORMAL_VIEWS
        digest_cmp = concurrency_checks.compare_digest(before_digest, after_digest)
        assert digest_cmp["stable_match"], digest_cmp["mismatched_sections"]
        assert digest_cmp["sequences_not_reset"], digest_cmp["sequence_resets"]
        _evidence(
            "cleanup", fixture=data["suffix"], stable_match=digest_cmp["stable_match"],
            sequences_not_reset=digest_cmp["sequences_not_reset"],
            counts_match=after_counts == before_counts,
            triggers=len(after_triggers), views=len(after_views),
        )


def _make_app(clock):
    app_instance = create_app()
    app_instance.state.db_profile = "test"
    app_instance.dependency_overrides[current_time] = lambda: clock["now"]
    return app_instance


def _client(app_instance):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_instance, raise_app_exceptions=False),
        base_url="http://127.0.0.1",
    )


async def _login(client, username: str, data=None) -> None:
    response = await client.post("/api/auth/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200, response.text
    if data is not None:
        data["owned"]["sessions_expected"] += 1


def _open_connection(app_name: str):
    url, _ = strict_target_config()
    conn = _raw_connection(url, app_name)
    try:
        _assert_actual_target(conn)
        conn.rollback()
    except BaseException:
        conn.close()
        raise
    return conn


def _open_oracle(app_name: str, *, repeatable: bool = True):
    conn = _open_connection(app_name)
    if repeatable:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    return conn


def _assert_audit_fields(audit_row, user_id: int, seat_id: int, start, end) -> None:
    (audit_id, operator_id, operation, table_name, record_id,
     old_data, new_data, reason) = audit_row
    assert operator_id == user_id
    assert operation == "INSERT" and table_name == "reservations"
    assert old_data is None
    assert reason == STUDENT_REASON
    assert isinstance(new_data, dict) and set(new_data) == AUDIT_NEW_DATA_KEYS
    assert new_data["user_id"] == user_id and new_data["seat_id"] == seat_id
    assert new_data["status"] == "BOOKED"
    assert _instant(new_data["start_time"]) == _instant(start)
    assert _instant(new_data["end_time"]) == _instant(end)
    for field in ("check_in_time", "check_out_time", "cancelled_at", "cancel_reason"):
        assert new_data[field] is None


def _verify_single_reservation_and_audit(conn, scenario: dict, start, end, *, expected_id=None) -> dict:
    user_id = scenario["user_id"]
    seat_id = scenario["seat_ids"]["A01"]
    rows = conn.execute(
        "SELECT id, user_id, seat_id, start_time, end_time, status FROM reservations"
        " WHERE user_id = %s AND seat_id = %s AND start_time = %s AND end_time = %s"
        " ORDER BY id",
        (user_id, seat_id, start, end),
    ).fetchall()
    assert len(rows) == 1, rows
    row = rows[0]
    if expected_id is not None:
        assert row[0] == expected_id
    assert row[1] == user_id and row[2] == seat_id
    assert row[3] == start and row[4] == end and row[5] == "BOOKED"
    audits = conn.execute(
        "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
        " FROM audit_logs WHERE table_name = 'reservations' AND record_id = %s ORDER BY id",
        (str(row[0]),),
    ).fetchall()
    assert len(audits) == 1, audits
    _assert_audit_fields(audits[0], user_id, seat_id, start, end)
    return {"reservation_id": row[0], "audit_id": audits[0][0]}


def _zero_scope_facts(conn, scenario: dict, start, end, *, expected_sessions=0) -> dict:
    user_id = scenario["user_id"]
    seat_ids = list(scenario["seat_ids"].values())
    reservation_rows = conn.execute(
        "SELECT id FROM reservations WHERE user_id = %s OR seat_id = ANY(%s)",
        (user_id, seat_ids),
    ).fetchall()
    exact_scope = conn.execute(
        "SELECT count(*) FROM reservations"
        " WHERE user_id = %s AND seat_id = %s AND start_time = %s AND end_time = %s",
        (user_id, scenario["seat_ids"]["A01"], start, end),
    ).fetchone()[0]
    audit_rows = conn.execute(
        "SELECT id FROM audit_logs WHERE operator_id = %s", (user_id,),
    ).fetchall()
    violations = conn.execute(
        "SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id"
        " WHERE r.user_id = %s OR r.seat_id = ANY(%s)", (user_id, seat_ids),
    ).fetchone()[0]
    user_state = conn.execute(
        "SELECT status, restricted_until FROM users WHERE id = %s", (user_id,),
    ).fetchone()
    sessions = conn.execute(
        "SELECT count(*) FROM sessions WHERE user_id = %s", (user_id,),
    ).fetchone()[0]
    return {
        "oracle_pid": conn.execute("SELECT pg_backend_pid()").fetchone()[0],
        "oracle_isolation": conn.execute("SHOW transaction_isolation").fetchone()[0],
        "reservation_count": len(reservation_rows),
        "exact_scope_count": exact_scope,
        "audit_count": len(audit_rows),
        "violations": violations,
        "user_state_ok": user_state == ("ACTIVE", None),
        "sessions": sessions,
        "sessions_ok": sessions == expected_sessions,
    }


def _assert_pid_settled(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        conn = _open_connection(f"m82-settle-{secrets.token_hex(3)}")
        try:
            row = conn.execute(
                "SELECT state FROM pg_stat_activity WHERE pid = %s AND datname = current_database()",
                (pid,),
            ).fetchone()
            locks = conn.execute(
                "SELECT count(*) FROM pg_locks WHERE pid = %s AND NOT granted", (pid,),
            ).fetchone()[0]
            conn.rollback()
        finally:
            conn.close()
        if row is None and locks == 0:
            return True
        if row is not None and row[0] not in ("active", "idle in transaction", "idle in transaction (aborted)") and locks == 0:
            return True
        time.sleep(0.05)
    return False


def evaluate_atomicity_observation(observation: dict, expected: dict) -> list:
    """纯函数判定：拒绝预约/审计残留、未命中、异常吞掉、错误对账、旧快照与 DDL 残留等。"""
    issues = []
    if observation.get("oracle_same_connection"):
        issues.append("same_connection_oracle")
    if observation.get("oracle_snapshot_reused"):
        issues.append("reused_old_snapshot")
    if expected.get("require_fault_hit"):
        if observation.get("fault_hit") is not True:
            issues.append("fault_not_hit")
        if observation.get("unexpected_success"):
            issues.append("injection_not_hit_unexpected_commit")
    if observation.get("error_swallowed"):
        issues.append("error_swallowed")
    behavior = expected.get("exception_behavior")
    if behavior == "propagated":
        if observation.get("exception_propagated") is not True:
            issues.append("exception_not_propagated")
    if behavior == "converted_validation":
        if observation.get("service_error_type") != "ReservationValidationError":
            issues.append("wrong_service_error")
        if (
            observation.get("service_error_status") != 422
            or observation.get("service_error_code") != "INVALID_RESERVATION"
        ):
            issues.append("wrong_service_error_contract")
        if observation.get("service_error_leaks_marker"):
            issues.append("service_error_leak")
    api_status = expected.get("api_status")
    if api_status is not None:
        if observation.get("api_status") != api_status:
            issues.append("api_status_mismatch")
        if api_status == 500 and observation.get("api_returns_success"):
            issues.append("api_returned_success")
        if api_status == 422:
            if observation.get("api_code") != "INVALID_RESERVATION":
                issues.append("api_code_mismatch")
            if observation.get("api_leaks_internal"):
                issues.append("api_leak")
    if expected.get("require_t04_hit"):
        if observation.get("t04_sqlstate") != "23514":
            issues.append("t04_sqlstate_mismatch")
        if observation.get("t04_marker_hit") is not True:
            issues.append("t04_non_target_or_marker_mismatch")
    if observation.get("reservation_count") != expected.get("reservation_count", 0):
        issues.append("reservation_residue_or_missing")
    if observation.get("audit_count") != expected.get("audit_count", 0):
        issues.append("audit_residue_or_missing")
    if observation.get("audit_fields_ok") is False:
        issues.append("audit_fields_mismatch")
    if observation.get("sequence_reset"):
        issues.append("sequence_reset_not_allowed")
    if observation.get("auth_session_preserved") is False:
        issues.append("auth_session_lost")
    if observation.get("expiry_or_other_side_effects"):
        issues.append("boundary_side_effect")
    if observation.get("test_ddl_objects_present"):
        issues.append("test_ddl_residue")
    if observation.get("formal_inventory_ok") is False:
        issues.append("formal_inventory_changed")
    return issues


def test_atomicity_oracle_error_candidates_controlled():
    """受控输入证明判定器拒绝全部错误候选且正例通过（不连接数据库）。"""
    valid = {
        "fault_hit": True,
        "exception_propagated": True,
        "error_swallowed": False,
        "service_error_type": "ReservationValidationError",
        "service_error_status": 422,
        "service_error_code": "INVALID_RESERVATION",
        "service_error_leaks_marker": False,
        "api_status": 422,
        "api_code": "INVALID_RESERVATION",
        "api_leaks_internal": False,
        "api_returns_success": False,
        "t04_sqlstate": "23514",
        "t04_marker_hit": True,
        "reservation_count": 0,
        "audit_count": 0,
        "audit_fields_ok": True,
        "oracle_same_connection": False,
        "oracle_snapshot_reused": False,
        "sequence_advanced": True,
        "sequence_reset": False,
        "auth_session_preserved": True,
        "expiry_or_other_side_effects": False,
        "test_ddl_objects_present": False,
        "formal_inventory_ok": True,
    }
    expected_t04 = {
        "require_fault_hit": True, "exception_behavior": "converted_validation",
        "api_status": 422, "require_t04_hit": True,
        "reservation_count": 0, "audit_count": 0,
    }
    assert evaluate_atomicity_observation(valid, expected_t04) == []

    def mutated(**changes):
        item = dict(valid)
        item.update(changes)
        return evaluate_atomicity_observation(item, expected_t04)

    assert "reservation_residue_or_missing" in mutated(reservation_count=1)
    assert "audit_residue_or_missing" in mutated(audit_count=1)
    assert "fault_not_hit" in mutated(fault_hit=False)
    assert "injection_not_hit_unexpected_commit" in mutated(unexpected_success=True)
    assert "error_swallowed" in mutated(error_swallowed=True, exception_propagated=False)
    assert "wrong_service_error" in mutated(service_error_type="CheckViolation")
    assert "wrong_service_error_contract" in mutated(service_error_code="DAILY_QUOTA_EXCEEDED")
    assert "service_error_leak" in mutated(service_error_leaks_marker=True)
    assert "api_status_mismatch" in mutated(api_status=500)
    assert "api_code_mismatch" in mutated(api_code="FACILITY_CONFLICT")
    assert "api_leak" in mutated(api_leaks_internal=True)
    assert "t04_non_target_or_marker_mismatch" in mutated(t04_marker_hit=False)
    assert "t04_sqlstate_mismatch" in mutated(t04_sqlstate="23000")
    assert "same_connection_oracle" in mutated(oracle_same_connection=True)
    assert "reused_old_snapshot" in mutated(oracle_snapshot_reused=True)
    assert "audit_fields_mismatch" in mutated(audit_fields_ok=False)
    assert "sequence_reset_not_allowed" in mutated(sequence_reset=True)
    assert "auth_session_lost" in mutated(auth_session_preserved=False)
    assert "boundary_side_effect" in mutated(expiry_or_other_side_effects=True)
    assert "test_ddl_residue" in mutated(test_ddl_objects_present=True)
    assert "formal_inventory_changed" in mutated(formal_inventory_ok=False)
    # 序列前进本身允许：sequence_advanced=True 且 sequence_reset=False 不产生问题。
    assert evaluate_atomicity_observation(dict(valid, sequence_advanced=True), expected_t04) == []


def test_a18_t01_normal_reservation_commit_visible_to_new_connection(scenario):
    start = _at(DAY, 10)
    end = _at(DAY, 11)
    clock = {"now": BASE_NOW}

    async def run():
        app_instance = _make_app(clock)
        client = _client(app_instance)
        try:
            await _login(client, scenario["username"], scenario)
            response = await client.post("/api/reservations", json={
                "seat_id": scenario["seat_ids"]["A01"],
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
            })
            assert response.status_code == 201, response.text
            body = response.json()
            assert body["status"] == "BOOKED"
            assert body["seat_id"] == scenario["seat_ids"]["A01"]
            assert "user_id" not in body
            _register_created(scenario, body["id"])
            _register_created_from_db(scenario, body["id"])
        finally:
            await client.aclose()
        oracle = _open_oracle(f"m82-t01-{scenario['suffix']}")
        try:
            verified = _verify_single_reservation_and_audit(
                oracle, scenario, start, end, expected_id=body["id"],
            )
            _register_created(scenario, verified["reservation_id"], verified["audit_id"])
            facts = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
        finally:
            oracle.rollback()
            oracle.close()
        assert facts["violations"] == 0 and facts["user_state_ok"]
        assert facts["sessions"] == 1
        assert facts["reservation_count"] == 1 and facts["audit_count"] == 1
        _evidence(
            "T01", oracle_pid=facts["oracle_pid"], isolation=facts["oracle_isolation"],
            reservation_id=verified["reservation_id"], audit_id=verified["audit_id"],
            reservation_count=1, audit_count=1, sessions=facts["sessions"],
        )

    asyncio.run(run())


def test_a18_t02_pre_insert_failure_and_recovery(scenario, monkeypatch):
    start = _at(DAY, 10)
    end = _at(DAY, 11)
    clock = {"now": BASE_NOW}
    token = f"M82-T02-{scenario['suffix']}"
    capture = {}

    def wrapper_factory(orig):
        def wrapper(conn, *args, **kwargs):
            capture["hits"] = capture.get("hits", 0) + 1
            capture["backend_pid"] = conn.info.backend_pid
            capture["stage"] = "before_insert"
            capture["token"] = token
            _track_pid(scenario, conn.info.backend_pid)
            raise InjectedTransactionFailure(token)
        return wrapper

    async def run():
        app_instance = _make_app(clock)
        client = _client(app_instance)
        try:
            await _login(client, scenario["username"], scenario)
            # 服务层：原始异常类型原样传播，不被转换或吞掉。
            capture.clear()
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation),
                )
                with pytest.raises(InjectedTransactionFailure) as info:
                    reservation_service.create_reservation(
                        scenario["user_id"], scenario["seat_ids"]["A01"], start, end,
                        now=BASE_NOW, profile="test",
                    )
            assert token in str(info.value)
            assert capture["hits"] == 1 and capture["stage"] == "before_insert"
            service_pid = capture["backend_pid"]
            oracle = _open_oracle(f"m82-t02-after-service-{scenario['suffix']}")
            try:
                zero = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero["reservation_count"] == 0 and zero["exact_scope_count"] == 0
            assert zero["audit_count"] == 0 and zero["violations"] == 0
            assert zero["user_state_ok"] and zero["sessions_ok"]
            assert _assert_pid_settled(service_pid)
            _evidence(
                "T02_service", hit=capture["hits"], service_pid=service_pid,
                exception=type(info.value).__name__, token_matched=True,
                oracle_pid=zero["oracle_pid"], reservation_count=0, audit_count=0,
                sessions=zero["sessions"],
            )
            # ASGI/HTTP 层：raise_app_exceptions=False 仅证明进程内响应层（非真实 TCP）。
            capture.clear()
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation),
                )
                response = await client.post("/api/reservations", json={
                    "seat_id": scenario["seat_ids"]["A01"],
                    "start_time": start.isoformat(),
                    "end_time": end.isoformat(),
                })
            assert response.status_code == 500
            assert token not in response.text and "Traceback" not in response.text
            assert capture["hits"] == 1 and capture["stage"] == "before_insert"
            api_pid = capture["backend_pid"]
            oracle = _open_oracle(f"m82-t02-after-api-{scenario['suffix']}")
            try:
                zero_api = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero_api["reservation_count"] == 0 and zero_api["audit_count"] == 0
            assert zero_api["sessions_ok"] and zero_api["user_state_ok"]
            assert _assert_pid_settled(api_pid)
            _evidence(
                "T02_api", app="ASGI in-process(not TCP)", raise_app_exceptions=False,
                http_status=500, hit=capture["hits"], api_pid=api_pid,
                oracle_pid=zero_api["oracle_pid"], reservation_count=0, audit_count=0,
            )
            # T05：同用户同座同段通过正常入口恢复成功。
            retry = await client.post("/api/reservations", json={
                "seat_id": scenario["seat_ids"]["A01"],
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
            })
            assert retry.status_code == 201, retry.text
            retry_id = retry.json()["id"]
            _register_created(scenario, retry_id)
            _register_created_from_db(scenario, retry_id)
        finally:
            await client.aclose()
        oracle = _open_oracle(f"m82-t02-recovery-{scenario['suffix']}")
        try:
            verified = _verify_single_reservation_and_audit(
                oracle, scenario, start, end, expected_id=retry_id,
            )
            _register_created(scenario, verified["reservation_id"], verified["audit_id"])
            facts = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
        finally:
            oracle.rollback()
            oracle.close()
        observation = {
            "fault_hit": True, "exception_propagated": True, "error_swallowed": False,
            "reservation_count": 0, "audit_count": 0, "audit_fields_ok": True,
            "oracle_same_connection": False, "oracle_snapshot_reused": False,
            "sequence_advanced": True, "sequence_reset": False,
            "auth_session_preserved": zero["sessions_ok"] and zero_api["sessions_ok"],
            "expiry_or_other_side_effects": zero["violations"] != 0 or not zero["user_state_ok"],
        }
        assert evaluate_atomicity_observation(
            observation, {"require_fault_hit": True, "exception_behavior": "propagated",
                          "reservation_count": 0, "audit_count": 0},
        ) == []
        assert facts["reservation_count"] == 1 and facts["audit_count"] == 1
        _evidence(
            "T05_t02", reservation_id=verified["reservation_id"], audit_id=verified["audit_id"],
            reservation_count=1, audit_count=1, oracle_pid=facts["oracle_pid"],
        )

    asyncio.run(run())


def test_a18_t03_post_insert_pre_commit_failure_and_recovery(scenario, monkeypatch):
    start = _at(DAY, 10)
    end = _at(DAY, 11)
    clock = {"now": BASE_NOW}
    sequence = {"index": 0}
    recorded = []

    def sequence_value(name="reservations_id_seq") -> int:
        conn = _open_connection(f"m82-seq-{secrets.token_hex(3)}")
        try:
            value = conn.execute(f"SELECT last_value FROM {name}").fetchone()[0]
            conn.rollback()
            return value
        finally:
            conn.close()

    def wrapper_factory(orig, label):
        def wrapper(conn, *args, **kwargs):
            sequence["index"] += 1
            token = f"M82-T03-{label}-{scenario['suffix']}-{sequence['index']}"
            main_pid = conn.info.backend_pid
            _track_pid(scenario, main_pid)
            main_isolation = conn.execute("SHOW transaction_isolation").fetchone()[0]
            status_before = conn.info.transaction_status.name
            result = orig(conn, *args, **kwargs)
            reservation_id = result["id"]
            row = conn.execute(
                "SELECT id, user_id, seat_id, start_time, end_time, status FROM reservations"
                " WHERE id = %s", (reservation_id,),
            ).fetchone()
            audits = conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
                " FROM audit_logs WHERE table_name = 'reservations' AND record_id = %s ORDER BY id",
                (str(reservation_id),),
            ).fetchall()
            assert row is not None, "主事务内未见证预约行"
            assert row[0] == reservation_id and row[5] == "BOOKED"
            assert len(audits) == 1, "主事务内未见证唯一创建审计"
            _assert_audit_fields(audits[0], scenario["user_id"], scenario["seat_ids"]["A01"], start, end)
            assert conn.info.transaction_status.name == "INTRANS"
            observer = _open_connection(f"m82-t03-observer-{scenario['suffix']}-{sequence['index']}")
            try:
                observer_pid = observer.execute("SELECT pg_backend_pid()").fetchone()[0]
                observer_isolation = observer.execute("SHOW transaction_isolation").fetchone()[0]
                visible_res = observer.execute(
                    "SELECT count(*) FROM reservations WHERE id = %s", (reservation_id,),
                ).fetchone()[0]
                visible_audit = observer.execute(
                    "SELECT count(*) FROM audit_logs"
                    " WHERE table_name = 'reservations' AND record_id = %s",
                    (str(reservation_id),),
                ).fetchone()[0]
                visible_scope = observer.execute(
                    "SELECT count(*) FROM reservations"
                    " WHERE user_id = %s AND seat_id = %s AND start_time = %s AND end_time = %s",
                    (scenario["user_id"], scenario["seat_ids"]["A01"], start, end),
                ).fetchone()[0]
                observer.rollback()
            finally:
                observer.close()
            assert observer_pid != main_pid
            assert visible_res == 0 and visible_audit == 0 and visible_scope == 0
            recorded.append({
                "label": label, "token": token,
                "main_pid": main_pid, "main_isolation": main_isolation,
                "status_before_insert": status_before,
                "reservation_id_in_tx": reservation_id,
                "audit_id_in_tx": audits[0][0],
                "observer_pid": observer_pid, "observer_isolation": observer_isolation,
                "observer_visible_reservation": visible_res,
                "observer_visible_audit": visible_audit,
                "observer_visible_scope": visible_scope,
                "in_tx_reservation_fields_ok": True,
                "in_tx_audit_fields_ok": True,
            })
            raise InjectedTransactionFailure(token)
        return wrapper

    async def run():
        app_instance = _make_app(clock)
        client = _client(app_instance)
        try:
            await _login(client, scenario["username"], scenario)
            # 服务层路径：原异常类型传播。
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation, "service"),
                )
                seq_before = sequence_value()
                with pytest.raises(InjectedTransactionFailure) as info:
                    reservation_service.create_reservation(
                        scenario["user_id"], scenario["seat_ids"]["A01"], start, end,
                        now=BASE_NOW, profile="test",
                    )
                seq_after = sequence_value()
            assert "M82-T03-service" in str(info.value)
            assert seq_after >= seq_before, (seq_before, seq_after)
            entry = recorded[-1]
            assert entry["main_isolation"] == "read committed"
            assert entry["observer_isolation"] == "read committed"
            assert entry["status_before_insert"] == "INTRANS"
            oracle = _open_oracle(f"m82-t03-after-service-{scenario['suffix']}")
            try:
                zero = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero["oracle_pid"] != entry["main_pid"]
            assert zero["reservation_count"] == 0 and zero["exact_scope_count"] == 0
            assert zero["audit_count"] == 0 and zero["violations"] == 0
            assert zero["user_state_ok"] and zero["sessions_ok"]
            assert _assert_pid_settled(entry["main_pid"])
            _evidence(
                "T03_service", token=entry["token"], main_pid=entry["main_pid"],
                main_isolation=entry["main_isolation"],
                transaction_status_before_insert=entry["status_before_insert"],
                in_tx_reservation_id=entry["reservation_id_in_tx"],
                in_tx_audit_id=entry["audit_id_in_tx"],
                observer_pid=entry["observer_pid"],
                observer_isolation=entry["observer_isolation"],
                observer_visible={"reservation": 0, "audit": 0, "scope": 0},
                fresh_oracle_pid=zero["oracle_pid"], fresh_oracle_isolation=zero["oracle_isolation"],
                fresh_reservation_count=0, fresh_audit_count=0,
                sequence_before=seq_before, sequence_after=seq_after,
                exception=type(info.value).__name__,
            )
            # ASGI/HTTP 层：raise_app_exceptions=False 仅证明进程内响应层（非真实 TCP）。
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation, "api"),
                )
                response = await client.post("/api/reservations", json={
                    "seat_id": scenario["seat_ids"]["A01"],
                    "start_time": start.isoformat(),
                    "end_time": end.isoformat(),
                })
            assert response.status_code == 500
            assert "M82-T03-api" not in response.text and "Traceback" not in response.text
            api_entry = recorded[-1]
            oracle = _open_oracle(f"m82-t03-after-api-{scenario['suffix']}")
            try:
                zero_api = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero_api["reservation_count"] == 0 and zero_api["audit_count"] == 0
            assert zero_api["sessions_ok"] and zero_api["user_state_ok"]
            assert _assert_pid_settled(api_entry["main_pid"])
            _evidence(
                "T03_api", app="ASGI in-process(not TCP)", raise_app_exceptions=False,
                http_status=500, token=api_entry["token"],
                main_pid=api_entry["main_pid"], observer_pid=api_entry["observer_pid"],
                fresh_oracle_pid=zero_api["oracle_pid"],
                fresh_reservation_count=0, fresh_audit_count=0,
            )
            # T05：同用户同座同段正常入口重订。
            retry = await client.post("/api/reservations", json={
                "seat_id": scenario["seat_ids"]["A01"],
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
            })
            assert retry.status_code == 201, retry.text
            retry_id = retry.json()["id"]
            _register_created(scenario, retry_id)
            _register_created_from_db(scenario, retry_id)
        finally:
            await client.aclose()
        oracle = _open_oracle(f"m82-t03-recovery-{scenario['suffix']}")
        try:
            verified = _verify_single_reservation_and_audit(
                oracle, scenario, start, end, expected_id=retry_id,
            )
            _register_created(scenario, verified["reservation_id"], verified["audit_id"])
            facts = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
        finally:
            oracle.rollback()
            oracle.close()
        assert facts["reservation_count"] == 1 and facts["audit_count"] == 1
        observation = {
            "fault_hit": True, "exception_propagated": True, "error_swallowed": False,
            "reservation_count": 0, "audit_count": 0, "audit_fields_ok": True,
            "oracle_same_connection": False, "oracle_snapshot_reused": False,
            "sequence_advanced": seq_after >= seq_before, "sequence_reset": seq_after < seq_before,
            "auth_session_preserved": zero["sessions_ok"] and zero_api["sessions_ok"],
            "expiry_or_other_side_effects": zero["violations"] != 0 or not zero["user_state_ok"],
        }
        assert evaluate_atomicity_observation(
            observation, {"require_fault_hit": True, "exception_behavior": "propagated",
                          "reservation_count": 0, "audit_count": 0},
        ) == []
        _evidence(
            "T05_t03", reservation_id=verified["reservation_id"], audit_id=verified["audit_id"],
            reservation_count=1, audit_count=1, oracle_pid=facts["oracle_pid"],
        )

    asyncio.run(run())


def test_a18_t04_audit_trigger_failure_same_tx_ddl_and_recovery(scenario, monkeypatch):
    start = _at(DAY, 10)
    end = _at(DAY, 11)
    clock = {"now": BASE_NOW}
    calls = {"count": 0}

    def wrapper_factory(orig):
        def wrapper(conn, *args, **kwargs):
            calls["count"] += 1
            token = f"{scenario['suffix']}{calls['count']}"
            function_name = f"m82_fault_fn_{token}"
            trigger_name = f"m82_fault_trg_{token}"
            marker = f"M82-FAULT-{token}"
            capture = {}
            assert DDL_NAME.fullmatch(function_name) and DDL_NAME.fullmatch(trigger_name)
            database_name, host, port = conn.execute(
                "SELECT current_database(), host(inet_server_addr()), inet_server_port()"
            ).fetchone()
            validate_target_values(database_name, host, port)
            _track_pid(scenario, conn.info.backend_pid)
            assert conn.execute(
                "SELECT count(*) FROM pg_proc WHERE proname = %s", (function_name,),
            ).fetchone()[0] == 0, "测试函数名已存在，禁止覆盖"
            assert conn.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgname = %s", (trigger_name,),
            ).fetchone()[0] == 0, "测试触发器名已存在，禁止覆盖"
            scenario["injected_ddl"].extend([
                ("trigger", trigger_name, marker), ("function", function_name, marker),
            ])
            conn.execute("SET LOCAL lock_timeout = '3s'")
            conn.execute("SET LOCAL statement_timeout = '10s'")
            conn.execute(
                f"CREATE FUNCTION {function_name}() RETURNS trigger LANGUAGE plpgsql AS $$"
                f" BEGIN RAISE EXCEPTION '{marker}' USING ERRCODE = 'check_violation'; END; $$"
            )
            conn.execute(
                f"CREATE TRIGGER {trigger_name} BEFORE INSERT ON audit_logs FOR EACH ROW"
                f" WHEN (NEW.table_name = 'reservations' AND NEW.operation = 'INSERT'"
                f" AND NEW.operator_id = {int(scenario['user_id'])}"
                f" AND NEW.reason = '{STUDENT_REASON}'"
                f" AND NEW.new_data->>'user_id' = '{int(scenario['user_id'])}'"
                f" AND NEW.new_data->>'seat_id' = '{int(scenario['seat_ids']['A01'])}')"
                f" EXECUTE FUNCTION {function_name}()"
            )
            ddl_counts = conn.execute(
                "SELECT (SELECT count(*) FROM pg_proc WHERE proname = %s),"
                " (SELECT count(*) FROM pg_trigger WHERE tgname = %s)",
                (function_name, trigger_name),
            ).fetchone()
            assert ddl_counts == (1, 1)
            assert conn.info.transaction_status.name == "INTRANS"
            capture.update({
                "token": token, "function_name": function_name,
                "trigger_name": trigger_name, "marker": marker,
                "main_pid": conn.info.backend_pid,
                "ddl_visible_in_tx": True,
                "transaction_status_after_ddl": conn.info.transaction_status.name,
            })
            try:
                result = orig(conn, *args, **kwargs)
            except psycopg.errors.CheckViolation as exc:
                capture["sqlstate"] = exc.sqlstate
                capture["message"] = str(exc)
                capture["marker_hit"] = exc.sqlstate == "23514" and marker in str(exc)
                capture["hit"] = bool(capture["marker_hit"])
                scenario["last_t04_capture"] = capture
                raise
            else:
                capture["unexpected_success"] = True
                capture["hit"] = False
                scenario["last_t04_capture"] = capture
                raise FaultNotTriggered(f"注入触发器未命中: {marker}")
        return wrapper

    def cleanup_check(token_suffix: str) -> tuple:
        conn = _open_oracle(f"m82-t04-check-{secrets.token_hex(3)}")
        try:
            function_name = f"m82_fault_fn_{token_suffix}"
            trigger_name = f"m82_fault_trg_{token_suffix}"
            funcs = conn.execute(
                "SELECT count(*) FROM pg_proc WHERE proname = %s", (function_name,),
            ).fetchone()[0]
            trigs = conn.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgname = %s", (trigger_name,),
            ).fetchone()[0]
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
                ).fetchall()
            }
            views = {
                row[0] for row in conn.execute(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                    " WHERE n.nspname = 'public' AND c.relkind = 'v'"
                ).fetchall()
            }
            info = conn.execute("SHOW transaction_isolation").fetchone()[0]
            pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
            conn.rollback()
        finally:
            conn.close()
        return {
            "function_residual": funcs, "trigger_residual": trigs,
            "triggers_ok": triggers == EXPECTED_TRIGGERS,
            "views_ok": views == FORMAL_VIEWS,
            "oracle_isolation": info, "oracle_pid": pid,
        }

    def object_sections_match() -> bool:
        current = _run_digest()
        return _object_sections(current) == scenario["baseline_objects"]

    async def run():
        app_instance = _make_app(clock)
        client = _client(app_instance)
        try:
            await _login(client, scenario["username"], scenario)
            # 服务层：捕获原始 CheckViolation，正式服务转换为 422 INVALID_RESERVATION。
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation),
                )
                with pytest.raises(reservation_service.ReservationValidationError) as info:
                    reservation_service.create_reservation(
                        scenario["user_id"], scenario["seat_ids"]["A01"], start, end,
                        now=BASE_NOW, profile="test",
                    )
            capture = scenario["last_t04_capture"]
            token_suffix = f"{scenario['suffix']}{calls['count']}"
            assert capture["hit"] is True and capture["sqlstate"] == "23514"
            assert capture["marker_hit"] is True and capture["ddl_visible_in_tx"] is True
            assert capture["transaction_status_after_ddl"] == "INTRANS"
            assert info.value.status_code == 422 and info.value.code == "INVALID_RESERVATION"
            assert capture["marker"] not in info.value.message
            assert capture["function_name"] not in info.value.message
            assert capture["trigger_name"] not in info.value.message
            checks = cleanup_check(token_suffix)
            assert checks["function_residual"] == 0 and checks["trigger_residual"] == 0
            assert checks["triggers_ok"] and checks["views_ok"]
            assert object_sections_match()
            assert _assert_pid_settled(capture["main_pid"])
            oracle = _open_oracle(f"m82-t04-after-service-{scenario['suffix']}")
            try:
                zero = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero["reservation_count"] == 0 and zero["exact_scope_count"] == 0
            assert zero["audit_count"] == 0 and zero["violations"] == 0
            assert zero["user_state_ok"] and zero["sessions_ok"]
            _evidence(
                "T04_service", sqlstate=capture["sqlstate"],
                marker_hit=capture["marker_hit"],
                ddl_visible_in_tx=capture["ddl_visible_in_tx"],
                transaction_status_after_ddl=capture["transaction_status_after_ddl"],
                service_error_type=type(info.value).__name__,
                service_error_status=info.value.status_code,
                service_error_code=info.value.code,
                service_error_message_generic=capture["marker"] not in info.value.message,
                ddl_residual={"function": 0, "trigger": 0},
                formal_inventory_ok=True, object_digest_match=True,
                main_pid=capture["main_pid"], main_pid_settled=True,
                oracle_pid=zero["oracle_pid"], oracle_isolation=zero["oracle_isolation"],
                reservation_count=0, audit_count=0, sessions=zero["sessions"],
            )
            # ASGI/HTTP 层：正式 API 返回 422 INVALID_RESERVATION 且不泄漏内部异常/对象/标记。
            with monkeypatch.context() as patch_ctx:
                patch_ctx.setattr(
                    reservation_repository, "insert_reservation",
                    wrapper_factory(reservation_repository.insert_reservation),
                )
                response = await client.post("/api/reservations", json={
                    "seat_id": scenario["seat_ids"]["A01"],
                    "start_time": start.isoformat(),
                    "end_time": end.isoformat(),
                })
            api_capture = scenario["last_t04_capture"]
            token_suffix = f"{scenario['suffix']}{calls['count']}"
            assert response.status_code == 422, response.text
            body = response.json()
            assert set(body) == {"code", "message"}
            assert body["code"] == "INVALID_RESERVATION"
            assert body["message"] == "预约数据不符合约束"
            response_text = response.text
            leaked_markers = [
                api_capture["marker"], api_capture["function_name"], api_capture["trigger_name"],
                "23514", "check_violation", "CheckViolation", "psycopg", "SQLSTATE", "Traceback",
            ]
            assert all(item not in response_text for item in leaked_markers), response_text
            assert api_capture["hit"] is True and api_capture["marker_hit"] is True
            checks_api = cleanup_check(token_suffix)
            assert checks_api["function_residual"] == 0 and checks_api["trigger_residual"] == 0
            assert checks_api["triggers_ok"] and checks_api["views_ok"]
            assert object_sections_match()
            assert _assert_pid_settled(api_capture["main_pid"])
            oracle = _open_oracle(f"m82-t04-after-api-{scenario['suffix']}")
            try:
                zero_api = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
            finally:
                oracle.rollback()
                oracle.close()
            assert zero_api["reservation_count"] == 0 and zero_api["audit_count"] == 0
            assert zero_api["sessions_ok"] and zero_api["user_state_ok"]
            _evidence(
                "T04_api", app="ASGI in-process(not TCP)", raise_app_exceptions=False,
                http_status=422, api_code=body["code"], api_message=body["message"],
                marker_hit=api_capture["marker_hit"], api_leak_checked=True,
                leaked_markers_found=0, ddl_residual={"function": 0, "trigger": 0},
                formal_inventory_ok=True, object_digest_match=True,
                main_pid=api_capture["main_pid"], main_pid_settled=True,
                oracle_pid=zero_api["oracle_pid"], reservation_count=0, audit_count=0,
            )
            # T05：同用户同座同段正常入口重订。
            retry = await client.post("/api/reservations", json={
                "seat_id": scenario["seat_ids"]["A01"],
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
            })
            assert retry.status_code == 201, retry.text
            retry_id = retry.json()["id"]
            _register_created(scenario, retry_id)
            _register_created_from_db(scenario, retry_id)
        finally:
            await client.aclose()
        oracle = _open_oracle(f"m82-t04-recovery-{scenario['suffix']}")
        try:
            verified = _verify_single_reservation_and_audit(
                oracle, scenario, start, end, expected_id=retry_id,
            )
            _register_created(scenario, verified["reservation_id"], verified["audit_id"])
            facts = _zero_scope_facts(oracle, scenario, start, end, expected_sessions=1)
        finally:
            oracle.rollback()
            oracle.close()
        assert facts["reservation_count"] == 1 and facts["audit_count"] == 1
        observation = {
            "fault_hit": True, "exception_propagated": True, "error_swallowed": False,
            "service_error_type": "ReservationValidationError",
            "service_error_status": 422, "service_error_code": "INVALID_RESERVATION",
            "service_error_leaks_marker": False,
            "api_status": 422, "api_code": "INVALID_RESERVATION",
            "api_leaks_internal": False, "api_returns_success": False,
            "t04_sqlstate": capture["sqlstate"], "t04_marker_hit": capture["marker_hit"],
            "reservation_count": 0, "audit_count": 0, "audit_fields_ok": True,
            "oracle_same_connection": False, "oracle_snapshot_reused": False,
            "sequence_advanced": True, "sequence_reset": False,
            "auth_session_preserved": zero["sessions_ok"] and zero_api["sessions_ok"],
            "expiry_or_other_side_effects": zero["violations"] != 0 or not zero["user_state_ok"],
            "test_ddl_objects_present": False, "formal_inventory_ok": True,
        }
        assert evaluate_atomicity_observation(
            observation, {
                "require_fault_hit": True, "exception_behavior": "converted_validation",
                "api_status": 422, "require_t04_hit": True,
                "reservation_count": 0, "audit_count": 0,
            },
        ) == []
        _evidence(
            "T05_t04", reservation_id=verified["reservation_id"], audit_id=verified["audit_id"],
            reservation_count=1, audit_count=1, oracle_pid=facts["oracle_pid"],
        )

    asyncio.run(run())


def _register_created_from_db(data: dict, reservation_id: int) -> int:
    conn = _open_oracle(f"m82-audit-lookup-{data['suffix']}-{secrets.token_hex(3)}", repeatable=False)
    try:
        rows = conn.execute(
            "SELECT id FROM audit_logs WHERE table_name = 'reservations'"
            " AND record_id = %s AND operator_id = %s AND operation = 'INSERT' AND reason = %s"
            " ORDER BY id",
            (str(reservation_id), data["user_id"], STUDENT_REASON),
        ).fetchall()
        conn.rollback()
    finally:
        conn.close()
    assert len(rows) == 1, rows
    _register_created(data, reservation_id, rows[0][0])
    return rows[0][0]


def test_cleanup_preserves_other_session_business_and_audit(scenario):
    """独立房间的另一会话合法业务行与审计不得被主夹具清理误删。"""
    other = _create_scenario()
    try:
        start = _at(DAY, 14)
        end = _at(DAY, 15)
        created = reservation_service.create_reservation(
            other["user_id"], other["seat_ids"]["A01"], start, end,
            now=BASE_NOW, profile="test",
        )
        _register_created(other, created["id"])
        _register_created_from_db(other, created["id"])
        snapshot_conn = _open_oracle(f"m82-other-before-{scenario['suffix']}", repeatable=False)
        try:
            reservation_rows_before = snapshot_conn.execute(
                "SELECT id, user_id, seat_id, start_time, end_time, status, created_at, updated_at"
                " FROM reservations WHERE user_id = %s ORDER BY id", (other["user_id"],),
            ).fetchall()
            audit_rows_before = snapshot_conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
                " FROM audit_logs WHERE operator_id = %s ORDER BY id", (other["user_id"],),
            ).fetchall()
            snapshot_conn.rollback()
        finally:
            snapshot_conn.close()
        assert len(reservation_rows_before) == 1 and len(audit_rows_before) == 1
        _cleanup(scenario)
        check_conn = _open_oracle(f"m82-other-after-{scenario['suffix']}", repeatable=False)
        try:
            reservation_rows_after = check_conn.execute(
                "SELECT id, user_id, seat_id, start_time, end_time, status, created_at, updated_at"
                " FROM reservations WHERE user_id = %s ORDER BY id", (other["user_id"],),
            ).fetchall()
            audit_rows_after = check_conn.execute(
                "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
                " FROM audit_logs WHERE operator_id = %s ORDER BY id", (other["user_id"],),
            ).fetchall()
            check_conn.rollback()
        finally:
            check_conn.close()
        assert reservation_rows_after == reservation_rows_before
        assert audit_rows_after == audit_rows_before
        _evidence(
            "cleanup_preservation", preserved=True,
            other_reservations=len(reservation_rows_after),
            other_audits=len(audit_rows_after),
        )
    finally:
        if not other.get("cleaned"):
            _cleanup(other)
    verify_conn = _open_oracle(f"m82-other-final-{scenario['suffix']}", repeatable=False)
    try:
        remaining_res = verify_conn.execute(
            "SELECT count(*) FROM reservations WHERE id = ANY(%s)",
            (other["owned"]["request_reservation_ids"],),
        ).fetchone()[0] if other["owned"]["request_reservation_ids"] else 0
        remaining_audit = verify_conn.execute(
            "SELECT count(*) FROM audit_logs WHERE operator_id = %s", (other["user_id"],),
        ).fetchone()[0]
        verify_conn.rollback()
    finally:
        verify_conn.close()
    assert remaining_res == 0 and remaining_audit == 0


def test_shared_seat_external_reservation_blocks_main_cleanup_and_recovers(scenario):
    """另一会话用户在本次临时房间座位上的合法预约与审计不得被主清理认领。"""
    main_seat = scenario["seat_ids"]["A01"]
    external = _create_scenario()
    external["owned"]["shared_seat_ids"] = [main_seat]
    try:
        start = _at(DAY, 14)
        end = _at(DAY, 15)
        created = reservation_service.create_reservation(
            external["user_id"], main_seat, start, end,
            now=BASE_NOW, profile="test",
        )
        external_reservation = created["id"]
        _register_created(external, external_reservation)
        external_audit = _register_created_from_db(external, external_reservation)
        blocked = False
        conflict_text = ""
        try:
            _cleanup(scenario)
        except CleanupOwnershipError as exc:
            blocked = True
            conflict_text = str(exc)
        assert blocked, "主清理未阻止共享座位外部预约"
        assert "unregistered reservations" in conflict_text or "outside owned" in conflict_text
        check_conn = _open_oracle(f"m82-shared-check-{scenario['suffix']}", repeatable=False)
        try:
            ext_res_kept = check_conn.execute(
                "SELECT count(*) FROM reservations WHERE id = %s AND user_id = %s AND seat_id = %s",
                (external_reservation, external["user_id"], main_seat),
            ).fetchone()[0]
            ext_audit_kept = check_conn.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s", (external_audit,),
            ).fetchone()[0]
            main_user_kept = check_conn.execute(
                "SELECT count(*) FROM users WHERE id = %s", (scenario["user_id"],),
            ).fetchone()[0]
            main_room_kept = check_conn.execute(
                "SELECT count(*) FROM study_rooms WHERE id = %s", (scenario["room_id"],),
            ).fetchone()[0]
            main_audit_count = len(_related_audit_rows(
                check_conn, scenario["owned"], scenario["owned"]["request_reservation_ids"],
            ))
            check_conn.rollback()
        finally:
            check_conn.close()
        assert ext_res_kept == 1 and ext_audit_kept == 1
        assert main_user_kept == 1 and main_room_kept == 1
        assert main_audit_count == len(scenario["owned"]["fixture_audit_ids"])
        _evidence(
            "shared_cleanup_blocked", blocked=True, conflict=conflict_text[:180],
            external_reservation_kept=ext_res_kept, external_audit_kept=ext_audit_kept,
            main_user_kept=main_user_kept, main_room_kept=main_room_kept,
            main_fixture_audits=main_audit_count,
        )
        # 外部夹具按自身归属（含声明共享座位）精确清理自身对象。
        _cleanup(external)
        after_external = _open_oracle(f"m82-shared-extclean-{scenario['suffix']}", repeatable=False)
        try:
            ext_res_left = after_external.execute(
                "SELECT count(*) FROM reservations WHERE id = %s", (external_reservation,),
            ).fetchone()[0]
            ext_audit_left = after_external.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s", (external_audit,),
            ).fetchone()[0]
            main_seat_left = after_external.execute(
                "SELECT count(*) FROM seats WHERE id = %s", (main_seat,),
            ).fetchone()[0]
            after_external.rollback()
        finally:
            after_external.close()
        assert ext_res_left == 0 and ext_audit_left == 0 and main_seat_left == 1
        scenario["preserve_cleanup"] = False
        _cleanup(scenario)
        final_conn = _open_oracle(f"m82-shared-final-{scenario['suffix']}", repeatable=False)
        try:
            main_res_left = final_conn.execute(
                "SELECT count(*) FROM reservations WHERE user_id = %s OR seat_id = ANY(%s)",
                (scenario["user_id"], list(scenario["seat_ids"].values())),
            ).fetchone()[0]
            main_audit_left = len(_related_audit_rows(
                final_conn, scenario["owned"], scenario["owned"]["request_reservation_ids"],
            ))
            final_conn.rollback()
        finally:
            final_conn.close()
        assert main_res_left == 0 and main_audit_left == 0
        _evidence(
            "shared_cleanup_recovered", main_cleanup_ok=True,
            external_cleanup_ok=True, residual=0,
        )
    finally:
        try:
            if not external.get("cleaned"):
                _cleanup(external)
        finally:
            if not scenario.get("cleaned"):
                scenario["preserve_cleanup"] = False
                _cleanup(scenario)


def test_strict_target_guard_controlled_inputs():
    """受控正反例：严格限定 127.0.0.1:5432/quietseat_test，不连接非法目标。"""
    valid = parse_target_config("postgresql://postgres@127.0.0.1:5432/quietseat_test")
    assert valid == {"database": "quietseat_test", "host": "127.0.0.1", "port": 5432}
    validate_target_values("quietseat_test", "127.0.0.1", 5432)
    invalid_values = [
        ("quietseat_other", "127.0.0.1", 5432),
        ("quietseat_test", "10.0.0.5", 5432),
        ("quietseat_test", "127.0.0.1", 5433),
        ("quietseat_test", "::1", 5432),
        (None, "127.0.0.1", 5432),
        ("quietseat_test", None, 5432),
        ("quietseat_test", "127.0.0.1", None),
        ("quietseat_test", "127.0.0.1", "5432"),
    ]
    for case in invalid_values:
        with pytest.raises(ValueError):
            validate_target_values(*case)
    invalid_urls = [
        "postgresql://postgres@127.0.0.1:5433/quietseat_test",
        "postgresql://postgres@10.0.0.5:5432/quietseat_test",
        "postgresql://postgres@127.0.0.1:5432/quietseat_other",
        "postgresql://postgres@127.0.0.1/quietseat_test",
        "postgresql://postgres@[::1]:5432/quietseat_test",
        "postgresql://postgres@127.0.0.1:5432",
        "not-a-url",
    ]
    for url in invalid_urls:
        with pytest.raises(ValueError):
            parse_target_config(url)
    _evidence(
        "strict_target_guard", positive_case=True,
        rejected_invalid_values=len(invalid_values),
        rejected_invalid_urls=len(invalid_urls),
    )


def test_cleanup_preconditions_controlled():
    """受控输入：目标未验证、事务未结束、保留请求或 DDL 归属不明时阻止清理。"""
    safe = {
        "preserve_cleanup": False,
        "target_ok": True,
        "unsettled_pids": [],
        "ddl_ownership_unproven": False,
    }
    assert evaluate_cleanup_preconditions(safe) == []
    assert "preserve_requested" in evaluate_cleanup_preconditions({**safe, "preserve_cleanup": True})
    assert "target_unverified" in evaluate_cleanup_preconditions({**safe, "target_ok": False})
    assert "transaction_unsettled" in evaluate_cleanup_preconditions({**safe, "unsettled_pids": [123]})
    assert "ddl_ownership_unproven" in evaluate_cleanup_preconditions({**safe, "ddl_ownership_unproven": True})
    _evidence("cleanup_preconditions_controlled", safe_allowed=True, blocked_cases=4)
