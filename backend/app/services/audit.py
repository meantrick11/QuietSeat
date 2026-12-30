"""审计事务上下文助手与审计日志只读查询服务。"""
from __future__ import annotations

from app import database
from app.repositories import audit as repository
from app.services.admin import (
    AdminValidationError,
    _normalize_date,
    _normalize_pagination,
    _shanghai_day_bounds,
)

ACTOR_ADMIN = "ADMIN"
ACTOR_STUDENT = "STUDENT"
ACTOR_SYSTEM = "SYSTEM"
REASON_STUDENT_CREATE = "学生创建预约"
REASON_STUDENT_CANCEL = "学生取消预约"
REASON_STUDENT_CHECK_IN = "学生签到"
REASON_STUDENT_FINISH = "学生提前结束"
REASON_SYSTEM_SETTLEMENT = repository.SYSTEM_REASON_SETTLEMENT
REASON_SYSTEM_DEMO = repository.SYSTEM_REASON_DEMO


def _require_reason(reason) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("审计原因不能为空")
    return reason.strip()


def _require_operator(operator_id) -> int:
    if not isinstance(operator_id, int) or isinstance(operator_id, bool) or operator_id <= 0:
        raise ValueError("操作者编号必须为正整数")
    return operator_id


def bind_admin(conn, operator_id, reason: str) -> None:
    repository.bind_actor(conn, ACTOR_ADMIN, _require_operator(operator_id), _require_reason(reason))


def bind_student(conn, user_id, reason: str) -> None:
    repository.bind_actor(conn, ACTOR_STUDENT, _require_operator(user_id), _require_reason(reason))


def bind_system(conn, reason: str) -> None:
    repository.bind_actor(conn, ACTOR_SYSTEM, None, _require_reason(reason))


def _date_bounds(from_raw, to_raw):
    from_day = _normalize_date(from_raw, "from") if from_raw is not None else None
    to_day = _normalize_date(to_raw, "to") if to_raw is not None else None
    if from_day is not None and to_day is not None and from_day > to_day:
        raise AdminValidationError("from 不得晚于 to")
    lower = _shanghai_day_bounds(from_day)[0] if from_day is not None else None
    upper = _shanghai_day_bounds(to_day)[1] if to_day is not None else None
    return lower, upper


def list_audit_logs(
    *, operator_id=None, table_name=None, record_id=None, operation=None,
    from_raw=None, to_raw=None, page=1, page_size=20, profile: str = "app",
) -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    if operator_id is not None:
        if not isinstance(operator_id, int) or isinstance(operator_id, bool) or operator_id <= 0:
            raise AdminValidationError("operator_id 必须为正整数")
    if table_name is not None and table_name not in repository.AUDITED_TABLES:
        raise AdminValidationError("table_name 不在审计表白名单内")
    if operation is not None and operation not in repository.AUDIT_OPERATIONS:
        raise AdminValidationError("operation 仅允许 INSERT、UPDATE 或 DELETE")
    if record_id is not None:
        if not isinstance(record_id, str):
            raise AdminValidationError("record_id 必须为文本")
        record_id = record_id.strip()
        if not record_id or len(record_id) > 100:
            raise AdminValidationError("record_id 不能为空且长度不超过 100")
    lower, upper = _date_bounds(from_raw, to_raw)
    filters = {
        "operator_id": operator_id,
        "table_name": table_name,
        "record_id": record_id,
        "operation": operation,
    }
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        total = repository.count_audit_logs(conn, filters, lower, upper)
        items = repository.list_audit_logs(
            conn, filters, lower, upper, page_size, (page - 1) * page_size,
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}
