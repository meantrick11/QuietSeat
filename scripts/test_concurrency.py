"""M8.1 真实并发预约实验。

仅操作 127.0.0.1:5432/quietseat_test：创建唯一标记临时夹具、启动回环测试档案
uvicorn、执行 C01～C06 黑盒并发实验与 B01～B05 受控锁机制实验、独立连接对账、
精确归属清理与稳定摘要核对。全部通过返回 0，否则非零。
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(BACKEND))

import concurrency_checks as checks  # noqa: E402

try:
    import psycopg  # noqa: E402
    from psycopg import conninfo  # noqa: E402
    from psycopg.rows import dict_row  # noqa: E402
except ImportError:  # pragma: no cover - 运行时环境检查
    print("阻塞：当前解释器缺少 psycopg，请使用项目 .venv 运行本脚本", file=sys.stderr)
    raise SystemExit(2)

try:
    from app import database as app_database  # noqa: E402
except Exception as exc:  # pragma: no cover - 运行时环境检查
    print(f"阻塞：无法加载连接隔离校验模块: {exc}", file=sys.stderr)
    raise SystemExit(2)

HOST = "127.0.0.1"
TARGET_PORT = 5432
TARGET_DATABASE = "quietseat_test"
FIXTURE_REASON = "M81并发实验夹具"
CLEANUP_REASON = "M81并发实验清理"
OTHER_REASON = "M81并发实验他会话"
STUDENT_REASON = checks.STUDENT_CREATE_REASON
SHANGHAI = timezone(timedelta(hours=8))
SEAT_NUMBERS = ("A01", "A02", "A03", "A04", "A05", "A06")
OPEN_TIME = "08:00"
CLOSE_TIME = "22:00"
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
REQUEST_PATH = "/api/reservations"
REQUEST_TIMEOUT = 30.0
BARRIER_TIMEOUT = 10.0
THREAD_JOIN_TIMEOUT = 45.0
SERVER_START_TIMEOUT = 20.0
SETTLE_TIMEOUT = 10.0
LOCK_OBSERVE_TIMEOUT = 6.0
POLL_INTERVAL = 0.01
SCENARIO_ORDER = checks.SCENARIOS
MECHANISM_ORDER = checks.MECHANISMS


class Blocked(RuntimeError):
    """环境、授权或前提不满足，未继续执行。"""


class ExperimentFailure(RuntimeError):
    """实验轮次或判定失败。"""


class PreserveRequired(RuntimeError):
    """清理前置条件不满足，必须保留现场，不得执行业务数据清理。"""


class OwnershipUnproven(PreserveRequired):
    """目标残留连接归属无法证明，保留现场不清理。"""


class CleanupBlocked(PreserveRequired):
    """线程、事务或后端状态无法证明安全，阻止清理。"""


class OwnershipConflict(CleanupBlocked):
    """发现未登记或无法证明归属的关联记录，回滚清理并保留现场。"""


def utc_now():
    return datetime.now(timezone.utc)


def iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="milliseconds")
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds")


def json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (bytes, memoryview)):
        return bytes(value).hex()
    return str(value)


def json_ready(value):
    return json.loads(json.dumps(value, default=json_default, ensure_ascii=False))


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(json_ready(data), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    tmp.replace(path)


class Manifest(dict):
    def __init__(self, path, data):
        super().__init__(data)
        self.path = path

    def save(self):
        save_json(self.path, self)


def table_counts(url, app_name):
    conn = psycopg.connect(url, connect_timeout=5, application_name=app_name)
    try:
        with conn.cursor() as cur:
            counts = {}
            for table in TABLES:
                cur.execute(f"SELECT count(*) FROM {table}")
                counts[table] = cur.fetchone()[0]
        conn.rollback()
        return counts
    finally:
        conn.close()


def resolve_url():
    try:
        url = app_database.resolve_database_url("test")
    except Exception as exc:
        raise Blocked(f"TEST_DATABASE_URL 缺失或不符合隔离规则: {exc}") from None
    return url


def connect(url, app_name, *, autocommit=False, read_only=False, repeatable=False):
    conn = psycopg.connect(
        url, connect_timeout=5, application_name=app_name, autocommit=autocommit,
    )
    if read_only:
        conn.read_only = True
    if repeatable:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    return conn


def guard_actual_target(conn):
    row = conn.execute(
        "SELECT current_database(), host(inet_server_addr()), inet_server_port()"
    ).fetchone()
    checks.validate_target(row[0], row[1], row[2])
    return {"database": row[0], "host": row[1], "port": row[2]}


def open_guarded(url, app_name="qsm81-guard"):
    try:
        probe = psycopg.connect(url, connect_timeout=5, application_name=app_name)
    except psycopg.Error as exc:
        raise Blocked(f"无法连接授权测试库: {type(exc).__name__}") from None
    try:
        try:
            info = guard_actual_target(probe)
        except ValueError as exc:
            raise Blocked(f"实际目标不符合授权: {exc}") from None
        probe.rollback()
        return info
    finally:
        probe.close()


def psql_env(url, app_name):
    env = os.environ.copy()
    params = conninfo.conninfo_to_dict(url)
    mapping = {
        "host": "PGHOST", "port": "PGPORT", "dbname": "PGDATABASE", "user": "PGUSER",
    }
    for key, name in mapping.items():
        if params.get(key) is not None:
            env[name] = str(params[key])
    if params.get("password") is not None:
        env["PGPASSWORD"] = str(params["password"])
    env["PGAPPNAME"] = app_name
    return env


def run_digest(url, app_name):
    psql = shutil.which("psql")
    if not psql:
        raise Blocked("缺少 psql，无法只读执行 views_digest.sql，不降低验证标准")
    proc = subprocess.run(
        [psql, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f",
         str(ROOT / "database" / "tests" / "views_digest.sql")],
        cwd=ROOT, env=psql_env(url, app_name), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )
    if proc.returncode != 0:
        raise Blocked(f"views_digest.sql 执行失败 rc={proc.returncode}: {proc.stderr.strip()[:300]}")
    return checks.parse_digest(proc.stdout)


def verify_pgappname(url, probe_name):
    code = (
        "import os, psycopg\n"
        "conn = psycopg.connect(os.environ['M81_PROBE_URL'], connect_timeout=5)\n"
        "print(conn.execute('SHOW application_name').fetchone()[0])\n"
        "conn.close()\n"
    )
    env = os.environ.copy()
    env["PGAPPNAME"] = probe_name
    env["M81_PROBE_URL"] = url
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if proc.returncode != 0 or proc.stdout.strip() != probe_name:
        raise Blocked("PGAPPNAME 未按预期生效，无法建立本次连接的归属标识")


def bind_system(conn, reason):
    conn.execute(
        "SELECT set_config('quietseat.actor_role','SYSTEM',true),"
        " set_config('quietseat.operator_id','',true),"
        " set_config('quietseat.audit_reason',%s,true)",
        (reason,),
    )


def bind_student(conn, user_id, reason=STUDENT_REASON):
    conn.execute(
        "SELECT set_config('quietseat.actor_role','STUDENT',true),"
        " set_config('quietseat.operator_id',%s,true),"
        " set_config('quietseat.audit_reason',%s,true)",
        (str(user_id), reason),
    )


def hash_password(plain, salt):
    digest = hashlib.scrypt(
        plain.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32,
    )
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SHANGHAI)


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


def port_open(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        return sock.connect_ex((HOST, port)) == 0
    finally:
        sock.close()


def wait_port_closed(port, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not port_open(port):
            return True
        time.sleep(0.05)
    return not port_open(port)


class Server:
    def __init__(self, port, app_name, log_path):
        self.port = port
        self.app_name = app_name
        self.log_path = log_path
        self.proc = None
        self.stopped = False

    def start(self):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        launcher = (
            "import sys, uvicorn\n"
            f"sys.path.insert(0, {str(BACKEND)!r})\n"
            "from app.main import create_app\n"
            "app = create_app()\n"
            "app.state.db_profile = 'test'\n"
            "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[1]),"
            " log_level='warning', access_log=False)\n"
        )
        env = os.environ.copy()
        env["PGAPPNAME"] = self.app_name
        env.pop("QUIETSEAT_EXPIRY_INTERVAL_SECONDS", None)
        log = open(self.log_path, "ab")
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-c", launcher, str(self.port)],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
        finally:
            log.close()
        deadline = time.time() + SERVER_START_TIMEOUT
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise Blocked(f"回环测试服务提前退出 rc={self.proc.returncode}，见 {self.log_path}")
            if self._health():
                return
            time.sleep(0.05)
        self.stop()
        raise Blocked("回环测试服务健康检查超时")

    def _health(self):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=1.0)
        try:
            conn.request("GET", "/api/health")
            response = conn.getresponse()
            raw = response.read(4096)
            return response.status == 200 and json.loads(raw) == {
                "service": "quietseat", "status": "ok",
            }
        except Exception:
            return False
        finally:
            conn.close()

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)


class Context:
    def __init__(self, url, run_id, token, app_name, target_day, password, manifest, report):
        self.url = url
        self.run_id = run_id
        self.token = token
        self.app_name = app_name
        self.target_day = target_day
        self.password = password
        self.manifest = manifest
        self.report = report
        self.server = None
        self.started = utc_now()
        self.hold_sequence = 0
        self.preserve_reason = None

    def mark_preserved(self, reason):
        if not self.preserve_reason:
            self.preserve_reason = str(reason)

    def other_app(self, suffix):
        value = f"{self.app_name}-{suffix}"
        return value[:63]


def short_label(scenario, round_no):
    return f"{scenario.lower()}r{round_no:02d}"


def create_fixture(ctx, label, user_count, *, pre_c03=False, reason=FIXTURE_REASON, app_suffix="fix"):
    suffix = label
    usernames = [
        f"m81{ctx.token}{suffix}u{index:02d}"[:32] for index in range(1, user_count + 1)
    ]
    room_name = f"M81并发室-{ctx.token}-{suffix}"
    building = f"M81并发楼-{ctx.token}-{suffix}"
    conn = connect(ctx.url, ctx.other_app(f"{app_suffix}-{suffix}"))
    try:
        bind_system(conn, reason)
        user_ids = []
        for index, username in enumerate(usernames):
            salt = secrets.token_bytes(16)
            stored = hash_password(ctx.password, salt)
            row = conn.execute(
                "INSERT INTO users (username, password_hash, real_name, role, status)"
                " VALUES (%s, %s, %s, 'STUDENT', 'ACTIVE') RETURNING id",
                (username, stored, f"M81并发-{suffix}-{index + 1}"),
            ).fetchone()
            user_ids.append(row[0])
        room_id = conn.execute(
            "INSERT INTO study_rooms (name, building, floor, description)"
            " VALUES (%s, %s, 1, %s) RETURNING id",
            (room_name, building, "M81并发实验临时房间"),
        ).fetchone()[0]
        for weekday in range(1, 8):
            conn.execute(
                "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
                " VALUES (%s, %s, %s, %s)",
                (room_id, weekday, OPEN_TIME, CLOSE_TIME),
            )
        seat_ids = {}
        for position, number in enumerate(SEAT_NUMBERS):
            seat_id = conn.execute(
                "INSERT INTO seats (room_id, seat_number, position_x, position_y)"
                " VALUES (%s, %s, %s, 0) RETURNING id",
                (room_id, number, position),
            ).fetchone()[0]
            seat_ids[number] = seat_id
        fixture_reservation_ids = []
        if pre_c03:
            placements = [
                ("A01", 8, 11), ("A02", 11, 14), ("A03", 14, 15),
            ]
            for number, start_hour, end_hour in placements:
                reservation_id = conn.execute(
                    "INSERT INTO reservations"
                    " (user_id, seat_id, start_time, end_time, status)"
                    " VALUES (%s, %s, %s, %s, 'BOOKED') RETURNING id",
                    (user_ids[0], seat_ids[number],
                     at(ctx.target_day, start_hour), at(ctx.target_day, end_hour)),
                ).fetchone()[0]
                fixture_reservation_ids.append(reservation_id)
        schedule_keys = [f"{room_id}:{weekday}" for weekday in range(1, 8)]
        seat_texts = [str(seat_ids[number]) for number in SEAT_NUMBERS]
        reservation_texts = [str(value) for value in fixture_reservation_ids]
        clauses = [
            "(table_name = 'study_rooms' AND record_id = %s)",
            "(table_name = 'seats' AND record_id = ANY(%s))",
            "(table_name = 'room_schedules' AND record_id = ANY(%s))",
        ]
        params = [str(room_id), seat_texts, schedule_keys]
        if reservation_texts:
            clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
            params.append(reservation_texts)
        fixture_audit_ids = [
            row[0] for row in conn.execute(
                "SELECT id FROM audit_logs WHERE operator_id IS NULL AND reason = %s"
                " AND (" + " OR ".join(clauses) + ") ORDER BY id",
                tuple([reason] + params),
            ).fetchall()
        ]
        expected_audits = 14 + len(fixture_reservation_ids)
        if len(fixture_audit_ids) != expected_audits:
            raise ExperimentFailure(
                f"夹具审计数量异常 {len(fixture_audit_ids)} != {expected_audits}"
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "label": label,
        "usernames": usernames,
        "user_ids": user_ids,
        "room_ids": [room_id],
        "seat_ids": [seat_ids[number] for number in SEAT_NUMBERS],
        "seat_map": seat_ids,
        "schedule_keys": schedule_keys,
        "closure_ids": [],
        "fixture_reservation_ids": fixture_reservation_ids,
        "fixture_audit_ids": fixture_audit_ids,
        "pre_c03": pre_c03,
    }


def build_owned(fixture):
    return {
        "label": fixture["label"],
        "usernames": list(fixture.get("usernames", [])),
        "user_ids": list(fixture["user_ids"]),
        "room_ids": list(fixture["room_ids"]),
        "seat_ids": list(fixture["seat_ids"]),
        "schedule_keys": list(fixture["schedule_keys"]),
        "closure_ids": list(fixture.get("closure_ids", [])),
        "fixture_reservation_ids": list(fixture.get("fixture_reservation_ids", [])),
        "shared_seat_ids": [],
        "fixture_violation_ids": [],
        "request_reservation_ids": [],
        "controlled_reservation_ids": [],
        "fixture_audit_ids": list(fixture.get("fixture_audit_ids", [])),
        "generated_audit_ids": [],
        "sessions_expected": 0,
    }


def sync_owned(manifest, group, key, owned):
    record = manifest.get(group, {}).get(key)
    if isinstance(record, dict):
        record["owned"] = json_ready(owned)
        manifest.save()


def snapshot_rows(conn, sql, params=()):
    cur = conn.cursor(row_factory=dict_row)
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()


def owned_audit_rows(conn, owned, reservation_ids):
    users = list(owned["user_ids"])
    rooms = [str(value) for value in owned["room_ids"]]
    seats = [str(value) for value in owned["seat_ids"]]
    schedules = list(owned["schedule_keys"])
    closures = [str(value) for value in owned.get("closure_ids", [])]
    reservations = [str(value) for value in reservation_ids]
    violation_ids = [
        row["id"] for row in snapshot_rows(
            conn,
            "SELECT id FROM violations WHERE reservation_id = ANY(%s)",
            ([int(value) for value in reservation_ids],),
        )
    ] if reservation_ids else []
    violations = [str(value) for value in violation_ids]
    clauses = []
    params = []
    if users:
        clauses.append("operator_id = ANY(%s)")
        params.append(users)
    if rooms:
        clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
        params.append(rooms)
    if seats:
        clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
        params.append(seats)
    if schedules:
        clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
        params.append(schedules)
    if closures:
        clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
        params.append(closures)
    if reservations:
        clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
        params.append(reservations)
    if violations:
        clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
        params.append(violations)
    if not clauses:
        return []
    return snapshot_rows(
        conn,
        "SELECT id, operator_id, operation, table_name, record_id, old_data, new_data, reason"
        " FROM audit_logs WHERE " + " OR ".join(clauses) + " ORDER BY id",
        tuple(params),
    )


def cleanup_owned(ctx, owned):
    label = owned["label"]
    conn = connect(ctx.url, ctx.other_app(f"clean-{label}"))
    result = {
        "label": label,
        "deleted": {},
        "cleanup_audits_generated": 0,
        "expected_delete_audits": 0,
        "mismatches": [],
        "conflicts": [],
        "ownership_verified": False,
    }
    owned_audit_ids = sorted(
        set(int(v) for v in list(owned.get("fixture_audit_ids", []))
            + list(owned.get("generated_audit_ids", [])))
    )
    users = sorted(int(v) for v in owned.get("user_ids", []))
    rooms = sorted(int(v) for v in owned.get("room_ids", []))
    seat_ids = sorted(int(v) for v in owned.get("seat_ids", []))
    schedule_keys = sorted(str(v) for v in owned.get("schedule_keys", []))
    closure_ids = sorted(int(v) for v in owned.get("closure_ids", []))
    all_res_list = (
        list(owned.get("fixture_reservation_ids", []))
        + list(owned.get("request_reservation_ids", []))
        + list(owned.get("controlled_reservation_ids", []))
    )
    owned_reservation_ids = sorted(set(int(v) for v in all_res_list))
    owned_violation_ids = sorted(int(v) for v in owned.get("fixture_violation_ids", []))
    try:
        bind_system(conn, CLEANUP_REASON)
        if len(all_res_list) != len(set(int(v) for v in all_res_list)):
            result["conflicts"].append("duplicate owned reservation ids")
        # 1. 锁定本次实验对象，阻断检查到删除之间的并发关联写入
        if users:
            locked = [row["id"] for row in snapshot_rows(
                conn, "SELECT id FROM users WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (users,),
            )]
            if locked != users:
                result["conflicts"].append(
                    f"owned users missing {sorted(set(users) - set(locked))}"
                )
        if rooms:
            locked_rooms = [row["id"] for row in snapshot_rows(
                conn,
                "SELECT id FROM study_rooms WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (rooms,),
            )]
            if locked_rooms != rooms:
                result["conflicts"].append(
                    f"owned rooms missing {sorted(set(rooms) - set(locked_rooms))}"
                )
        if seat_ids:
            locked_seats = [row["id"] for row in snapshot_rows(
                conn, "SELECT id FROM seats WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (seat_ids,),
            )]
            if locked_seats != seat_ids:
                result["conflicts"].append(
                    f"owned seats missing {sorted(set(seat_ids) - set(locked_seats))}"
                )
        if owned_reservation_ids:
            locked_res = [row["id"] for row in snapshot_rows(
                conn,
                "SELECT id FROM reservations WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (owned_reservation_ids,),
            )]
            if locked_res != owned_reservation_ids:
                result["conflicts"].append(
                    f"owned reservations missing {sorted(set(owned_reservation_ids) - set(locked_res))}"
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
        if owned_violation_ids:
            conn.execute(
                "SELECT id FROM violations WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (owned_violation_ids,),
            )
        # 2. 分别核验本次创建、本次请求产生与外部关联对象
        reservation_rows = snapshot_rows(
            conn,
            "SELECT id, user_id, seat_id FROM reservations"
            " WHERE user_id = ANY(%s) OR seat_id = ANY(%s) ORDER BY id",
            (users, seat_ids),
        ) if users or seat_ids else []
        violation_rows = snapshot_rows(
            conn,
            "SELECT id, reservation_id FROM violations WHERE reservation_id = ANY(%s) ORDER BY id",
            (owned_reservation_ids,),
        ) if owned_reservation_ids else []
        room_seats = [row["id"] for row in snapshot_rows(
            conn, "SELECT id FROM seats WHERE room_id = ANY(%s) ORDER BY id", (rooms,),
        )] if rooms else []
        room_schedules = [f"{row['room_id']}:{row['weekday']}" for row in snapshot_rows(
            conn,
            "SELECT room_id, weekday FROM room_schedules WHERE room_id = ANY(%s)"
            " ORDER BY room_id, weekday", (rooms,),
        )] if rooms else []
        room_closures = snapshot_rows(
            conn,
            "SELECT id, room_id FROM room_closures WHERE room_id = ANY(%s) ORDER BY id",
            (rooms,),
        ) if rooms else []
        sessions_count = conn.execute(
            "SELECT count(*) FROM sessions WHERE user_id = ANY(%s)", (users,),
        ).fetchone()[0] if users else 0
        user_texts = [str(value) for value in users]
        room_texts = [str(value) for value in rooms]
        seat_texts = [str(value) for value in seat_ids]
        closure_texts = [str(value) for value in closure_ids]
        reservation_texts = [str(value) for value in owned_reservation_ids]
        violation_texts = [str(value) for value in owned_violation_ids]
        audit_clauses = []
        audit_params = []
        if users:
            audit_clauses.append("operator_id = ANY(%s)")
            audit_params.append(users)
        if user_texts:
            audit_clauses.append("(table_name = 'users' AND record_id = ANY(%s))")
            audit_params.append(user_texts)
        if room_texts:
            audit_clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
            audit_params.append(room_texts)
        if seat_ids:
            audit_clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
            audit_params.append(seat_texts)
        if schedule_keys:
            audit_clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
            audit_params.append(schedule_keys)
        if closure_ids:
            audit_clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
            audit_params.append(closure_texts)
        if reservation_texts:
            audit_clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
            audit_params.append(reservation_texts)
        if violation_texts:
            audit_clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
            audit_params.append(violation_texts)
        audit_rows = snapshot_rows(
            conn,
            "SELECT id, operator_id, operation, table_name, record_id FROM audit_logs"
            " WHERE " + " OR ".join(audit_clauses) + " ORDER BY id",
            tuple(audit_params),
        ) if audit_clauses else []
        observed = {
            "reservations": reservation_rows,
            "violations": violation_rows,
            "seats": room_seats,
            "schedules": room_schedules,
            "closures": room_closures,
            "sessions_count": sessions_count,
            "audits": audit_rows,
        }
        ownership = checks.ownership_conflicts(owned, observed)
        result["conflicts"].extend(ownership["conflicts"])
        if result["conflicts"]:
            conn.rollback()
            raise OwnershipConflict(
                "清理归属核验失败，回滚且保留现场: "
                + "; ".join(result["conflicts"][:10])
            )
        result["ownership_verified"] = True
        # 3. 仅删除已核验归属的精确主键或集合
        deleted = {}
        if users:
            deleted["sessions_users"] = conn.execute(
                "DELETE FROM sessions WHERE user_id = ANY(%s)", (users,),
            ).rowcount
        else:
            deleted["sessions_users"] = 0
        if owned_violation_ids:
            deleted["violations"] = conn.execute(
                "DELETE FROM violations WHERE id = ANY(%s)", (owned_violation_ids,),
            ).rowcount
        else:
            deleted["violations"] = 0
        if owned_reservation_ids:
            deleted["reservations"] = conn.execute(
                "DELETE FROM reservations WHERE id = ANY(%s)", (owned_reservation_ids,),
            ).rowcount
        else:
            deleted["reservations"] = 0
        if closure_ids:
            deleted["room_closures"] = conn.execute(
                "DELETE FROM room_closures WHERE id = ANY(%s)", (closure_ids,),
            ).rowcount
        else:
            deleted["room_closures"] = 0
        deleted["room_schedules"] = conn.execute(
            "DELETE FROM room_schedules WHERE room_id = ANY(%s)", (rooms,),
        ).rowcount if rooms else 0
        if seat_ids:
            deleted["seats"] = conn.execute(
                "DELETE FROM seats WHERE id = ANY(%s)", (seat_ids,),
            ).rowcount
        else:
            deleted["seats"] = 0
        deleted["study_rooms"] = conn.execute(
            "DELETE FROM study_rooms WHERE id = ANY(%s)", (rooms,),
        ).rowcount if rooms else 0
        result["deleted"] = deleted
        sessions_expected = int(owned.get("sessions_expected", 0))
        expected_counts = {
            "sessions_users": sessions_expected,
            "violations": len(owned_violation_ids),
            "reservations": len(owned_reservation_ids),
            "room_closures": len(closure_ids),
            "room_schedules": len(schedule_keys),
            "seats": len(seat_ids),
            "study_rooms": len(rooms),
        }
        for key, expected_value in expected_counts.items():
            if deleted.get(key) != expected_value:
                result["mismatches"].append(
                    f"deleted {key} {deleted.get(key)} != {expected_value}"
                )
        expected_deletes = (
            len(owned_reservation_ids) + len(owned_violation_ids) + len(closure_ids)
            + len(schedule_keys) + len(seat_ids) + len(rooms)
        )
        result["expected_delete_audits"] = expected_deletes
        # 4. 只识别本事务删除触发的精确 DELETE 审计，并按精确审计主键删除
        cleanup_clauses = []
        cleanup_params = []
        if room_texts:
            cleanup_clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
            cleanup_params.append(room_texts)
        if seat_texts:
            cleanup_clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
            cleanup_params.append(seat_texts)
        if schedule_keys:
            cleanup_clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
            cleanup_params.append(schedule_keys)
        if closure_texts:
            cleanup_clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
            cleanup_params.append(closure_texts)
        if reservation_texts:
            cleanup_clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
            cleanup_params.append(reservation_texts)
        if violation_texts:
            cleanup_clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
            cleanup_params.append(violation_texts)
        cleanup_rows = snapshot_rows(
            conn,
            "SELECT id, operation, table_name, record_id FROM audit_logs"
            " WHERE reason = %s AND operator_id IS NULL AND ("
            + " OR ".join(cleanup_clauses) + ") ORDER BY id",
            tuple([CLEANUP_REASON] + cleanup_params),
        ) if cleanup_clauses else []
        cleanup_ids = [row["id"] for row in cleanup_rows]
        result["cleanup_audits_generated"] = len(cleanup_ids)
        for row in cleanup_rows:
            if row["operation"] != "DELETE":
                result["mismatches"].append(
                    f"cleanup audit operation {row['operation']} id={row['id']}"
                )
        if len(cleanup_ids) != expected_deletes:
            result["mismatches"].append(
                f"cleanup audit count {len(cleanup_ids)} != {expected_deletes}"
            )
        if set(cleanup_ids) & set(owned_audit_ids):
            result["mismatches"].append("cleanup audit overlaps owned audit ids")
        all_audit_ids = sorted(set(owned_audit_ids) | set(cleanup_ids))
        if all_audit_ids:
            deleted_audits = conn.execute(
                "DELETE FROM audit_logs WHERE id = ANY(%s)", (all_audit_ids,),
            ).rowcount
            if deleted_audits != len(all_audit_ids):
                result["mismatches"].append(
                    f"audit delete rowcount {deleted_audits} != {len(all_audit_ids)}"
                )
        # 5. 提交前再次检查关联审计与对象残留，覆盖检查到删除之间的并发窗口
        residual_audit_rows = snapshot_rows(
            conn,
            "SELECT id FROM audit_logs WHERE " + " OR ".join(audit_clauses) + " ORDER BY id",
            tuple(audit_params),
        ) if audit_clauses else []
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
                "SELECT count(*) FROM reservations WHERE id = ANY(%s)",
                (owned_reservation_ids,),
            ).fetchone()[0] if owned_reservation_ids else 0,
        }
        if result["mismatches"] or residual_audit_rows or any(residual_objects.values()):
            result["conflicts"].append(
                "post-delete residual or mismatch before commit: "
                f"audits={len(residual_audit_rows)} objects={residual_objects}"
            )
            conn.rollback()
            raise OwnershipConflict(
                "清理后残留或计数不一致，回滚且保留现场: "
                + "; ".join(result["mismatches"] + result["conflicts"][-2:])
            )
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()
        raise
    conn.close()
    verify = connect(ctx.url, ctx.other_app(f"cleancheck-{label}"), read_only=True)
    try:
        residual = {
            "users": len(snapshot_rows(
                verify, "SELECT id FROM users WHERE id = ANY(%s)", (users,),
            )) if users else 0,
            "study_rooms": len(snapshot_rows(
                verify, "SELECT id FROM study_rooms WHERE id = ANY(%s)", (rooms,),
            )) if rooms else 0,
            "seats": len(snapshot_rows(
                verify, "SELECT id FROM seats WHERE id = ANY(%s)", (seat_ids,),
            )) if seat_ids else 0,
            "reservations": len(snapshot_rows(
                verify, "SELECT id FROM reservations WHERE id = ANY(%s)",
                (owned_reservation_ids,),
            )) if owned_reservation_ids else 0,
        }
        clauses = []
        params = []
        if users:
            clauses.append("operator_id = ANY(%s)")
            params.append(users)
            clauses.append("(table_name = 'users' AND record_id = ANY(%s))")
            params.append(user_texts)
        if rooms:
            clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
            params.append(room_texts)
        if seat_ids:
            clauses.append("(table_name = 'seats' AND record_id = ANY(%s))")
            params.append(seat_texts)
        if schedule_keys:
            clauses.append("(table_name = 'room_schedules' AND record_id = ANY(%s))")
            params.append(schedule_keys)
        if closure_ids:
            clauses.append("(table_name = 'room_closures' AND record_id = ANY(%s))")
            params.append(closure_texts)
        if reservation_texts:
            clauses.append("(table_name = 'reservations' AND record_id = ANY(%s))")
            params.append(reservation_texts)
        if violation_texts:
            clauses.append("(table_name = 'violations' AND record_id = ANY(%s))")
            params.append(violation_texts)
        audit_residual = len(snapshot_rows(
            verify, "SELECT id FROM audit_logs WHERE " + " OR ".join(clauses) + " ORDER BY id",
            tuple(params),
        )) if clauses else 0
        verify.rollback()
    finally:
        verify.close()
    result["residual"] = residual
    result["audit_residual"] = audit_residual
    result["ok"] = (
        result["ownership_verified"] and not result["mismatches"]
        and not result["conflicts"] and not any(residual.values())
        and audit_residual == 0
    )
    return result


def http_login(port, username, password):
    conn = http.client.HTTPConnection(HOST, port, timeout=REQUEST_TIMEOUT)
    try:
        body = json.dumps({"username": username, "password": password}).encode("utf-8")
        conn.request("POST", "/api/auth/login", body=body, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(65536)
        status = response.status
        headers = response.getheaders()
    finally:
        conn.close()
    if status != 200:
        raise ExperimentFailure(f"真实登录失败 HTTP {status}")
    payload = json.loads(raw.decode("utf-8"))
    session_cookie = None
    for name, value in headers:
        if name.lower() == "set-cookie":
            session_cookie = value.split(";", 1)[0]
            break
    if not session_cookie:
        raise ExperimentFailure("登录响应缺少会话 Cookie")
    return {"cookie": session_cookie, "user_id": payload.get("id")}


def http_post_once(port, cookie, payload, timeout=REQUEST_TIMEOUT):
    conn = http.client.HTTPConnection(HOST, port, timeout=timeout)
    record = {
        "sent": False, "timeout": False, "error": None,
        "start": None, "end": None, "duration_ms": None,
        "http_status": None, "business_code": None, "reservation_id": None,
        "response_payload": None,
    }
    try:
        body = json.dumps(payload).encode("utf-8")
        record["start"] = time.time()
        start_mono = time.perf_counter()
        conn.request("POST", REQUEST_PATH, body=body, headers={
            "Content-Type": "application/json", "Cookie": cookie,
        })
        record["sent"] = True
        response = conn.getresponse()
        raw = response.read(65536)
        end_mono = time.perf_counter()
        record["end"] = time.time()
        record["duration_ms"] = round((end_mono - start_mono) * 1000.0, 3)
        record["http_status"] = response.status
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = None
        record["response_payload"] = parsed
        if isinstance(parsed, dict):
            if response.status == 201:
                record["reservation_id"] = parsed.get("id")
            elif response.status >= 400:
                record["business_code"] = parsed.get("code")
    except (TimeoutError, socket.timeout):
        record["end"] = time.time()
        record["timeout"] = True
        record["error"] = "timeout"
    except Exception as exc:
        record["end"] = time.time()
        record["error"] = type(exc).__name__
    finally:
        conn.close()
    return record


def _worker(conn, cookie, payload, barrier, state, lock, index, results):
    start_epoch = None
    try:
        arrival = time.time()
        with lock:
            state["arrivals"].append(arrival)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            with lock:
                state["barrier_broken"] = True
                if state.get("release_time") is None:
                    state["release_time"] = time.time()
            results[index] = {
                "sent": False, "timeout": False, "error": "barrier_broken",
                "start": None, "end": None, "duration_ms": None,
                "http_status": None, "business_code": None, "reservation_id": None,
                "response_payload": None,
            }
            return
        release = time.time()
        with lock:
            current = state.get("release_time")
            if current is None or release < current:
                state["release_time"] = release
        body = json.dumps(payload).encode("utf-8")
        start_epoch = time.time()
        start_mono = time.perf_counter()
        conn.request("POST", REQUEST_PATH, body=body, headers={
            "Content-Type": "application/json", "Cookie": cookie,
        })
        response = conn.getresponse()
        raw = response.read(65536)
        end_mono = time.perf_counter()
        end_epoch = time.time()
        parsed = None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = None
        results[index] = {
            "sent": True, "timeout": False, "error": None,
            "start": start_epoch, "end": end_epoch,
            "duration_ms": round((end_mono - start_mono) * 1000.0, 3),
            "http_status": response.status,
            "business_code": (
                parsed.get("code") if isinstance(parsed, dict) and response.status >= 400 else None
            ),
            "reservation_id": (
                parsed.get("id") if isinstance(parsed, dict) and response.status == 201 else None
            ),
            "response_payload": parsed,
        }
    except (TimeoutError, socket.timeout):
        results[index] = {
            "sent": start_epoch is not None, "timeout": True, "error": "timeout",
            "start": start_epoch, "end": time.time(), "duration_ms": None,
            "http_status": None, "business_code": None, "reservation_id": None,
            "response_payload": None,
        }
    except Exception as exc:
        results[index] = {
            "sent": start_epoch is not None, "timeout": False,
            "error": type(exc).__name__,
            "start": start_epoch, "end": time.time(),
            "duration_ms": None, "http_status": None, "business_code": None,
            "reservation_id": None, "response_payload": None,
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


def server_active_rows(ctx):
    conn = connect(ctx.url, ctx.other_app("observe"), autocommit=True)
    try:
        return conn.execute(
            "SELECT pid, state, query FROM pg_stat_activity"
            " WHERE datname = current_database() AND application_name = %s"
            "   AND pid <> pg_backend_pid()"
            "   AND state IN ('active', 'idle in transaction', 'idle in transaction (aborted)')",
            (ctx.app_name,),
        ).fetchall()
    finally:
        conn.close()


def settle_server(ctx):
    rows = server_active_rows(ctx)
    if not rows:
        return {"settled": True, "stopped_server": False, "terminated": [], "proof": []}
    deadline = time.time() + SETTLE_TIMEOUT
    while time.time() < deadline:
        time.sleep(POLL_INTERVAL)
        rows = server_active_rows(ctx)
        if not rows:
            return {"settled": True, "stopped_server": False, "terminated": [], "proof": []}
    ctx.server.stop()
    time.sleep(0.2)
    rows = server_active_rows(ctx)
    deadline = time.time() + 2.0
    while rows and time.time() < deadline:
        time.sleep(0.05)
        rows = server_active_rows(ctx)
    terminated = []
    proof = []
    if rows:
        conn = connect(ctx.url, ctx.other_app("settle"), autocommit=True)
        try:
            targets = conn.execute(
                "SELECT pid, datname, usename, COALESCE(client_addr::text, '') AS client_addr,"
                " application_name, backend_start, state"
                " FROM pg_stat_activity"
                " WHERE datname = current_database() AND application_name = %s"
                "   AND pid <> pg_backend_pid()",
                (ctx.app_name,),
            ).fetchall()
            for row in targets:
                pid, datname, username, addr, application_name, backend_start, state = row
                if (
                    datname != TARGET_DATABASE
                    or application_name != ctx.app_name
                    or addr not in ("127.0.0.1", "::1")
                    or not isinstance(pid, int)
                    or backend_start is None
                    or backend_start < ctx.started - timedelta(seconds=2)
                ):
                    raise OwnershipUnproven(
                        f"无法证明残留连接归属 pid={pid} db={datname} addr={addr}"
                        f" app={application_name} backend_start={backend_start}"
                    )
                proof.append({
                    "pid": pid, "datname": datname, "usename": username,
                    "client_addr": addr, "application_name": application_name,
                    "backend_start": iso(backend_start), "state": state,
                })
            if proof:
                for item in proof:
                    conn.execute("SELECT pg_terminate_backend(%s)", (item["pid"],))
                    terminated.append(item["pid"])
        finally:
            conn.close()
    rows = server_active_rows(ctx)
    return {
        "settled": not rows, "stopped_server": True, "terminated": terminated, "proof": proof,
    }


def require_settled(ctx, result):
    if result is not None and not result.get("settled"):
        ctx.mark_preserved("server transactions not settled")
        raise CleanupBlocked(ctx.preserve_reason)
    return result


def cleanup_gate(ctx, *, threads=(), settle=None):
    """统一清理前置条件：未证明安全时阻止业务数据清理并保留现场。"""
    if ctx.preserve_reason:
        raise CleanupBlocked(f"preserve required: {ctx.preserve_reason}")
    alive = [
        thread for thread in threads
        if thread is not None and getattr(thread, "is_alive", lambda: False)()
    ]
    if alive:
        ctx.mark_preserved(f"worker thread still alive: {len(alive)}")
        raise CleanupBlocked(ctx.preserve_reason)
    if settle is not None and not settle.get("settled"):
        ctx.mark_preserved("server transactions not settled")
        raise CleanupBlocked(ctx.preserve_reason)
    if ctx.server is not None and not getattr(ctx.server, "stopped", False):
        try:
            rows = server_active_rows(ctx)
        except PreserveRequired:
            raise
        except Exception as exc:
            ctx.mark_preserved(f"cannot verify backend state: {type(exc).__name__}")
            raise CleanupBlocked(ctx.preserve_reason) from None
        if rows:
            result = settle_server(ctx)
            if not result.get("settled"):
                ctx.mark_preserved("target backend still exists after settle")
                raise CleanupBlocked(ctx.preserve_reason)
            settle = result
    return settle


def recover_unclosed(ctx, manifest):
    """最外层恢复清理；遵守与内层一致的清理前置条件，不绕过保留现场。"""
    groups = ("rounds", "mechanisms", "isolation_checks")
    for group in groups:
        records = manifest.get(group, {})
        if not isinstance(records, dict):
            continue
        for key, record in list(records.items()):
            if not isinstance(record, dict):
                continue
            if record.get("stage") in ("cleaned", "preserved"):
                continue
            owned = record.get("owned")
            if not owned:
                continue
            if ctx.preserve_reason:
                record.update({
                    "stage": "preserved", "preserve_reason": ctx.preserve_reason,
                })
                manifest.setdefault("cleanup_progress", []).append(f"preserved:{group}:{key}")
                continue
            try:
                cleanup_gate(ctx, threads=(), settle=None)
                cleanup = cleanup_owned(ctx, owned)
                if cleanup.get("ok"):
                    record.update({"stage": "cleaned", "cleanup": cleanup})
                    manifest.setdefault("cleanup_progress", []).append(f"recovery_cleaned:{group}:{key}")
                else:
                    record.update({"stage": "cleanup_failed", "cleanup": cleanup})
                    manifest.setdefault("cleanup_progress", []).append(f"cleanup_failed:{group}:{key}")
            except PreserveRequired as exc:
                ctx.mark_preserved(str(exc))
                record.update({"stage": "preserved", "preserve_reason": str(exc)})
                manifest.setdefault("cleanup_progress", []).append(f"preserved:{group}:{key}")
            except Exception as exc:
                record.update({
                    "stage": "cleanup_error",
                    "cleanup_error": f"{type(exc).__name__}: {exc}",
                })
                manifest.setdefault("cleanup_progress", []).append(f"cleanup_error:{group}:{key}")
    if hasattr(manifest, "save"):
        manifest.save()
    return manifest


def participant_logins(ctx, fixture, plan):
    participants = []
    for spec in plan:
        login = http_login(ctx.server.port, fixture["usernames"][spec["user_index"]],
                           ctx.password)
        expected_id = fixture["user_ids"][spec["user_index"]]
        if login["user_id"] != expected_id:
            raise ExperimentFailure("登录身份与夹具用户不一致")
        participants.append({
            "participant_id": spec["participant_id"],
            "user_index": spec["user_index"],
            "user_id": expected_id,
            "cookie": login["cookie"],
        })
    return participants


def run_concurrent_requests(ctx, requests_spec):
    count = len(requests_spec)
    connections = []
    for _ in range(count):
        conn = http.client.HTTPConnection(HOST, ctx.server.port, timeout=REQUEST_TIMEOUT)
        conn.connect()
        connections.append(conn)
    barrier = threading.Barrier(count, timeout=BARRIER_TIMEOUT)
    state = {"arrivals": [], "release_time": None, "barrier_broken": False}
    lock = threading.Lock()
    results = [None] * count
    threads = []
    for index, spec in enumerate(requests_spec):
        thread = threading.Thread(
            target=_worker,
            args=(connections[index], spec["cookie"], spec["payload"], barrier,
                  state, lock, index, results),
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    deadline = time.time() + THREAD_JOIN_TIMEOUT
    for thread in threads:
        thread.join(max(0.0, deadline - time.time()))
    alive = [index for index, thread in enumerate(threads) if thread.is_alive()]
    unknown = []
    settle_result = None
    if alive:
        unknown = [requests_spec[index]["participant_id"] for index in alive]
        ctx.manifest.setdefault("unknown_requests", []).extend([
            {"round": requests_spec[index]["label"], "participant_id": requests_spec[index]["participant_id"]}
            for index in alive
        ])
        ctx.manifest.save()
        settle_result = settle_server(ctx)
        for index in alive:
            threads[index].join(2.0)
    alive_remaining = [
        requests_spec[index]["participant_id"] for index in alive
        if threads[index].is_alive()
    ]
    for index, result in enumerate(results):
        if result is None:
            results[index] = {
                "sent": True, "timeout": True, "error": "unknown_result",
                "start": None, "end": None, "duration_ms": None,
                "http_status": None, "business_code": None,
                "reservation_id": None, "response_payload": None,
            }
    arrivals = list(state["arrivals"])
    released = (
        not state["barrier_broken"] and len(arrivals) == count
        and state.get("release_time") is not None
    )
    barrier_info = {
        "participants": count,
        "arrived": len(arrivals),
        "released": released,
        "timeout": bool(state["barrier_broken"]) or len(arrivals) < count,
        "first_arrival": iso(min(arrivals)) if arrivals else None,
        "last_arrival": iso(max(arrivals)) if arrivals else None,
        "release_time": iso(state["release_time"]) if state.get("release_time") else None,
    }
    return results, barrier_info, {
        "unknown": unknown, "settle": settle_result, "alive_remaining": alive_remaining,
    }


def scenario_plan(ctx, scenario, fixture):
    users = fixture["user_ids"]
    seats = fixture["seat_map"]
    day = ctx.target_day
    if scenario == "C01":
        return [
            {
                "participant_id": f"p{index:02d}", "user_index": index - 1,
                "seat": "A01", "start": at(day, 14), "end": at(day, 15),
            }
            for index in range(1, 21)
        ]
    if scenario == "C02":
        return [
            {"participant_id": "p01", "user_index": 0, "seat": "A01",
             "start": at(day, 14), "end": at(day, 15)},
            {"participant_id": "p02", "user_index": 0, "seat": "A02",
             "start": at(day, 14), "end": at(day, 15)},
        ]
    if scenario == "C03":
        return [
            {"participant_id": "p01", "user_index": 0, "seat": "A04",
             "start": at(day, 15), "end": at(day, 16)},
            {"participant_id": "p02", "user_index": 0, "seat": "A05",
             "start": at(day, 16), "end": at(day, 17)},
        ]
    if scenario == "C04":
        return [
            {"participant_id": f"p{index:02d}", "user_index": index - 1,
             "seat": SEAT_NUMBERS[index - 1], "start": at(day, 14), "end": at(day, 15)}
            for index in range(1, 6)
        ]
    if scenario == "C05":
        return [
            {"participant_id": "p01", "user_index": 0, "seat": "A01",
             "start": at(day, 14), "end": at(day, 15)},
            {"participant_id": "p02", "user_index": 1, "seat": "A01",
             "start": at(day, 15), "end": at(day, 16)},
        ]
    if scenario == "C06":
        return [
            {"participant_id": "p01", "user_index": 0, "seat": "A01",
             "start": at(day, 14), "end": at(day, 15)},
            {"participant_id": "p02", "user_index": 0, "seat": "A01",
             "start": at(day, 14), "end": at(day, 15)},
        ]
    raise ValueError(scenario)


def scenario_user_count(scenario):
    return {"C01": 20, "C02": 1, "C03": 1, "C04": 5, "C05": 2, "C06": 1}[scenario]


def collect_oracle(ctx, fixture, scenario, results, public_specs, expected_sessions):
    conn = connect(ctx.url, ctx.other_app(f"oracle-{fixture['label']}"),
                   read_only=True, repeatable=True)
    try:
        users = fixture["user_ids"]
        seats = fixture["seat_ids"]
        fixture_ids = set(fixture["fixture_reservation_ids"])
        rows = snapshot_rows(
            conn,
            "SELECT id, user_id, seat_id, start_time, end_time, status, check_in_time,"
            " check_out_time, cancelled_at, cancel_reason"
            " FROM reservations WHERE user_id = ANY(%s) OR seat_id = ANY(%s) ORDER BY id",
            (users, seats),
        )
        row_by_id = {row["id"]: row for row in rows}
        new_ids = [row["id"] for row in rows if row["id"] not in fixture_ids]
        new_active = [
            row["id"] for row in rows
            if row["id"] not in fixture_ids and row["status"] in ("BOOKED", "CHECKED_IN")
        ]
        seat_overlaps = conn.execute(
            "SELECT count(*) FROM reservations a JOIN reservations b"
            " ON a.seat_id = b.seat_id AND a.id < b.id"
            " WHERE a.seat_id = ANY(%s)"
            "   AND a.status IN ('BOOKED', 'CHECKED_IN')"
            "   AND b.status IN ('BOOKED', 'CHECKED_IN')"
            "   AND tstzrange(a.start_time, a.end_time, '[)')"
            "       && tstzrange(b.start_time, b.end_time, '[)')",
            (seats,),
        ).fetchone()[0]
        user_overlaps = conn.execute(
            "SELECT count(*) FROM reservations a JOIN reservations b"
            " ON a.user_id = b.user_id AND a.id < b.id"
            " WHERE a.user_id = ANY(%s)"
            "   AND a.status IN ('BOOKED', 'CHECKED_IN')"
            "   AND b.status IN ('BOOKED', 'CHECKED_IN')"
            "   AND tstzrange(a.start_time, a.end_time, '[)')"
            "       && tstzrange(b.start_time, b.end_time, '[)')",
            (users,),
        ).fetchone()[0]
        quota_rows = snapshot_rows(
            conn,
            "SELECT r.user_id, (r.start_time AT TIME ZONE 'Asia/Shanghai')::date AS study_day,"
            " COALESCE(SUM(CASE WHEN r.status = 'COMPLETED' THEN"
            "   GREATEST(0, FLOOR(EXTRACT(EPOCH FROM ("
            "     LEAST(r.check_out_time, r.end_time)"
            "     - GREATEST(r.check_in_time, r.start_time)))/60))"
            "   ELSE EXTRACT(EPOCH FROM (r.end_time - r.start_time))/60 END), 0) AS minutes"
            " FROM reservations r"
            " WHERE r.user_id = ANY(%s)"
            "   AND r.status IN ('BOOKED', 'CHECKED_IN', 'COMPLETED')"
            " GROUP BY 1, 2",
            (users,),
        )
        totals = {
            f"{row['user_id']}|{row['study_day'].isoformat()}": float(row["minutes"])
            for row in quota_rows
        }
        exceeded = [key for key, value in totals.items() if value > 480]
        max_minutes = max(totals.values(), default=0.0)
        target_key = f"{users[0]}|{ctx.target_day.isoformat()}"
        target_total = int(totals.get(target_key, 0))
        violations = conn.execute(
            "SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id"
            " WHERE r.user_id = ANY(%s) OR r.seat_id = ANY(%s)",
            (users, seats),
        ).fetchone()[0]
        user_state_changes = conn.execute(
            "SELECT count(*) FROM users WHERE id = ANY(%s)"
            " AND (status <> 'ACTIVE' OR restricted_until IS NOT NULL)",
            (users,),
        ).fetchone()[0]
        session_rows = snapshot_rows(
            conn, "SELECT user_id, count(*) AS total FROM sessions"
            " WHERE user_id = ANY(%s) GROUP BY user_id", (users,),
        )
        session_counts = {row["user_id"]: row["total"] for row in session_rows}
        sessions_mismatch = []
        for user_id in users:
            expected_count = expected_sessions.get(user_id, 0)
            actual_count = session_counts.get(user_id, 0)
            if actual_count != expected_count:
                sessions_mismatch.append(
                    f"user:{user_id} sessions {actual_count} != {expected_count}"
                )
        http_ids = []
        mismatches = []
        missing_in_db = []
        failed_residuals = list(sessions_mismatch)
        contract_by_index = []
        mapping_by_index = []
        success_by_id = {}
        for spec, raw in zip(public_specs, results):
            payload = raw.get("response_payload")
            status = raw.get("http_status")
            contract_errors = []
            database_result = {"ok": True, "detail": "no reservation returned"}
            if status == 201:
                contract_errors = checks.response_contract_errors(payload)
                reservation_id = raw.get("reservation_id")
                if isinstance(reservation_id, int):
                    http_ids.append(reservation_id)
                    success_by_id[reservation_id] = spec
                row = row_by_id.get(reservation_id)
                if row is None:
                    database_result = {"ok": False, "detail": "reservation missing in database"}
                    missing_in_db.append(reservation_id)
                else:
                    mapping_errors = checks.verify_http_db_mapping(payload, row, spec["user_id"])
                    if mapping_errors:
                        database_result = {"ok": False, "detail": ";".join(mapping_errors)}
                        mismatches.extend(f"{reservation_id}:{item}" for item in mapping_errors)
                    else:
                        database_result = {
                            "ok": True, "detail": f"matched reservation {reservation_id}",
                        }
            elif status == 409:
                if not isinstance(payload, dict) or payload.get("code") != raw.get("business_code"):
                    database_result = {"ok": False, "detail": "conflict error payload mismatch"}
                elif "id" in payload:
                    database_result = {"ok": False, "detail": "conflict payload contains id"}
            contract_by_index.append(contract_errors)
            mapping_by_index.append(database_result)
        http_id_set = set(http_ids)
        unmatched_db_rows = [rid for rid in new_ids if rid not in http_id_set]
        if http_id_set != set(new_ids):
            for rid in new_ids:
                if rid not in http_id_set:
                    failed_residuals.append(f"unexpected new reservation {rid}")
            new_id_set = set(new_ids)
            for rid in http_ids:
                if rid not in new_id_set:
                    failed_residuals.append(f"http reservation {rid} missing from new rows")
        for rid in new_ids:
            row = row_by_id[rid]
            if row["status"] != "BOOKED":
                failed_residuals.append(f"new reservation {rid} status {row['status']}")
        audit_rows = owned_audit_rows(conn, fixture, [row["id"] for row in rows])
        fixture_rows = []
        fixture_by_table = {}
        fixture_mismatches = []
        for item in audit_rows:
            if item["reason"] == FIXTURE_REASON and item["operator_id"] is None:
                fixture_rows.append(item)
                fixture_by_table[item["table_name"]] = (
                    fixture_by_table.get(item["table_name"], 0) + 1
                )
                if item["operation"] != "INSERT":
                    fixture_mismatches.append(
                        f"fixture audit op {item['operation']} id={item['id']}"
                    )
        expected_fixture_counts = {
            "study_rooms": 1, "seats": 6, "room_schedules": 7,
            "reservations": len(fixture["fixture_reservation_ids"]),
        }
        for table, expected_count in expected_fixture_counts.items():
            if fixture_by_table.get(table, 0) != expected_count:
                fixture_mismatches.append(
                    f"fixture audit {table} {fixture_by_table.get(table, 0)} != {expected_count}"
                )
        extra_fixture_tables = set(fixture_by_table) - set(expected_fixture_counts)
        if extra_fixture_tables:
            fixture_mismatches.append(f"fixture audit tables {sorted(extra_fixture_tables)}")
        new_texts = {str(value) for value in new_ids}
        competition_rows = [
            item for item in audit_rows
            if item["operation"] == "INSERT" and item["table_name"] == "reservations"
            and item["reason"] == STUDENT_REASON
            and item["record_id"] in new_texts
        ]
        accounted = {item["id"] for item in fixture_rows + competition_rows}
        unexpected_rows = [item for item in audit_rows if item["id"] not in accounted]
        competition_by_record = {}
        for item in competition_rows:
            competition_by_record.setdefault(item["record_id"], []).append(item)
        expected_whitelist = {
            "user_id", "seat_id", "start_time", "end_time", "status",
            "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
        }
        missing_audit = []
        duplicate_audit = []
        competition_mismatches = []
        winner_audit_ok = {}
        for reservation_id in http_ids:
            items = competition_by_record.get(str(reservation_id), [])
            spec = success_by_id.get(reservation_id)
            if not items:
                missing_audit.append(reservation_id)
                winner_audit_ok[reservation_id] = False
                continue
            if len(items) > 1:
                duplicate_audit.append(reservation_id)
                winner_audit_ok[reservation_id] = False
                continue
            item = items[0]
            errors = []
            if spec is None or item["operator_id"] != spec["user_id"]:
                errors.append(f"operator_id {item['operator_id']}")
            if item["reason"] != STUDENT_REASON:
                errors.append(f"reason {item['reason']}")
            if item["old_data"] is not None:
                errors.append("old_data not null")
            new_data = item["new_data"]
            row = row_by_id.get(reservation_id)
            if not isinstance(new_data, dict):
                errors.append("new_data missing")
            else:
                if set(new_data) != expected_whitelist:
                    errors.append(f"new_data keys {sorted(new_data)}")
                if row is not None:
                    if new_data.get("user_id") != row["user_id"]:
                        errors.append("new_data user_id")
                    if new_data.get("seat_id") != row["seat_id"]:
                        errors.append("new_data seat_id")
                    if new_data.get("status") != row["status"]:
                        errors.append("new_data status")
                    for field in ("start_time", "end_time"):
                        try:
                            payload_time = datetime.fromisoformat(
                                str(new_data.get(field)).replace("Z", "+00:00")
                            )
                            if payload_time.astimezone(timezone.utc) != row[field].astimezone(timezone.utc):
                                errors.append(f"new_data {field}")
                        except Exception:
                            errors.append(f"new_data {field} invalid")
                    for field in ("check_in_time", "check_out_time", "cancelled_at", "cancel_reason"):
                        if new_data.get(field) is not None:
                            errors.append(f"new_data {field} not null")
            if errors:
                competition_mismatches.append(f"{reservation_id}:{';'.join(errors)}")
                winner_audit_ok[reservation_id] = False
            else:
                winner_audit_ok[reservation_id] = True
        competition_extra = sorted(
            {item["record_id"] for item in competition_rows} - new_texts
        )
        request_public = []
        for index, (spec, raw) in enumerate(zip(public_specs, results)):
            status = raw.get("http_status")
            reservation_id = raw.get("reservation_id") if status == 201 else None
            if status == 201:
                audit_ok = winner_audit_ok.get(reservation_id, False)
                audit_detail = (
                    "single matching creation audit" if audit_ok else "creation audit mismatch"
                )
            elif status == 409:
                audit_ok = (not unexpected_rows) and (not competition_extra)
                audit_detail = (
                    "no creation audit residual" if audit_ok else "residual creation audit"
                )
            else:
                audit_ok = True
                audit_detail = "unexpected status not applicable"
            request_public.append({
                "participant_id": spec["participant_id"],
                "sent": raw.get("sent"),
                "timeout": raw.get("timeout"),
                "error": raw.get("error"),
                "start": raw.get("start"),
                "end": raw.get("end"),
                "duration_ms": raw.get("duration_ms"),
                "http_status": status,
                "business_code": raw.get("business_code"),
                "reservation_id": reservation_id,
                "contract_errors": contract_by_index[index],
                "database_result": mapping_by_index[index],
                "audit_result": {"ok": audit_ok, "detail": audit_detail},
            })
        facts = {
            "new_reservation_ids": new_ids,
            "new_active_count": len(new_active),
            "seat_overlap_pairs": seat_overlaps,
            "user_overlap_pairs": user_overlaps,
            "quota": {
                "max_minutes": max_minutes,
                "target_total": target_total,
                "exceeded": exceeded,
                "by_key": totals,
            },
            "mapping": {
                "http_db_mismatches": mismatches,
                "missing_in_db": missing_in_db,
                "unmatched_db_rows": unmatched_db_rows,
                "failed_residuals": failed_residuals,
            },
            "side_effects": {
                "violations": violations,
                "user_state_changes": user_state_changes,
            },
        }
        owned_audit_ids = []
        for item in competition_rows:
            try:
                record_reservation = int(item["record_id"])
            except (TypeError, ValueError):
                continue
            owner_spec = success_by_id.get(record_reservation)
            if (
                owner_spec is not None
                and item["operator_id"] == owner_spec["user_id"]
                and item["reason"] == STUDENT_REASON
                and item["operation"] == "INSERT"
            ):
                owned_audit_ids.append(item["id"])
        owned_audit_ids = sorted(set(owned_audit_ids))
        audit_facts = {
            "fixture": {
                "actual": len(fixture_rows),
                "mismatches": fixture_mismatches,
            },
            "competition": {
                "actual": len(competition_rows),
                "mismatches": competition_mismatches,
                "missing_ids": missing_audit,
                "duplicate_ids": duplicate_audit,
                "extra_ids": competition_extra,
                "owned_audit_ids": owned_audit_ids,
            },
            "unexpected": {
                "count": len(unexpected_rows),
                "details": [
                    f"{item['id']}:{item['operation']}:{item['table_name']}:{item['record_id']}:{item['reason']}"
                    for item in unexpected_rows[:20]
                ],
            },
        }
        conn.rollback()
        return facts, audit_facts, request_public, row_by_id
    finally:
        conn.close()


def run_black_box_round(ctx, scenario, round_no):
    label = short_label(scenario, round_no)
    entry = {
        "key": label, "scenario": scenario, "round": round_no,
        "stage": "starting", "fixture": None, "verdict": "FAIL",
        "failures": [], "cleanup_result": None,
    }
    ctx.manifest.setdefault("rounds", {})[label] = json_ready(entry)
    ctx.manifest.save()
    fixture = None
    owned = None
    settle_result = None

    def persist_owned():
        if owned is not None:
            entry["owned"] = owned
            ctx.manifest["rounds"][label]["owned"] = json_ready(owned)
            ctx.manifest.save()

    try:
        fixture = create_fixture(
            ctx, label, scenario_user_count(scenario),
            pre_c03=(scenario == "C03"),
        )
        entry["fixture"] = fixture
        owned = build_owned(fixture)
        persist_owned()
        ctx.manifest["rounds"][label]["fixture_created"] = True
        ctx.manifest.save()
        plan = scenario_plan(ctx, scenario, fixture)
        participants = participant_logins(ctx, fixture, plan)
        owned["sessions_expected"] = len(participants)
        persist_owned()
        expected_sessions = {}
        for participant in participants:
            expected_sessions[participant["user_id"]] = (
                expected_sessions.get(participant["user_id"], 0) + 1
            )
        public_specs = []
        request_specs = []
        for participant, spec in zip(participants, plan):
            payload = {
                "seat_id": fixture["seat_map"][spec["seat"]],
                "start_time": spec["start"].isoformat(),
                "end_time": spec["end"].isoformat(),
            }
            public_specs.append({
                "participant_id": participant["participant_id"],
                "user_id": participant["user_id"],
                "user_index": participant["user_index"],
            })
            request_specs.append({
                "participant_id": participant["participant_id"],
                "label": label,
                "cookie": participant["cookie"],
                "payload": payload,
            })
        results, barrier_info, join_info = run_concurrent_requests(ctx, request_specs)
        if join_info.get("alive_remaining"):
            ctx.mark_preserved(
                "worker thread still alive: " + ",".join(join_info["alive_remaining"])
            )
            raise CleanupBlocked(ctx.preserve_reason)
        if join_info.get("settle") is not None:
            require_settled(ctx, join_info["settle"])
        sequential = None
        if scenario == "C06":
            successes = [
                (index, raw) for index, raw in enumerate(results)
                if raw.get("http_status") == 201 and isinstance(raw.get("reservation_id"), int)
            ]
            if len(successes) == 1:
                index, _ = successes[0]
                before_conn = connect(ctx.url, ctx.other_app(f"repeat-{label}"))
                try:
                    before_max = before_conn.execute(
                        "SELECT COALESCE(max(id), 0) FROM audit_logs"
                    ).fetchone()[0]
                    before_conn.rollback()
                finally:
                    before_conn.close()
                repeat = http_post_once(
                    ctx.server.port, participants[index]["cookie"],
                    request_specs[index]["payload"],
                )
                after_conn = connect(ctx.url, ctx.other_app(f"repeat2-{label}"))
                try:
                    new_audits = after_conn.execute(
                        "SELECT count(*) FROM audit_logs WHERE id > %s"
                        " AND operator_id = ANY(%s)",
                        (before_max, fixture["user_ids"]),
                    ).fetchone()[0]
                    after_conn.rollback()
                finally:
                    after_conn.close()
                sequential = {
                    "status": repeat.get("http_status"),
                    "business_code": repeat.get("business_code"),
                    "reservation_id": (
                        repeat.get("reservation_id") if repeat.get("http_status") == 201 else None
                    ),
                    "new_reservation_id": (
                        repeat.get("reservation_id") if repeat.get("http_status") == 201 else None
                    ),
                    "new_audit_created": int(new_audits),
                    "timeout": bool(repeat.get("timeout")),
                    "error": repeat.get("error"),
                }
            else:
                sequential = {"missing_winner": True}
        active_now = server_active_rows(ctx)
        settle_result = None
        if active_now:
            settle_result = settle_server(ctx)
            require_settled(ctx, settle_result)
        facts, audit_facts, request_public, row_by_id = collect_oracle(
            ctx, fixture, scenario, results, public_specs, expected_sessions,
        )
        owned["request_reservation_ids"] = sorted(
            int(raw["reservation_id"]) for raw in results
            if raw.get("http_status") == 201 and isinstance(raw.get("reservation_id"), int)
        )
        owned["generated_audit_ids"] = sorted(
            int(value) for value in
            audit_facts["competition"].get("owned_audit_ids", [])
        )
        persist_owned()
        extra = {"sequential_repeat": sequential} if scenario == "C06" else None
        verdict = checks.evaluate_round(
            scenario, barrier_info, request_public, facts, audit_facts, extra,
        )
        settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
        cleanup = cleanup_owned(ctx, owned)
        for record in request_public:
            record["cleanup_result"] = {
                "ok": cleanup["ok"],
                "detail": (
                    f"owned deleted reservations={cleanup['deleted']['reservations']}"
                    f" residual={sum(cleanup['residual'].values())}"
                    f" audit_residual={cleanup['audit_residual']}"
                ),
            }
        public_records = []
        policy = checks.EXPECTED_POLICY[scenario]
        expected_text = (
            f"{scenario} 期望 201={policy['status_201']}、409={policy['status_409']}"
            f"、409 codes={sorted(policy['allowed_409_codes'])}"
        )
        for record in request_public:
            request_ok = (
                (record.get("database_result") or {}).get("ok", False)
                and (record.get("audit_result") or {}).get("ok", False)
                and not record.get("contract_errors")
            )
            request_verdict = verdict["verdict"] if request_ok else "FAIL"
            public_records.append({
                "run_id": ctx.run_id,
                "scenario": scenario,
                "round": round_no,
                "participant_id": record["participant_id"],
                "request_start": iso(record["start"]),
                "request_end": iso(record["end"]),
                "duration_ms": record["duration_ms"],
                "sent": record["sent"],
                "timeout": record["timeout"],
                "error": record["error"],
                "http_status": record["http_status"],
                "business_code": record["business_code"],
                "reservation_id": record["reservation_id"],
                "expected_result": expected_text,
                "database_result": record["database_result"],
                "audit_result": record["audit_result"],
                "cleanup_result": record["cleanup_result"],
                "verdict": request_verdict,
            })
        final_failures = list(verdict["failures"])
        if not cleanup["ok"]:
            final_failures.append("cleanup verification failed")
        if settle_result is not None:
            final_failures.append("server settle irregular")
        if join_info["unknown"]:
            final_failures.append("unknown requests:" + ",".join(join_info["unknown"]))
        entry.update({
            "stage": "finished",
            "verdict": "PASS" if not final_failures else "FAIL",
            "failures": final_failures,
            "barrier": barrier_info,
            "concurrency": verdict["metrics"],
            "threshold": checks.THRESHOLDS[scenario],
            "requests": public_records,
            "db_facts": facts,
            "audit_facts": audit_facts,
            "sequential_repeat": sequential,
            "cleanup_result": cleanup,
            "join": join_info,
            "settle": settle_result,
            "owned": owned,
        })
        ctx.manifest["rounds"][label].update({
            "stage": "cleaned",
            "verdict": entry["verdict"],
            "requests": [
                {
                    "participant_id": item["participant_id"],
                    "http_status": item["http_status"],
                    "business_code": item["business_code"],
                    "reservation_id": item["reservation_id"],
                    "verdict": item["verdict"],
                }
                for item in public_records
            ],
            "cleanup": {
                "ok": cleanup["ok"], "residual": cleanup["residual"],
                "audit_residual": cleanup["audit_residual"],
                "conflicts": cleanup.get("conflicts", []),
            },
            "owned": json_ready(owned),
            "confirmed_commits": sorted(
                item["reservation_id"] for item in public_records
                if item["reservation_id"] is not None
            ),
        })
        ctx.report["rounds"].append(entry)
        ctx.manifest.save()
        return entry
    except PreserveRequired as exc:
        ctx.mark_preserved(str(exc))
        record = ctx.manifest["rounds"].setdefault(label, {})
        if owned is not None:
            record["owned"] = json_ready(owned)
            entry["owned"] = owned
        record.update({
            "stage": "preserved", "preserve_reason": str(exc), "verdict": "FAIL",
        })
        entry.update({"stage": "preserved", "verdict": "FAIL", "failures": [f"preserved: {exc}"]})
        if entry not in ctx.report.get("rounds", []):
            ctx.report.setdefault("rounds", []).append(entry)
        ctx.manifest.save()
        raise
    except Exception as exc:
        ctx.manifest["rounds"].setdefault(label, {})
        record = ctx.manifest["rounds"][label]
        if owned is not None and record.get("stage") != "cleaned":
            if record.get("stage") != "preserved":
                try:
                    settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
                    cleanup = cleanup_owned(ctx, owned)
                    if cleanup.get("ok"):
                        record.update({
                            "stage": "cleaned", "verdict": "FAIL", "cleanup": cleanup,
                            "owned": json_ready(owned),
                            "original_error": f"{type(exc).__name__}: {exc}",
                        })
                    else:
                        record.update({
                            "stage": "cleanup_failed", "cleanup": cleanup,
                            "owned": json_ready(owned),
                            "original_error": f"{type(exc).__name__}: {exc}",
                        })
                except PreserveRequired as guard_exc:
                    ctx.mark_preserved(str(guard_exc))
                    record.update({
                        "stage": "preserved", "preserve_reason": str(guard_exc),
                        "owned": json_ready(owned),
                        "original_error": f"{type(exc).__name__}: {exc}",
                    })
                    entry.update({
                        "stage": "preserved", "verdict": "FAIL",
                        "failures": [f"preserved: {guard_exc}"],
                        "owned": owned,
                    })
                    if entry not in ctx.report.get("rounds", []):
                        ctx.report.setdefault("rounds", []).append(entry)
                    ctx.manifest.save()
                    raise guard_exc from exc
                except Exception as cleanup_exc:
                    record.update({
                        "stage": "cleanup_error",
                        "cleanup_error": f"{type(cleanup_exc).__name__}: {cleanup_exc}",
                        "owned": json_ready(owned),
                        "original_error": f"{type(exc).__name__}: {exc}",
                    })
                    ctx.manifest.save()
                    raise cleanup_exc from exc
                ctx.manifest.save()
        raise


def mech_plan(name, fixture):
    day = fixture["_day"]
    if name.startswith("B01"):
        return {
            "users": [0, 1],
            "holder_user": 0, "http_user": 1,
            "holder_steps": "insert",
            "holder_seat": "A01", "holder_start": at(day, 14), "holder_end": at(day, 15),
            "http_seat": "A01", "http_start": at(day, 14), "http_end": at(day, 15),
            "wait": True,
            "release": "commit" if name.endswith("COMMIT") else "rollback",
        }
    if name.startswith("B02"):
        return {
            "users": [0],
            "holder_user": 0, "http_user": 0,
            "holder_steps": "insert",
            "holder_seat": "A04", "holder_start": at(day, 15), "holder_end": at(day, 16),
            "http_seat": "A05", "http_start": at(day, 16), "http_end": at(day, 17),
            "wait": True,
            "release": "commit" if name.endswith("COMMIT") else "rollback",
        }
    if name == "B03":
        return {
            "users": [0],
            "holder_user": 0, "http_user": 0,
            "holder_steps": "insert",
            "holder_seat": "A01", "holder_start": at(day, 14), "holder_end": at(day, 15),
            "http_seat": "A02", "http_start": at(day, 14), "http_end": at(day, 15),
            "wait": True, "release": "commit",
        }
    if name == "B04":
        return {
            "users": [0, 1],
            "holder_user": 0, "http_user": 1,
            "holder_steps": "insert",
            "holder_seat": "A01", "holder_start": at(day, 14), "holder_end": at(day, 15),
            "http_seat": "A01", "http_start": at(day, 15), "http_end": at(day, 16),
            "wait": False, "release": "commit",
        }
    if name == "B05A":
        return {
            "users": [0, 1],
            "holder_user": 0, "http_user": 1,
            "holder_steps": "share_locks",
            "holder_seat": "A01",
            "http_seat": "A02", "http_start": at(day, 14), "http_end": at(day, 15),
            "wait": False, "release": "commit",
        }
    if name == "B05B":
        return {
            "users": [0, 1],
            "holder_user": 0, "http_user": 1,
            "holder_steps": "share_locks",
            "holder_seat": "A01",
            "http_seat": "A01", "http_start": at(day, 14), "http_end": at(day, 15),
            "wait": False, "release": "commit",
        }
    raise ValueError(name)


def run_mechanism_round(ctx, name, round_no):
    label = f"{name.lower()}r{round_no:02d}"
    entry = {
        "key": label, "mechanism": name, "round": round_no,
        "stage": "starting", "verdict": "FAIL", "failures": [],
    }
    ctx.manifest.setdefault("mechanisms", {})[label] = json_ready(entry)
    ctx.manifest.save()
    fixture = None
    owned = None
    holder = None
    thread = None
    settle_result = None

    def persist_owned():
        if owned is not None:
            entry["owned"] = owned
            ctx.manifest["mechanisms"][label]["owned"] = json_ready(owned)
            ctx.manifest.save()

    try:
        fixture = create_fixture(
            ctx, label, 2, pre_c03=name.startswith("B02"),
        )
        fixture["_day"] = ctx.target_day
        owned = build_owned(fixture)
        persist_owned()
        ctx.manifest["mechanisms"][label]["fixture_created"] = True
        ctx.manifest.save()
        plan = mech_plan(name, fixture)
        usernames = fixture["usernames"]
        login_user_index = plan["http_user"]
        login = http_login(
            ctx.server.port, usernames[login_user_index], ctx.password,
        )
        if login["user_id"] != fixture["user_ids"][login_user_index]:
            raise ExperimentFailure("机制实验登录身份不匹配")
        owned["sessions_expected"] = 1
        persist_owned()
        payload = {
            "seat_id": fixture["seat_map"][plan["http_seat"]],
            "start_time": plan["http_start"].isoformat(),
            "end_time": plan["http_end"].isoformat(),
        }
        ctx.hold_sequence += 1
        holder = connect(ctx.url, ctx.other_app(f"holder{ctx.hold_sequence}"))
        holder_pid = holder.execute("SELECT pg_backend_pid()").fetchone()[0]
        lock_order = []
        holder_steps = plan["holder_steps"]
        if holder_steps == "insert":
            bind_student(holder, fixture["user_ids"][plan["holder_user"]])
            holder.execute(
                "SELECT id, status, restricted_until FROM users WHERE id = %s FOR UPDATE",
                (fixture["user_ids"][plan["holder_user"]],),
            )
            lock_order.append("users_for_update")
            holder_reservation_id = holder.execute(
                "INSERT INTO reservations"
                " (user_id, seat_id, start_time, end_time, status)"
                " VALUES (%s, %s, %s, %s, 'BOOKED') RETURNING id",
                (
                    fixture["user_ids"][plan["holder_user"]],
                    fixture["seat_map"][plan["holder_seat"]],
                    plan["holder_start"], plan["holder_end"],
                ),
            ).fetchone()[0]
            lock_order.append("insert_reservation")
        else:
            holder_reservation_id = None
            holder.execute(
                "SELECT id, status FROM study_rooms WHERE id = %s FOR SHARE",
                (fixture["room_ids"][0],),
            )
            lock_order.append("room_for_share")
            holder.execute(
                "SELECT id, room_id, status FROM seats WHERE id = %s FOR SHARE",
                (fixture["seat_map"][plan["holder_seat"]],),
            )
            lock_order.append("seat_for_share")
        http_result = {}
        thread = threading.Thread(
            target=lambda: http_result.update(
                http_post_once(ctx.server.port, login["cookie"], payload)
            ),
            daemon=True,
        )
        thread.start()
        lock_evidence = None
        observe_timeout = False
        holder_still_open_at_response = False
        if plan["wait"]:
            observer = connect(ctx.url, ctx.other_app(f"obs-{label}"), autocommit=True)
            try:
                deadline = time.time() + LOCK_OBSERVE_TIMEOUT
                while time.time() < deadline:
                    rows = observer.execute(
                        "SELECT pid, wait_event_type, wait_event, pg_blocking_pids(pid)"
                        " FROM pg_stat_activity"
                        " WHERE datname = current_database() AND application_name = %s"
                        "   AND pid <> pg_backend_pid()",
                        (ctx.app_name,),
                    ).fetchall()
                    for pid, wait_type, wait_event, blocking in rows:
                        if wait_type == "Lock" and holder_pid in (blocking or []):
                            locks = observer.execute(
                                "SELECT locktype, mode,"
                                " COALESCE(transactionid::text, '') AS transactionid,"
                                " COALESCE(relation::regclass::text, '') AS relation,"
                                " COALESCE(virtualtransaction, '') AS virtualtransaction"
                                " FROM pg_locks WHERE pid = %s AND NOT granted"
                                " ORDER BY locktype, mode",
                                (pid,),
                            ).fetchall()
                            lock_evidence = {
                                "proven": True,
                                "waiter_pid": pid,
                                "blocker_pid": holder_pid,
                                "blocking_pids": list(blocking or []),
                                "wait_event_type": wait_type,
                                "wait_event": wait_event,
                                "locks": [
                                    {
                                        "locktype": item[0], "mode": item[1],
                                        "transactionid": item[2] or None,
                                        "relation": item[3] or None,
                                        "virtualtransaction": item[4] or None,
                                    }
                                    for item in locks
                                ],
                            }
                            break
                    if lock_evidence is not None:
                        break
                    time.sleep(POLL_INTERVAL)
                if lock_evidence is None:
                    observe_timeout = True
            finally:
                observer.close()
            if plan["release"] == "commit":
                holder.commit()
            else:
                holder.rollback()
            holder_still_open_at_response = False
        else:
            thread.join(LOCK_OBSERVE_TIMEOUT + REQUEST_TIMEOUT)
            if thread.is_alive():
                holder_still_open_at_response = False
            else:
                holder_still_open_at_response = True
            if plan["release"] == "commit":
                holder.commit()
            else:
                holder.rollback()
        thread.join(REQUEST_TIMEOUT + 5.0)
        if plan["wait"] and not thread.is_alive() and not observe_timeout:
            holder_still_open_at_response = False
        if holder is not None:
            try:
                holder.close()
            except Exception:
                pass
            holder = None
        if thread.is_alive():
            ctx.mark_preserved("mechanism worker thread still alive")
            raise CleanupBlocked(ctx.preserve_reason)
        if http_result.get("timeout") or http_result.get("error"):
            http_result.setdefault("sent", True)
            http_result.setdefault("http_status", None)
        holder_created = holder_steps == "insert" and plan["release"] == "commit"
        http_created = (
            http_result.get("http_status") == 201
            and isinstance(http_result.get("reservation_id"), int)
        )
        owned["controlled_reservation_ids"] = (
            [int(holder_reservation_id)] if holder_created and holder_reservation_id else []
        )
        owned["request_reservation_ids"] = (
            [int(http_result.get("reservation_id"))] if http_created else []
        )
        persist_owned()
        active_now = server_active_rows(ctx)
        settle_result = None
        if active_now:
            settle_result = settle_server(ctx)
            require_settled(ctx, settle_result)
        oracle = connect(ctx.url, ctx.other_app(f"moracle-{label}"),
                         read_only=True, repeatable=True)
        try:
            users = fixture["user_ids"]
            seats = fixture["seat_ids"]
            rows = snapshot_rows(
                oracle,
                "SELECT id, user_id, seat_id, start_time, end_time, status"
                " FROM reservations WHERE user_id = ANY(%s) OR seat_id = ANY(%s) ORDER BY id",
                (users, seats),
            )
            active_ids = {
                row["id"] for row in rows if row["status"] in ("BOOKED", "CHECKED_IN")
            }
            http_id = http_result.get("reservation_id")
            active_rows = len(active_ids)
            holder_row_active = bool(holder_reservation_id in active_ids)
            http_row_active = bool(http_id in active_ids)
            quota_rows = snapshot_rows(
                oracle,
                "SELECT COALESCE(SUM(EXTRACT(EPOCH FROM (end_time - start_time))/60), 0)"
                " FROM reservations WHERE user_id = %s"
                "   AND status IN ('BOOKED', 'CHECKED_IN')"
                "   AND (start_time AT TIME ZONE 'Asia/Shanghai')::date = %s",
                (users[0], ctx.target_day),
            )
            target_minutes = int(quota_rows[0]["coalesce"])
            all_ids = [row["id"] for row in rows]
            audit_rows = owned_audit_rows(oracle, fixture, all_ids)
            fixture_rows = [
                item for item in audit_rows
                if item["reason"] == FIXTURE_REASON and item["operator_id"] is None
            ]
            insert_rows = [
                item for item in audit_rows
                if item["operation"] == "INSERT" and item["table_name"] == "reservations"
                and item["reason"] == STUDENT_REASON
                and item["operator_id"] is not None
                and item["record_id"] in {str(value) for value in all_ids}
            ]
            accounted = {item["id"] for item in fixture_rows + insert_rows}
            other_residual = len([item for item in audit_rows if item["id"] not in accounted])
            owned_generated_ids = []
            for item in insert_rows:
                if (
                    owned["controlled_reservation_ids"]
                    and item["record_id"] == str(owned["controlled_reservation_ids"][0])
                    and item["operator_id"] == users[plan["holder_user"]]
                ):
                    owned_generated_ids.append(item["id"])
                elif (
                    owned["request_reservation_ids"]
                    and item["record_id"] == str(owned["request_reservation_ids"][0])
                    and item["operator_id"] == users[plan["http_user"]]
                ):
                    owned_generated_ids.append(item["id"])
            owned["generated_audit_ids"] = sorted(set(owned_generated_ids))
            owned["sessions_expected"] = 1
            persist_owned()
            expected_insert_audits = int(holder_created) + int(http_created)
            db_facts = {
                "active_count": active_rows,
                "holder_row_active": holder_row_active,
                "http_row_active": http_row_active,
                "target_daily_minutes": target_minutes,
                "reservation_insert_audits": len(insert_rows),
                "expected_insert_audits": expected_insert_audits,
                "other_audit_residual": other_residual,
            }
            oracle.rollback()
        finally:
            oracle.close()
        observation = {
            "name": name,
            "lock": lock_evidence,
            "holder": {
                "lock_order": lock_order,
                "release_action": plan["release"],
                "still_open_at_response": holder_still_open_at_response,
            },
            "http": {
                "sent": bool(http_result.get("sent")),
                "timeout": bool(http_result.get("timeout")),
                "error": http_result.get("error"),
                "status": http_result.get("http_status"),
                "business_code": http_result.get("business_code"),
                "reservation_id": (
                    http_result.get("reservation_id")
                    if http_result.get("http_status") == 201 else None
                ),
            },
            "db": db_facts,
            "observe_timeout": observe_timeout,
            "holder_pid": holder_pid,
            "holder_reservation_id": holder_reservation_id,
        }
        verdict = checks.evaluate_mechanism(name, observation)
        settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
        cleanup = cleanup_owned(ctx, owned)
        failures = list(verdict["failures"])
        if not cleanup["ok"]:
            failures.append("cleanup verification failed")
        entry.update({
            "stage": "finished",
            "verdict": "PASS" if not failures else "FAIL",
            "failures": failures,
            "observation": observation,
            "http": public_http_summary(ctx, label, "p01", http_result, "PASS"),
            "cleanup_result": cleanup,
            "owned": owned,
        })
        ctx.manifest["mechanisms"][label].update({
            "stage": "cleaned", "verdict": entry["verdict"],
            "owned": json_ready(owned),
            "cleanup": {
                "ok": cleanup["ok"], "residual": cleanup["residual"],
                "audit_residual": cleanup["audit_residual"],
                "conflicts": cleanup.get("conflicts", []),
            },
        })
        ctx.report["mechanisms"].append(entry)
        ctx.manifest.save()
        return entry
    except PreserveRequired as exc:
        ctx.mark_preserved(str(exc))
        record = ctx.manifest["mechanisms"].setdefault(label, {})
        if owned is not None:
            record["owned"] = json_ready(owned)
            entry["owned"] = owned
        record.update({
            "stage": "preserved", "preserve_reason": str(exc), "verdict": "FAIL",
        })
        entry.update({"stage": "preserved", "verdict": "FAIL", "failures": [f"preserved: {exc}"]})
        if entry not in ctx.report.get("mechanisms", []):
            ctx.report.setdefault("mechanisms", []).append(entry)
        ctx.manifest.save()
        raise
    except Exception as exc:
        ctx.manifest["mechanisms"].setdefault(label, {})
        record = ctx.manifest["mechanisms"][label]
        if owned is not None and record.get("stage") != "cleaned":
            if record.get("stage") != "preserved":
                try:
                    settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
                    cleanup = cleanup_owned(ctx, owned)
                    if cleanup.get("ok"):
                        record.update({
                            "stage": "cleaned", "verdict": "FAIL", "cleanup": cleanup,
                            "owned": json_ready(owned),
                            "original_error": f"{type(exc).__name__}: {exc}",
                        })
                    else:
                        record.update({
                            "stage": "cleanup_failed", "cleanup": cleanup,
                            "owned": json_ready(owned),
                            "original_error": f"{type(exc).__name__}: {exc}",
                        })
                except PreserveRequired as guard_exc:
                    ctx.mark_preserved(str(guard_exc))
                    record.update({
                        "stage": "preserved", "preserve_reason": str(guard_exc),
                        "owned": json_ready(owned),
                        "original_error": f"{type(exc).__name__}: {exc}",
                    })
                    entry.update({
                        "stage": "preserved", "verdict": "FAIL",
                        "failures": [f"preserved: {guard_exc}"],
                        "owned": owned,
                    })
                    if entry not in ctx.report.get("mechanisms", []):
                        ctx.report.setdefault("mechanisms", []).append(entry)
                    ctx.manifest.save()
                    raise guard_exc from exc
                except Exception as cleanup_exc:
                    record.update({
                        "stage": "cleanup_error",
                        "cleanup_error": f"{type(cleanup_exc).__name__}: {cleanup_exc}",
                        "owned": json_ready(owned),
                        "original_error": f"{type(exc).__name__}: {exc}",
                    })
                    ctx.manifest.save()
                    raise cleanup_exc from exc
                ctx.manifest.save()
        raise
    finally:
        if holder is not None:
            try:
                holder.rollback()
            except Exception:
                pass
            try:
                holder.close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(2.0)


def public_http_summary(ctx, label, participant_id, raw, verdict):
    return {
        "run_id": ctx.run_id,
        "scenario": label,
        "round": None,
        "participant_id": participant_id,
        "request_start": iso(raw.get("start")),
        "request_end": iso(raw.get("end")),
        "duration_ms": raw.get("duration_ms"),
        "sent": raw.get("sent"),
        "timeout": raw.get("timeout"),
        "error": raw.get("error"),
        "http_status": raw.get("http_status"),
        "business_code": raw.get("business_code"),
        "reservation_id": raw.get("reservation_id"),
        "expected_result": "mechanism controlled request",
        "database_result": {"ok": True, "detail": "recorded in observation"},
        "audit_result": {"ok": True, "detail": "recorded in observation"},
        "cleanup_result": {"ok": True, "detail": "recorded in entry"},
        "verdict": verdict,
    }


def snapshot_other(ctx, owned, reservation_ids):
    conn = connect(ctx.url, ctx.other_app("othersnap"), read_only=True, repeatable=True)
    try:
        users = owned["user_ids"]
        rooms = owned["room_ids"]
        seats = owned["seat_ids"]
        data = {
            "users": snapshot_rows(conn, "SELECT * FROM users WHERE id = ANY(%s) ORDER BY id", (users,)),
            "rooms": snapshot_rows(conn, "SELECT * FROM study_rooms WHERE id = ANY(%s) ORDER BY id", (rooms,)),
            "seats": snapshot_rows(conn, "SELECT * FROM seats WHERE room_id = ANY(%s) ORDER BY id", (rooms,)),
            "schedules": snapshot_rows(conn, "SELECT * FROM room_schedules WHERE room_id = ANY(%s) ORDER BY room_id, weekday", (rooms,)),
            "reservations": snapshot_rows(conn, "SELECT * FROM reservations WHERE id = ANY(%s) ORDER BY id", (reservation_ids,)),
            "audits": owned_audit_rows(conn, owned, reservation_ids),
        }
        conn.rollback()
    finally:
        conn.close()
    payload = json.dumps(json_ready(data), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest(), data


def run_isolation_check(ctx):
    main_owned = None
    other_owned = None
    entry = {"stage": "starting", "verdict": "FAIL", "preserved": False}
    ctx.manifest["isolation_check"] = entry
    ctx.manifest.setdefault("isolation_checks", {})
    ctx.manifest.save()
    try:
        other_fixture = create_fixture(ctx, "other", 1, reason=OTHER_REASON)
        other_owned = build_owned(other_fixture)
        other_conn = connect(ctx.url, ctx.other_app("other-res"))
        try:
            bind_system(other_conn, OTHER_REASON)
            other_reservation = other_conn.execute(
                "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)"
                " VALUES (%s, %s, %s, %s, 'BOOKED') RETURNING id",
                (
                    other_owned["user_ids"][0], other_owned["seat_ids"][0],
                    at(ctx.target_day, 10), at(ctx.target_day, 11),
                ),
            ).fetchone()[0]
            other_audit = other_conn.execute(
                "SELECT id FROM audit_logs WHERE table_name = 'reservations'"
                " AND record_id = %s AND operation = 'INSERT' AND operator_id IS NULL"
                " AND reason = %s ORDER BY id",
                (str(other_reservation), OTHER_REASON),
            ).fetchall()
            if len(other_audit) != 1:
                raise ExperimentFailure(f"他会话预约审计数量异常 {len(other_audit)}")
            other_conn.commit()
        except Exception:
            other_conn.rollback()
            raise
        finally:
            other_conn.close()
        other_owned["controlled_reservation_ids"] = [int(other_reservation)]
        other_owned["generated_audit_ids"] = [int(other_audit[0][0])]
        ctx.manifest["isolation_checks"]["iso_other"] = {
            "stage": "active", "owned": json_ready(other_owned),
        }
        main_fixture = create_fixture(ctx, "isomain", 1)
        main_owned = build_owned(main_fixture)
        ctx.manifest["isolation_checks"]["iso_main"] = {
            "stage": "active", "owned": json_ready(main_owned),
        }
        ctx.manifest.save()
        before_hash, _ = snapshot_other(ctx, other_owned, [other_reservation])
        settle_result = cleanup_gate(ctx, threads=(), settle=None)
        main_cleanup = cleanup_owned(ctx, main_owned)
        after_hash, _ = snapshot_other(ctx, other_owned, [other_reservation])
        preserved = before_hash == after_hash
        settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
        other_cleanup = cleanup_owned(ctx, other_owned)
        failures = []
        if not main_cleanup["ok"]:
            failures.append("main cleanup failed")
        if not preserved:
            failures.append("other session rows or audits changed")
        if not other_cleanup["ok"]:
            failures.append("other cleanup failed")
        entry.update({
            "stage": "finished",
            "verdict": "PASS" if not failures else "FAIL",
            "failures": failures,
            "preserved": preserved,
            "other_snapshot_before": before_hash,
            "other_snapshot_after": after_hash,
            "main_cleanup": main_cleanup,
            "other_cleanup": other_cleanup,
        })
        ctx.report["isolation_check"] = entry
        ctx.manifest["isolation_check"].update({
            "stage": "cleaned" if not failures else "finished",
            "verdict": entry["verdict"], "preserved": preserved,
        })
        ctx.manifest["isolation_checks"]["iso_main"].update({
            "stage": "cleaned", "cleanup": main_cleanup,
        })
        ctx.manifest["isolation_checks"]["iso_other"].update({
            "stage": "cleaned", "cleanup": other_cleanup,
        })
        ctx.manifest.save()
        return entry
    except PreserveRequired as exc:
        ctx.mark_preserved(str(exc))
        ctx.manifest["isolation_check"].update({
            "stage": "preserved", "preserve_reason": str(exc), "verdict": "FAIL",
        })
        for key, owned in (("iso_main", main_owned), ("iso_other", other_owned)):
            if owned is not None:
                ctx.manifest["isolation_checks"].setdefault(key, {})
                ctx.manifest["isolation_checks"][key].update({
                    "stage": "preserved", "preserve_reason": str(exc),
                    "owned": json_ready(owned),
                })
        ctx.manifest.save()
        raise
    except Exception as exc:
        for key, owned in (("iso_main", main_owned), ("iso_other", other_owned)):
            if owned is None:
                continue
            record = ctx.manifest["isolation_checks"].setdefault(key, {"owned": json_ready(owned)})
            if record.get("stage") == "cleaned":
                continue
            try:
                settle_result = cleanup_gate(ctx, threads=(), settle=None)
                cleanup = cleanup_owned(ctx, owned)
                record.update({
                    "stage": "cleaned" if cleanup.get("ok") else "cleanup_failed",
                    "cleanup": cleanup,
                    "original_error": f"{type(exc).__name__}: {exc}",
                })
            except PreserveRequired as guard_exc:
                ctx.mark_preserved(str(guard_exc))
                record.update({
                    "stage": "preserved", "preserve_reason": str(guard_exc),
                    "original_error": f"{type(exc).__name__}: {exc}",
                })
                ctx.manifest["isolation_check"].update({
                    "stage": "preserved", "preserve_reason": str(guard_exc),
                })
                ctx.manifest.save()
                raise guard_exc from exc
            except Exception as cleanup_exc:
                record.update({
                    "stage": "cleanup_error",
                    "cleanup_error": f"{type(cleanup_exc).__name__}: {cleanup_exc}",
                    "original_error": f"{type(exc).__name__}: {exc}",
                })
                ctx.manifest.save()
                raise cleanup_exc from exc
        ctx.manifest["isolation_check"].update({
            "stage": "finished", "verdict": "FAIL",
            "preserve_reason": f"{type(exc).__name__}: {exc}",
        })
        ctx.manifest.save()
        raise


def run_ownership_counterexample(ctx):
    """共享临时座位上的外部会话合法关联记录不得被主清理认领或删除。"""
    main_owned = None
    ext_owned = None
    entry = {"stage": "starting", "verdict": "FAIL", "failures": []}
    ctx.manifest.setdefault("ownership_counterexample", {})
    ctx.manifest.setdefault("isolation_checks", {})
    ctx.manifest.save()

    def persist_stage(key, owned, stage, **extra):
        if owned is None:
            return
        record = ctx.manifest["isolation_checks"].setdefault(key, {})
        record.update({"stage": stage, "owned": json_ready(owned), **extra})
        ctx.manifest.save()

    try:
        main_fixture = create_fixture(ctx, "sharemain", 1)
        main_owned = build_owned(main_fixture)
        ext_fixture = create_fixture(ctx, "shareext", 1)
        ext_owned = build_owned(ext_fixture)
        shared_seat = main_owned["seat_ids"][0]
        ext_owned["shared_seat_ids"] = [shared_seat]
        persist_stage("share_main", main_owned, "active")
        persist_stage("share_ext", ext_owned, "active")
        external_conn = connect(ctx.url, ctx.other_app("external-shared"))
        try:
            bind_student(external_conn, ext_owned["user_ids"][0], STUDENT_REASON)
            ext_res_id = external_conn.execute(
                "INSERT INTO reservations"
                " (user_id, seat_id, start_time, end_time, status)"
                " VALUES (%s, %s, %s, %s, 'BOOKED') RETURNING id",
                (
                    ext_owned["user_ids"][0], shared_seat,
                    at(ctx.target_day, 13), at(ctx.target_day, 14),
                ),
            ).fetchone()[0]
            ext_audit_rows = external_conn.execute(
                "SELECT id FROM audit_logs WHERE table_name = 'reservations'"
                " AND record_id = %s AND operation = 'INSERT' AND operator_id = %s"
                " AND reason = %s ORDER BY id",
                (str(ext_res_id), ext_owned["user_ids"][0], STUDENT_REASON),
            ).fetchall()
            if len(ext_audit_rows) != 1:
                raise ExperimentFailure(f"外部关联预约审计数量异常 {len(ext_audit_rows)}")
            external_conn.commit()
        except Exception:
            external_conn.rollback()
            raise
        finally:
            external_conn.close()
        ext_owned["controlled_reservation_ids"] = [int(ext_res_id)]
        ext_owned["generated_audit_ids"] = [int(ext_audit_rows[0][0])]
        persist_stage("share_ext", ext_owned, "active")
        blocked = False
        conflict_message = None
        try:
            cleanup_gate(ctx, threads=(), settle=None)
            unexpected = cleanup_owned(ctx, main_owned)
            entry["unexpected_main_cleanup"] = unexpected
        except OwnershipConflict as exc:
            blocked = True
            conflict_message = str(exc)
        preserve_conn = connect(ctx.url, ctx.other_app("sharecheck"), read_only=True)
        try:
            external_res_kept = preserve_conn.execute(
                "SELECT count(*) FROM reservations WHERE id = %s AND user_id = %s AND seat_id = %s",
                (ext_res_id, ext_owned["user_ids"][0], shared_seat),
            ).fetchone()[0]
            external_audit_kept = preserve_conn.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s",
                (ext_audit_rows[0][0],),
            ).fetchone()[0]
            main_room_kept = preserve_conn.execute(
                "SELECT count(*) FROM study_rooms WHERE id = %s",
                (main_owned["room_ids"][0],),
            ).fetchone()[0]
            main_user_kept = preserve_conn.execute(
                "SELECT count(*) FROM users WHERE id = %s",
                (main_owned["user_ids"][0],),
            ).fetchone()[0]
            preserve_conn.rollback()
        finally:
            preserve_conn.close()
        failures = []
        if not blocked:
            failures.append("main cleanup did not block external related reservation")
        if external_res_kept != 1:
            failures.append("external reservation was not preserved")
        if external_audit_kept != 1:
            failures.append("external audit was not preserved")
        if main_room_kept != 1 or main_user_kept != 1:
            failures.append("main fixture objects changed during blocked cleanup")
        settle_result = cleanup_gate(ctx, threads=(), settle=None)
        ext_cleanup = cleanup_owned(ctx, ext_owned)
        if not ext_cleanup["ok"]:
            failures.append("external own-ownership recovery cleanup failed")
        persist_stage("share_ext", ext_owned, "cleaned", cleanup=ext_cleanup)
        main_recovery = None
        if blocked:
            settle_result = cleanup_gate(ctx, threads=(), settle=settle_result)
            main_recovery = cleanup_owned(ctx, main_owned)
            if not main_recovery["ok"]:
                failures.append("main fixture recovery cleanup failed")
            persist_stage("share_main", main_owned, "cleaned", cleanup=main_recovery)
        else:
            persist_stage("share_main", main_owned, "cleaned_by_unexpected_cleanup")
        entry.update({
            "stage": "finished",
            "verdict": "PASS" if not failures else "FAIL",
            "failures": failures,
            "blocked": blocked,
            "conflict": conflict_message,
            "external_reservation_id": int(ext_res_id),
            "external_audit_id": int(ext_audit_rows[0][0]),
            "external_preserved": {
                "reservation": external_res_kept == 1,
                "audit": external_audit_kept == 1,
                "main_room": main_room_kept == 1,
                "main_user": main_user_kept == 1,
            },
            "external_cleanup": ext_cleanup,
            "main_fixture_recovery": main_recovery,
        })
        ctx.report["ownership_counterexample"] = entry
        ctx.manifest["ownership_counterexample"].update({
            "stage": "cleaned" if not failures else "finished",
            "verdict": entry["verdict"], "blocked": blocked,
        })
        ctx.manifest.save()
        return entry
    except PreserveRequired as exc:
        ctx.mark_preserved(str(exc))
        ctx.manifest["ownership_counterexample"].update({
            "stage": "preserved", "preserve_reason": str(exc), "verdict": "FAIL",
        })
        for key, owned in (("share_main", main_owned), ("share_ext", ext_owned)):
            if owned is not None:
                record = ctx.manifest["isolation_checks"].setdefault(key, {})
                record.update({
                    "stage": "preserved", "preserve_reason": str(exc),
                    "owned": json_ready(owned),
                })
        ctx.manifest.save()
        raise
    except Exception as exc:
        for key, owned in (("share_main", main_owned), ("share_ext", ext_owned)):
            if owned is None:
                continue
            record = ctx.manifest["isolation_checks"].setdefault(key, {"owned": json_ready(owned)})
            if record.get("stage") in ("cleaned",):
                continue
            try:
                settle_result = cleanup_gate(ctx, threads=(), settle=None)
                cleanup = cleanup_owned(ctx, owned)
                record.update({
                    "stage": "cleaned" if cleanup.get("ok") else "cleanup_failed",
                    "cleanup": cleanup,
                    "original_error": f"{type(exc).__name__}: {exc}",
                })
            except PreserveRequired as guard_exc:
                ctx.mark_preserved(str(guard_exc))
                record.update({
                    "stage": "preserved", "preserve_reason": str(guard_exc),
                    "original_error": f"{type(exc).__name__}: {exc}",
                })
                ctx.manifest["ownership_counterexample"].update({
                    "stage": "preserved", "preserve_reason": str(guard_exc),
                })
                ctx.manifest.save()
                raise guard_exc from exc
            except Exception as cleanup_exc:
                record.update({
                    "stage": "cleanup_error",
                    "cleanup_error": f"{type(cleanup_exc).__name__}: {cleanup_exc}",
                })
                ctx.manifest.save()
                raise cleanup_exc from exc
        ctx.manifest["ownership_counterexample"].update({
            "stage": "finished", "verdict": "FAIL",
            "preserve_reason": f"{type(exc).__name__}: {exc}",
        })
        ctx.manifest.save()
        raise


def _run_unittest(pattern):
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", pattern],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=180,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    import re
    match = re.search(r"Ran (\d+) tests", output)
    count = int(match.group(1)) if match else 0
    return {
        "ok": proc.returncode == 0 and count > 0,
        "returncode": proc.returncode,
        "tests": count,
        "summary": output.strip().splitlines()[-1] if output.strip() else "",
    }


def run_judge_self_check():
    checks_result = _run_unittest("test_concurrency_checks.py")
    runner_result = _run_unittest("test_concurrency_runner.py")
    return {
        "ok": checks_result["ok"] and runner_result["ok"],
        "tests": checks_result["tests"] + runner_result["tests"],
        "checks_tests": checks_result["tests"],
        "runner_tests": runner_result["tests"],
        "checks_summary": checks_result["summary"],
        "runner_summary": runner_result["summary"],
    }


def print_summary(report):
    lines = [
        f"M81 run_id={report['run_id']} verdict={report['verdict']}",
        f"target={report['target']['host']}:{report['target']['port']}/{report['target']['database']}"
        f" server_port={report['server']['port']} server_stopped={report['server']['stopped']}",
    ]
    for scenario in SCENARIO_ORDER:
        rounds = [item for item in report["rounds"] if item["scenario"] == scenario]
        passed = sum(1 for item in rounds if item["verdict"] == "PASS")
        lines.append(f"{scenario}: {passed}/{len(rounds)} PASS")
    for name in MECHANISM_ORDER:
        rounds = [item for item in report["mechanisms"] if item["mechanism"] == name]
        passed = sum(1 for item in rounds if item["verdict"] == "PASS")
        lines.append(f"{name}: {passed}/{len(rounds)} PASS")
    isolation = report.get("isolation_check") or {}
    ownership = report.get("ownership_counterexample") or {}
    lines.append(f"isolation_check={isolation.get('verdict')}")
    lines.append(f"ownership_counterexample={ownership.get('verdict')}")
    lines.append(f"digest={report.get('final_digest', {})}")
    lines.append(f"judge_self_check={report.get('judge_self_check', {})}")
    lines.append(f"report={report['report_path']}")
    lines.append(f"manifest={report['manifest_path']}")
    if report.get("failures"):
        lines.append("failures:")
        lines.extend(f"  - {item}" for item in report["failures"][:20])
    print("\n".join(lines))


def run(args):
    url = resolve_url()
    open_guarded(url)
    token = secrets.token_hex(4)
    run_id = f"m81-{utc_now():%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
    app_name = f"qsm81-{token}"
    verify_pgappname(url, f"{app_name}-probe")
    manifest_dir = ROOT / ".cache" / "m81" / run_id
    manifest_path = manifest_dir / "manifest.json"
    report_path = Path(args.report).resolve() if args.report else manifest_dir / "report.json"
    baseline_digest = run_digest(url, f"{app_name}-digest0")
    baseline_counts = table_counts(url, f"{app_name}-count0")
    print(f"M81 run_id={run_id} target=127.0.0.1:5432/quietseat_test"
          f" baseline={json.dumps(baseline_counts, sort_keys=True)}")
    target_day = (datetime.now(SHANGHAI).date() + timedelta(days=2))
    fixture_secret = secrets.token_urlsafe(24)
    manifest = Manifest(manifest_path, {
        "version": 1,
        "run_id": run_id,
        "app_name": app_name,
        "started_at": iso(utc_now()),
        "finished_at": None,
        "target": {"database": TARGET_DATABASE, "host": HOST, "port": TARGET_PORT},
        "server": {"port": None, "pid": None, "stopped": False},
        "baseline": {"counts": baseline_counts, "digest": baseline_digest},
        "rounds": {},
        "mechanisms": {},
        "isolation_check": {},
        "unknown_requests": [],
        "cleanup_progress": [],
        "manual_recovery": (
            "仅在无活动事务时按各条 owned 精确主键/复合键逆序删除：sessions、violations、"
            "reservations、room_closures、room_schedules、seats、study_rooms、audit_logs、users；"
            "审计按 operator_id 与 table_name+record_id 精确键删除。"
        ),
    })

    def save_manifest():
        manifest["server"]["stopped"] = bool(server and server.stopped)
        manifest.save()

    report = {
        "run_id": run_id,
        "parameters": {
            "rounds": args.rounds, "mechanism_rounds": args.mechanism_rounds,
            "request_timeout": REQUEST_TIMEOUT, "barrier_timeout": BARRIER_TIMEOUT,
            "thread_join_timeout": THREAD_JOIN_TIMEOUT,
            "settle_timeout": SETTLE_TIMEOUT, "lock_observe_timeout": LOCK_OBSERVE_TIMEOUT,
        },
        "target": {"database": TARGET_DATABASE, "host": HOST, "port": TARGET_PORT},
        "environment": {
            "python": sys.version.split()[0],
            "psql": shutil.which("psql"),
        },
        "baseline": {"counts": baseline_counts, "digest": baseline_digest},
        "target_day": target_day.isoformat(),
        "rounds": [],
        "mechanisms": [],
        "isolation_check": None,
        "ownership_counterexample": None,
        "judge_self_check": None,
        "final_counts": None,
        "final_digest": None,
        "server": {"port": None, "pid": None, "stopped": False},
        "failures": [],
        "verdict": "FAIL",
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
    }
    ctx = Context(url, run_id, token, app_name, target_day, fixture_secret, manifest, report)
    server = None
    exit_code = 1
    preserve = False
    interrupted = None
    try:
        if not (args.rounds >= 5 and args.mechanism_rounds >= 3):
            report["failures"].append(
                "round 数量低于计划最低要求（C01～C06 至少 5 轮，机制子场景至少 3 轮）"
            )
        server = Server(free_port(), app_name, manifest_dir / "server.log")
        ctx.server = server
        server.start()
        manifest["server"].update({"port": server.port, "pid": server.proc.pid})
        save_manifest()
        report["server"].update({"port": server.port, "pid": server.proc.pid})
        stop_early = False
        for scenario in SCENARIO_ORDER:
            for round_no in range(1, args.rounds + 1):
                entry = run_black_box_round(ctx, scenario, round_no)
                if entry["verdict"] != "PASS":
                    report["failures"].append(
                        f"{scenario} r{round_no:02d} FAIL: " + "; ".join(entry["failures"][:5])
                    )
                    stop_early = True
                    break
            if stop_early:
                break
        if not stop_early:
            isolation = run_isolation_check(ctx)
            report["isolation_check"] = isolation
            if isolation["verdict"] != "PASS":
                report["failures"].append(
                    "isolation FAIL: " + "; ".join(isolation["failures"])
                )
                stop_early = True
        if not stop_early:
            ownership_entry = run_ownership_counterexample(ctx)
            report["ownership_counterexample"] = ownership_entry
            if ownership_entry["verdict"] != "PASS":
                report["failures"].append(
                    "ownership counterexample FAIL: "
                    + "; ".join(ownership_entry["failures"])
                )
                stop_early = True
        if not stop_early:
            for name in MECHANISM_ORDER:
                for round_no in range(1, args.mechanism_rounds + 1):
                    entry = run_mechanism_round(ctx, name, round_no)
                    if entry["verdict"] != "PASS":
                        report["failures"].append(
                            f"{name} r{round_no:02d} FAIL: " + "; ".join(entry["failures"][:5])
                        )
                        stop_early = True
                        break
                if stop_early:
                    break
        report["judge_self_check"] = run_judge_self_check()
        if not report["judge_self_check"]["ok"]:
            report["failures"].append("judge self-check failed")
        server.stop()
        report["server"]["stopped"] = server.stopped
        report["server"]["port_closed"] = wait_port_closed(server.port)
        if not report["server"]["port_closed"]:
            report["failures"].append("server port still open after stop")
        manifest["server"]["stopped"] = server.stopped
        manifest["cleanup_progress"].append("all_fixtures_cleaned_before_final_digest")
        save_manifest()
        final_counts = table_counts(url, f"{app_name}-count1")
        final_digest = run_digest(url, f"{app_name}-digest1")
        report["final_counts"] = final_counts
        digest_cmp = checks.compare_digest(baseline_digest, final_digest)
        counts_match = final_counts == baseline_counts
        report["final_digest"] = {
            **digest_cmp,
            "counts_match": counts_match,
            "final_counts": final_counts,
            "external_change_detected": (not digest_cmp["stable_match"]) or (not counts_match),
        }
        if not digest_cmp["stable_match"]:
            report["failures"].append(
                "final digest mismatch: " + ",".join(digest_cmp["mismatched_sections"])
            )
        if not digest_cmp["sequences_not_reset"]:
            report["failures"].append(
                "sequence reset detected: " + ",".join(digest_cmp["sequence_resets"])
            )
        if digest_cmp["new_sequences"]:
            report["failures"].append(
                "unexpected new sequences: " + ",".join(digest_cmp["new_sequences"])
            )
        if not counts_match:
            report["failures"].append("final table counts differ from baseline")
        if args.rounds < 5 or args.mechanism_rounds < 3:
            report["failures"].append("below minimum rounds requirement")
        report["verdict"] = "PASS" if not report["failures"] else "FAIL"
        exit_code = 0 if report["verdict"] == "PASS" else 1
    except PreserveRequired as exc:
        ctx.mark_preserved(f"{type(exc).__name__}: {exc}")
        interrupted = f"preserved: {type(exc).__name__}: {exc}"
        preserve = True
        exit_code = 2
    except Blocked as exc:
        interrupted = f"blocked: {exc}"
        exit_code = 2
    except Exception as exc:
        interrupted = f"error: {type(exc).__name__}: {exc}"
        exit_code = 1
    finally:
        if interrupted:
            report["failures"].append(interrupted)
            report["verdict"] = "FAIL"
        if server is not None and not server.stopped:
            try:
                server.stop()
            except Exception:
                pass
        report["server"]["stopped"] = bool(server and server.stopped)
        if server is not None and server.port:
            report["server"]["port_closed"] = wait_port_closed(server.port, 2.0)
        manifest["finished_at"] = iso(utc_now())
        if interrupted:
            recover_unclosed(ctx, manifest)
            preserve = bool(ctx.preserve_reason)
        if interrupted and not preserve:
            try:
                final_counts = table_counts(url, f"{app_name}-count2")
                final_digest = run_digest(url, f"{app_name}-digest2")
                digest_cmp = checks.compare_digest(baseline_digest, final_digest)
                report["final_counts"] = final_counts
                report["final_digest"] = {
                    **digest_cmp, "counts_match": final_counts == baseline_counts,
                    "final_counts": final_counts,
                    "external_change_detected": (
                        (not digest_cmp["stable_match"]) or (final_counts != baseline_counts)
                    ),
                }
            except Exception as exc:  # pragma: no cover
                report["failures"].append(f"recovery verification error: {type(exc).__name__}: {exc}")
        manifest["server"]["stopped"] = bool(server and server.stopped)
        report["preserved"] = bool(preserve)
        if preserve:
            report["preserve_reason"] = ctx.preserve_reason
            manifest["cleanup_progress"].append(f"preserved:{ctx.preserve_reason}")
        save_manifest()
        report["manifest_path"] = str(manifest_path)
        report["report_path"] = str(report_path)
        save_json(report_path, report)
        print_summary(report)
    return exit_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--mechanism-rounds", type=int, default=3)
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)
    if args.rounds < 1 or args.mechanism_rounds < 1:
        parser.error("轮数必须为正整数")
    try:
        return run(args)
    except Blocked as exc:
        print(f"阻塞：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
