"""审计上下文设置、事务局部绑定与审计日志只读访问。"""
from __future__ import annotations

ACTOR_ROLE_SETTING = "quietseat.actor_role"
OPERATOR_SETTING = "quietseat.operator_id"
REASON_SETTING = "quietseat.audit_reason"
ACTOR_ROLES = ("ADMIN", "STUDENT", "SYSTEM")
AUDITED_TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations",
)
AUDIT_OPERATIONS = ("INSERT", "UPDATE", "DELETE")
SYSTEM_REASON_SETTLEMENT = "系统过期结算"
SYSTEM_REASON_DEMO = "演示数据初始化"

AUDIT_LOG_COLUMNS = (
    "id", "operator_id", "operator_role", "operation", "table_name",
    "record_id", "old_data", "new_data", "reason", "created_at",
)


def bind_actor(conn, role: str, operator_id, reason: str) -> None:
    operator_text = "" if operator_id is None else str(operator_id)
    conn.execute(
        "SELECT set_config(%s, %s, true), set_config(%s, %s, true), set_config(%s, %s, true)",
        (
            ACTOR_ROLE_SETTING, role,
            OPERATOR_SETTING, operator_text,
            REASON_SETTING, reason,
        ),
    )


def begin_read_snapshot(conn) -> None:
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")


def _audit_where(filters: dict, lower, upper):
    clauses = []
    params = []
    if lower is not None:
        clauses.append("a.created_at >= %s")
        params.append(lower)
    if upper is not None:
        clauses.append("a.created_at < %s")
        params.append(upper)
    if filters.get("operator_id") is not None:
        clauses.append("a.operator_id = %s")
        params.append(filters["operator_id"])
    if filters.get("table_name") is not None:
        clauses.append("a.table_name = %s")
        params.append(filters["table_name"])
    if filters.get("record_id") is not None:
        clauses.append("a.record_id = %s")
        params.append(filters["record_id"])
    if filters.get("operation") is not None:
        clauses.append("a.operation = %s")
        params.append(filters["operation"])
    return ((" WHERE " + " AND ".join(clauses)) if clauses else ""), params


def count_audit_logs(conn, filters: dict, lower, upper) -> int:
    where, params = _audit_where(filters, lower, upper)
    return conn.execute(f"SELECT count(*) FROM audit_logs a{where}", params).fetchone()[0]


def list_audit_logs(conn, filters: dict, lower, upper, limit: int, offset: int) -> list[dict]:
    where, params = _audit_where(filters, lower, upper)
    rows = conn.execute(
        "SELECT a.id, a.operator_id,"
        " CASE WHEN a.operator_id IS NULL THEN 'SYSTEM' ELSE u.role END AS operator_role,"
        " a.operation, a.table_name, a.record_id, a.old_data, a.new_data, a.reason, a.created_at"
        " FROM audit_logs a LEFT JOIN users u ON u.id = a.operator_id"
        + where
        + " ORDER BY a.created_at DESC, a.id DESC LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    return [dict(zip(AUDIT_LOG_COLUMNS, row)) for row in rows]
