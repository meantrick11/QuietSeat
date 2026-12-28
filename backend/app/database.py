"""数据库配置读取、目标隔离与事务边界。"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
import psycopg
from psycopg import conninfo

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
TEST_DATABASE = "quietseat_test"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})
PROFILE_VARIABLES = {"app": "DATABASE_URL", "test": "TEST_DATABASE_URL"}
ALLOWED_PARAMETERS = frozenset(
    {"user", "password", "host", "hostaddr", "port", "dbname", "connect_timeout", "sslmode", "application_name"}
)


class DatabaseConfigError(RuntimeError):
    """配置缺失或连接串无效。"""


class DatabaseIsolationError(DatabaseConfigError):
    """连接目标不符合测试库隔离或开发库边界。"""


def _read_values(env_file: Path, environ) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    path = Path(env_file)
    if path.is_file():
        values.update(dotenv_values(path))
    source = os.environ if environ is None else environ
    values.update({name: source[name] for name in PROFILE_VARIABLES.values() if name in source})
    return values


def _validate_url(profile: str, url: str) -> None:
    variable = PROFILE_VARIABLES[profile]
    if not url.startswith(("postgresql://", "postgres://")):
        raise DatabaseIsolationError(f"{variable} 必须使用 PostgreSQL URI 连接串")
    parts = urlsplit(url)
    if parts.scheme not in {"postgresql", "postgres"} or not parts.netloc:
        raise DatabaseIsolationError(f"{variable} 连接串格式无效")
    try:
        params = conninfo.conninfo_to_dict(url)
    except psycopg.Error:
        raise DatabaseIsolationError(f"{variable} 连接串格式无效") from None
    unexpected = sorted(set(params) - ALLOWED_PARAMETERS)
    if unexpected:
        raise DatabaseIsolationError(f"{variable} 含有不被允许的连接参数: {', '.join(unexpected)}")
    if profile == "test" and parts.query:
        raise DatabaseIsolationError(f"{variable} 不允许附加查询参数")
    database = params.get("dbname")
    if not database:
        raise DatabaseIsolationError(f"{variable} 缺少数据库名")
    if profile == "test" and database != TEST_DATABASE:
        raise DatabaseIsolationError(f"测试连接只允许数据库 {TEST_DATABASE}")
    if profile == "app" and database == TEST_DATABASE:
        raise DatabaseIsolationError(f"{variable} 不得指向测试数据库 {TEST_DATABASE}")
    host = params.get("host")
    hostaddr = params.get("hostaddr")
    for name, value in (("host", host), ("hostaddr", hostaddr)):
        if value is not None and "," in value:
            raise DatabaseIsolationError(f"{variable} 的 {name} 不允许配置多个主机")
    if profile == "test":
        if host is None and hostaddr is None:
            raise DatabaseIsolationError("测试连接必须显式指定回环主机")
        for value in (host, hostaddr):
            if value is not None and value not in LOOPBACK_HOSTS:
                raise DatabaseIsolationError("测试连接只允许回环地址 127.0.0.1 或 ::1")
    port = params.get("port")
    if port is not None:
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise DatabaseIsolationError(f"{variable} 的端口无效")


def resolve_database_url(profile: str = "app", *, env_file: Path = ENV_FILE, environ=None) -> str:
    if profile not in PROFILE_VARIABLES:
        raise DatabaseConfigError(f"未知连接配置: {profile}")
    variable = PROFILE_VARIABLES[profile]
    raw = _read_values(env_file, environ).get(variable)
    url = raw.strip() if isinstance(raw, str) else ""
    if not url:
        raise DatabaseConfigError(
            f"缺少 {variable} 配置，请在项目根目录 {Path(env_file)} 或进程环境变量中提供"
        )
    _validate_url(profile, url)
    return url


def check_connected_target(conn, profile: str, expected_database: str) -> None:
    row = conn.execute("SELECT current_database(), host(inet_server_addr())").fetchone()
    database_name, address = row[0], row[1]
    if database_name != expected_database:
        raise DatabaseIsolationError("实际连接的数据库与配置不一致")
    if profile == "test" and address not in LOOPBACK_HOSTS:
        raise DatabaseIsolationError("实际连接的数据库地址不是回环地址")


@contextmanager
def transaction(profile: str = "app", *, env_file: Path = ENV_FILE, environ=None):
    url = resolve_database_url(profile, env_file=env_file, environ=environ)
    expected_database = conninfo.conninfo_to_dict(url)["dbname"]
    conn = psycopg.connect(url, connect_timeout=5)
    try:
        check_connected_target(conn, profile, expected_database)
        conn.rollback()
        try:
            yield conn
        except BaseException:
            try:
                if not conn.closed:
                    conn.rollback()
            finally:
                raise
        else:
            if not conn.closed:
                conn.commit()
    finally:
        if not conn.closed:
            conn.close()
