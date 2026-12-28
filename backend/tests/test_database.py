from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from app import database
from app.main import app, health

TABLES = (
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
LOOPBACK = {"127.0.0.1", "::1"}


def _resolve(profile: str, environ: dict[str, str], env_file: Path | None = None):
    path = env_file if env_file is not None else Path(__file__).resolve().parents[2] / ".env"
    return database.resolve_database_url(profile, env_file=path, environ=environ)


@pytest.mark.parametrize(("profile", "variable"), [("app", "DATABASE_URL"), ("test", "TEST_DATABASE_URL")])
def test_missing_or_blank_configuration_names_variable(tmp_path, profile, variable):
    env_file = tmp_path / ".env"
    for value in (None, "", "   "):
        environ = {} if value is None else {variable: value}
        with pytest.raises(database.DatabaseConfigError) as info:
            _resolve(profile, environ, env_file)
        message = str(info.value)
        assert variable in message
        assert str(env_file) in message


def test_env_file_is_read_and_process_environment_wins(tmp_path):
    env_file = tmp_path / ".env"
    file_url = "postgresql://postgres@127.0.0.1:5432/quietseat_dev"
    override_url = "postgresql://postgres@127.0.0.1:5433/quietseat_dev"
    env_file.write_text(f"DATABASE_URL={file_url}\n", encoding="utf-8")
    assert _resolve("app", {}, env_file) == file_url
    assert _resolve("app", {"DATABASE_URL": override_url}, env_file) == override_url


def test_test_profile_does_not_fall_back_to_app_url(tmp_path):
    environ = {"DATABASE_URL": "postgresql://postgres@127.0.0.1:5432/quietseat_test"}
    with pytest.raises(database.DatabaseConfigError) as info:
        _resolve("test", environ, tmp_path / ".env")
    assert "TEST_DATABASE_URL" in str(info.value)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres@192.0.2.1:5432/quietseat_test",
        "postgresql://postgres@localhost:5432/quietseat_test",
        "postgresql://postgres@127.0.0.1,10.0.0.1:5432/quietseat_test",
        "postgresql://postgres@127.0.0.1:5432/quietseat_dev",
        "postgresql://postgres@127.0.0.1:5432/dvdrental",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?dbname=postgres",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?host=192.0.2.1",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?host=127.0.0.1",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?hostaddr=192.0.2.1",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?service=other",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?options=-csearch_path%3Dpublic",
        "postgresql://postgres@127.0.0.1:5432/quietseat_test?target_session_attrs=read-write",
        "mysql://postgres@127.0.0.1/quietseat_test",
        "host=127.0.0.1 dbname=quietseat_test user=postgres",
    ],
)
def test_test_profile_rejects_other_or_rewritten_targets(tmp_path, url):
    with pytest.raises(database.DatabaseIsolationError):
        _resolve("test", {"TEST_DATABASE_URL": url}, tmp_path / ".env")


@pytest.mark.parametrize(
    ("profile", "variable", "url"),
    [
        ("app", "DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/quietseat_test"),
        ("app", "DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/quietseat?dbname=quietseat_test"),
        ("app", "DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/quietseat_dev?service=other"),
        ("app", "DATABASE_URL", "mysql://postgres@127.0.0.1/quietseat_dev"),
    ],
)
def test_app_profile_rejects_test_database_and_rewrites(tmp_path, profile, variable, url):
    with pytest.raises(database.DatabaseIsolationError):
        _resolve(profile, {variable: url}, tmp_path / ".env")


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres@127.0.0.1:5432/quietseat_test",
        "postgresql://postgres@[::1]:5432/quietseat_test",
    ],
)
def test_valid_test_urls_resolve(tmp_path, url):
    assert _resolve("test", {"TEST_DATABASE_URL": url}, tmp_path / ".env") == url


def test_configuration_error_redacts_secret(tmp_path):
    secret = "not-a-real-secret"
    url = "postgresql://postgres:" + secret + "@192.0.2.1:5432/quietseat_test"
    with pytest.raises(database.DatabaseIsolationError) as info:
        _resolve("test", {"TEST_DATABASE_URL": url}, tmp_path / ".env")
    assert secret not in str(info.value)

    bad_scheme = "mysql://postgres:" + secret + "@127.0.0.1/quietseat_test"
    with pytest.raises(database.DatabaseIsolationError) as info:
        _resolve("test", {"TEST_DATABASE_URL": bad_scheme}, tmp_path / ".env")
    assert secret not in str(info.value)


class FakeCursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, row):
        self._row = row
        self.closed = False

    def execute(self, query, params=None):
        return FakeCursor(self._row)


def test_connected_target_check_rejects_mismatch_and_non_loopback():
    database.check_connected_target(FakeConnection(("quietseat_test", "127.0.0.1")), "test", "quietseat_test")
    database.check_connected_target(FakeConnection(("quietseat_test", "::1")), "test", "quietseat_test")
    for row in [("postgres", "127.0.0.1"), ("quietseat_test", "192.0.2.1"), ("quietseat_test", None)]:
        with pytest.raises(database.DatabaseIsolationError):
            database.check_connected_target(FakeConnection(row), "test", "quietseat_test")


def test_health_does_not_open_database_connection(monkeypatch):
    def fail_connect(*args, **kwargs):
        pytest.fail("健康检查不应建立数据库连接")

    monkeypatch.setattr(database.psycopg, "connect", fail_connect)
    assert health() == {"service": "quietseat", "status": "ok"}
    assert app.title == "静隅 QuietSeat"


