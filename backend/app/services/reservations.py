"""预约核心服务：规则校验、固定锁序、额度核算、冲突映射与状态操作。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg

from app import database
from app.repositories import reservations as repository
from app.services import audit as audit_service
from app.services import expiry as expiry_service

SHANGHAI = timezone(timedelta(hours=8))
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ALIGNMENT = timedelta(seconds=1800)
MIN_DURATION = timedelta(minutes=30)
MAX_DURATION = timedelta(hours=4)
DAILY_LIMIT_MINUTES = 480
CHECK_IN_EARLY = timedelta(minutes=10)
CHECK_IN_LATE = timedelta(minutes=15)


class ReservationError(Exception):
    status_code = 422
    code = "INVALID_RESERVATION"
    default_message = "预约请求不符合规则"

    def __init__(self, message: str | None = None, *, code: str | None = None):
        if code is not None:
            self.code = code
        self.message = message or self.default_message
        super().__init__(self.message)


class ReservationValidationError(ReservationError):
    status_code = 422
    code = "INVALID_RESERVATION"
    default_message = "预约请求不符合规则"


class ReservationNotFound(ReservationError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "预约不存在"


class AccountNotEligible(ReservationError):
    status_code = 403


class ReservationConflict(ReservationError):
    status_code = 409


def _current_time(now) -> datetime:
    value = now if now is not None else datetime.now(timezone.utc)
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ReservationValidationError("当前时间必须带时区")
    return value


def _require_aware(start_time, end_time) -> None:
    for value in (start_time, end_time):
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ReservationValidationError("预约起止时间必须带时区")


def _aligned(value: datetime) -> bool:
    return (value.astimezone(timezone.utc) - EPOCH) % ALIGNMENT == timedelta(0)


def _validate_time_rules(start_time, end_time, now: datetime) -> None:
    local_start = start_time.astimezone(SHANGHAI)
    local_end = end_time.astimezone(SHANGHAI)
    if local_start.date() != local_end.date():
        raise ReservationValidationError("预约不得跨日")
    today = now.astimezone(SHANGHAI).date()
    if local_start.date() < today or local_start.date() > today + timedelta(days=6):
        raise ReservationValidationError("预约日期必须在今天至第 6 天之间")
    if start_time < now:
        raise ReservationValidationError("预约开始时间不得早于当前时间")
    duration = end_time - start_time
    if duration < MIN_DURATION or duration > MAX_DURATION:
        raise ReservationValidationError("预约时长必须在 30 分钟至 4 小时之间")
    if not _aligned(start_time) or not _aligned(end_time):
        raise ReservationValidationError("起止时间必须对齐整点或半点")


def _require_eligible(user, now: datetime) -> None:
    if user is None or user["status"] != "ACTIVE":
        raise AccountNotEligible("账号已停用，无法预约", code="ACCOUNT_DISABLED")
    restricted_until = user["restricted_until"]
    if restricted_until is not None and restricted_until > now:
        raise AccountNotEligible("账号处于违约限制期，无法预约", code="ACCOUNT_RESTRICTED")


def _state_conflict(message: str) -> ReservationConflict:
    return ReservationConflict(message, code="RESERVATION_STATE_CONFLICT")


def create_reservation(
    user_id: int, seat_id: int, start_time, end_time, *,
    now=None, profile: str = "app",
) -> dict:
    current = _current_time(now)
    _require_aware(start_time, end_time)
    _validate_time_rules(start_time, end_time, current)
    local_start = start_time.astimezone(SHANGHAI)
    local_end = end_time.astimezone(SHANGHAI)
    duration_minutes = (end_time - start_time).total_seconds() / 60
    expiry_service.process_expired_reservations(now=current, user_id=user_id, profile=profile)
    with database.transaction(profile) as conn:
        audit_service.bind_student(conn, user_id, audit_service.REASON_STUDENT_CREATE)
        user = repository.lock_user(conn, user_id)
        _require_eligible(user, current)
        room_id = repository.find_seat_room(conn, seat_id)
        if room_id is None:
            raise ReservationValidationError("座位不存在或不可用")
        room = repository.lock_room(conn, room_id)
        if room is None or room["status"] != "ACTIVE":
            raise ReservationValidationError("房间已停用或不存在")
        seat = repository.lock_seat(conn, seat_id)
        if seat is None or seat["room_id"] != room_id or seat["status"] != "ACTIVE":
            raise ReservationValidationError("座位已停用或不可用")
        schedule = repository.find_schedule(conn, room_id, local_start.isoweekday())
        if schedule is None:
            raise ReservationValidationError("房间当日未开放")
        if local_start.time() < schedule["open_time"] or local_end.time() > schedule["close_time"]:
            raise ReservationValidationError("预约时段超出房间开放时间")
        if repository.has_closure_overlap(conn, room_id, start_time, end_time):
            raise ReservationValidationError("预约时段与临时闭馆重叠")
        occupied = repository.daily_occupied_minutes(conn, user_id, local_start.date())
        if occupied + duration_minutes > DAILY_LIMIT_MINUTES:
            raise ReservationConflict("当日累计预约时长将超过 8 小时", code="DAILY_QUOTA_EXCEEDED")
        try:
            return repository.insert_reservation(conn, user_id, seat_id, start_time, end_time, current)
        except psycopg.errors.ExclusionViolation as exc:
            constraint = exc.diag.constraint_name
            if constraint == "exclude_seat_time_overlap":
                raise ReservationConflict("该座位在所选时段已被预约", code="SEAT_TIME_CONFLICT") from None
            if constraint == "exclude_user_time_overlap":
                raise ReservationConflict("当前账号在所选时段已有预约", code="USER_TIME_CONFLICT") from None
            raise ReservationValidationError("预约与其他记录冲突") from None
        except psycopg.errors.CheckViolation:
            raise ReservationValidationError("预约数据不符合约束") from None


def get_reservation(user_id: int, reservation_id: int, *, profile: str = "app") -> dict:
    with database.transaction(profile) as conn:
        row = repository.find_own_reservation(conn, user_id, reservation_id)
    if row is None:
        raise ReservationNotFound()
    return row


def list_reservations(user_id: int, *, profile: str = "app") -> list[dict]:
    with database.transaction(profile) as conn:
        return repository.list_own_reservations(conn, user_id)


def list_reservations_page(
    user_id: int, *, page: int = 1, page_size: int = 20, profile: str = "app",
) -> dict:
    if page < 1 or not 1 <= page_size <= 100:
        raise ReservationValidationError("分页参数超出范围")
    with database.transaction(profile) as conn:
        total = repository.count_own_reservations(conn, user_id)
        items = repository.list_own_reservations_page(conn, user_id, page_size, (page - 1) * page_size)
    return {"items": items, "total": total}


def cancel_reservation(
    user_id: int, reservation_id: int, *, now=None, profile: str = "app",
) -> dict:
    current = _current_time(now)
    with database.transaction(profile) as conn:
        audit_service.bind_student(conn, user_id, audit_service.REASON_STUDENT_CANCEL)
        row = repository.find_own_reservation(conn, user_id, reservation_id, for_update=True)
        if row is None:
            raise ReservationNotFound()
        if row["status"] == "CANCELLED":
            return row
        if row["status"] != "BOOKED" or current >= row["start_time"]:
            raise _state_conflict("当前预约状态不允许取消")
        updated = repository.cancel_booked(conn, user_id, reservation_id, current)
        if updated is None:
            raise _state_conflict("当前预约状态不允许取消")
        return updated


def check_in_reservation(
    user_id: int, reservation_id: int, *, now=None, profile: str = "app",
) -> dict:
    current = _current_time(now)
    with database.transaction(profile) as conn:
        audit_service.bind_student(conn, user_id, audit_service.REASON_STUDENT_CHECK_IN)
        row = repository.find_own_reservation(conn, user_id, reservation_id, for_update=True)
        if row is None:
            raise ReservationNotFound()
        if row["status"] == "CHECKED_IN":
            return row
        if row["status"] != "BOOKED":
            raise _state_conflict("当前预约状态不允许签到")
        window_start = row["start_time"] - CHECK_IN_EARLY
        window_end = row["start_time"] + CHECK_IN_LATE
        if not window_start <= current < window_end:
            raise _state_conflict("当前时间不在签到窗口内")
        updated = repository.check_in_booked(conn, user_id, reservation_id, current)
        if updated is None:
            raise _state_conflict("当前预约状态不允许签到")
        return updated


def finish_reservation(
    user_id: int, reservation_id: int, *, now=None, profile: str = "app",
) -> dict:
    current = _current_time(now)
    with database.transaction(profile) as conn:
        audit_service.bind_student(conn, user_id, audit_service.REASON_STUDENT_FINISH)
        row = repository.find_own_reservation(conn, user_id, reservation_id, for_update=True)
        if row is None:
            raise ReservationNotFound()
        if row["status"] == "COMPLETED":
            return row
        if row["status"] != "CHECKED_IN":
            raise _state_conflict("当前预约状态不允许结束")
        if current < row["start_time"] or current > row["end_time"]:
            raise _state_conflict("当前时间不允许提前结束")
        updated = repository.finish_checked_in(conn, user_id, reservation_id, current)
        if updated is None:
            raise _state_conflict("当前预约状态不允许结束")
        return updated