def test_import_without_database_configuration_does_not_connect():
    backend = Path(__file__).resolve().parents[1]
    env = {key: value for key, value in os.environ.items()
           if key not in {"DATABASE_URL", "TEST_DATABASE_URL", "PGPASSWORD"}}
    env["PYTHONPATH"] = str(backend)
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, "-c", "import app.database, app.main; assert app.main.health()['status'] == 'ok'"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def test_database_env():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.fail("真实数据库用例需要临时环境变量 TEST_DATABASE_URL 与 PGPASSWORD，未提供时不跳过")
    return None


def _snapshot():
    with database.transaction("test") as conn:
        counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES}
        roles = conn.execute(
            "SELECT count(*) FILTER (WHERE role = 'STUDENT'),"
            " count(*) FILTER (WHERE role = 'ADMIN'),"
            " count(*) FILTER (WHERE restricted_until IS NOT NULL) FROM users"
        ).fetchone()
        sequence = conn.execute("SELECT last_value, is_called FROM audit_logs_id_seq").fetchone()
    return counts, roles, sequence


def _cleanup_marker(marker: str) -> None:
    with database.transaction("test") as conn:
        conn.execute(
            "DELETE FROM audit_logs WHERE operation = %s AND record_id = %s",
            ("M3_1_TEST", marker),
        )


def _wait_backend_gone(pid: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        with database.transaction("test") as conn:
            remaining = conn.execute("SELECT count(*) FROM pg_stat_activity WHERE pid = %s", (pid,)).fetchone()[0]
        if remaining == 0:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def test_real_db_connects_to_dedicated_loopback_test_database(test_database_env):
    with database.transaction("test") as conn:
        database_name, address = conn.execute(
            "SELECT current_database(), host(inet_server_addr())"
        ).fetchone()
    assert database_name == "quietseat_test"
    assert address in LOOPBACK


def test_real_db_commit_visible_to_independent_connection_and_cleaned(test_database_env):
    marker = f"m3.1-commit-{uuid.uuid4().hex}"
    before_counts, before_roles, before_sequence = _snapshot()
    row_id = None
    try:
        with database.transaction("test") as conn_a:
            row_id = conn_a.execute(
                "INSERT INTO audit_logs (operation, table_name, record_id, reason)"
                " VALUES (%s, %s, %s, %s) RETURNING id",
                ("M3_1_TEST", "audit_logs", marker, "temporary M3.1 commit check"),
            ).fetchone()[0]
        assert conn_a.closed
        with database.transaction("test") as conn_b:
            visible = conn_b.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s AND record_id = %s",
                (row_id, marker),
            ).fetchone()[0]
        assert visible == 1
        with database.transaction("test") as conn_cleanup:
            deleted = conn_cleanup.execute(
                "DELETE FROM audit_logs WHERE id = %s AND record_id = %s",
                (row_id, marker),
            ).rowcount
        assert conn_cleanup.closed
        assert deleted == 1
        with database.transaction("test") as conn_check:
            remaining = conn_check.execute(
                "SELECT count(*) FROM audit_logs WHERE id = %s",
                (row_id,),
            ).fetchone()[0]
        assert remaining == 0
        row_id = None
    finally:
        _cleanup_marker(marker)
    after_counts, after_roles, after_sequence = _snapshot()
    assert after_counts == before_counts
    assert after_roles == before_roles
    assert after_sequence[0] >= before_sequence[0]


def test_real_db_rollback_preserves_error_and_hides_write(test_database_env):
    marker = f"m3.1-rollback-{uuid.uuid4().hex}"
    before_counts, before_roles, before_sequence = _snapshot()

    class Boom(RuntimeError):
        pass

    conn = None
    pid = None
    try:
        with pytest.raises(Boom, match="expected failure"):
            with database.transaction("test") as conn:
                pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
                conn.execute(
                    "INSERT INTO audit_logs (operation, table_name, record_id)"
                    " VALUES (%s, %s, %s)",
                    ("M3_1_TEST", "audit_logs", marker),
                )
                raise Boom("expected failure")
        assert conn.closed
        assert _wait_backend_gone(pid)
        with database.transaction("test") as other:
            rows = other.execute(
                "SELECT count(*) FROM audit_logs WHERE record_id = %s",
                (marker,),
            ).fetchone()[0]
        assert rows == 0
    finally:
        _cleanup_marker(marker)
    after_counts, after_roles, after_sequence = _snapshot()
    assert after_counts == before_counts
    assert after_roles == before_roles
    assert after_sequence[0] >= before_sequence[0]


def test_real_db_connection_released_on_success_and_exception(test_database_env):
    with database.transaction("test") as conn_success:
        success_pid = conn_success.execute("SELECT pg_backend_pid()").fetchone()[0]
    assert conn_success.closed
    assert _wait_backend_gone(success_pid)

    class Boom(RuntimeError):
        pass

    conn_failure = None
    failure_pid = None
    try:
        with database.transaction("test") as conn_failure:
            failure_pid = conn_failure.execute("SELECT pg_backend_pid()").fetchone()[0]
            raise Boom("expected release")
    except Boom:
        pass
    assert conn_failure.closed
    assert _wait_backend_gone(failure_pid)
