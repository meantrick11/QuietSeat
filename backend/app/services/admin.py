"""管理端业务服务：鉴权后的字段白名单、固定锁序、事务上下文与冲突判定。"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable

import psycopg

from app import database
from app.repositories import admin as repository

SHANGHAI = timezone(timedelta(hours=8))
CHECK_IN_LATE = timedelta(minutes=15)
ROOM_STATUSES = {"ACTIVE", "DISABLED"}
SEAT_STATUSES = {"ACTIVE", "MAINTENANCE", "DISABLED"}
RESERVATION_STATUSES = {"BOOKED", "CHECKED_IN", "COMPLETED", "CANCELLED", "NO_SHOW"}
ROTATIONS = {0, 90, 180, 270}
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
EXTRA_KEYS = ("conflict_count", "conflicts", "current", "existing_id", "field")


class AdminError(Exception):
    status_code = 400
    code = "ADMIN_ERROR"
    default_message = "管理请求失败"

    def __init__(self, message: str | None = None, *, code: str | None = None, extra: dict | None = None):
        if code is not None:
            self.code = code
        self.message = message or self.default_message
        self.extra = {key: value for key, value in (extra or {}).items() if key in EXTRA_KEYS}
        super().__init__(self.message)


class AdminValidationError(AdminError):
    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "请求参数不符合要求"


class AdminNotFound(AdminError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "资源不存在"


class AdminForbidden(AdminError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "权限不足"


class AdminConflict(AdminError):
    status_code = 409
    default_message = "请求与当前资源状态冲突"


def _current_time(clock) -> datetime:
    if clock is None:
        value = datetime.now(timezone.utc)
    else:
        value = clock() if callable(clock) else clock
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("管理端当前时间必须带时区")
    return value


def _require_text(value, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise AdminValidationError(f"{field} 必须为文本")
    text = value.strip()
    if not text:
        raise AdminValidationError(f"{field} 不能为空")
    if len(text) > max_length:
        raise AdminValidationError(f"{field} 长度超出限制")
    return text


def _optional_text(value, field: str, max_length: int):
    if value is None:
        return None
    if not isinstance(value, str):
        raise AdminValidationError(f"{field} 必须为文本或空值")
    text = value.strip()
    if len(text) > max_length:
        raise AdminValidationError(f"{field} 长度超出限制")
    return text if text else None


def _require_reason(value) -> str:
    return _require_text(value, "操作原因", 200)


def _parse_aware_datetime(value, field: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            raise AdminValidationError(f"{field} 必须为带偏移量的 ISO 8601 时间") from None
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise AdminValidationError(f"{field} 必须为带偏移量的 ISO 8601 时间")
    return value


def _parse_hhmm(value, field: str) -> tuple[str, time]:
    if not isinstance(value, str) or not TIME_RE.fullmatch(value.strip()):
        raise AdminValidationError(f"{field} 必须为 HH:MM 格式")
    text = value.strip()
    return text, time.fromisoformat(text)


def _normalize_window(raw, *, validate_order: bool) -> tuple[str, str, time, time] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise AdminValidationError("开放时段格式无效")
    if set(raw) != {"open_time", "close_time"}:
        raise AdminValidationError("开放时段仅允许 open_time 与 close_time")
    open_text, open_time = _parse_hhmm(raw.get("open_time"), "open_time")
    close_text, close_time = _parse_hhmm(raw.get("close_time"), "close_time")
    if validate_order and open_time >= close_time:
        raise AdminValidationError("开放开始时间必须早于结束时间")
    return open_text, close_text, open_time, close_time


def _normalize_date(value, field: str) -> date:
    if not isinstance(value, str):
        raise AdminValidationError(f"{field} 必须为 YYYY-MM-DD 日期")
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        raise AdminValidationError(f"{field} 必须为 YYYY-MM-DD 日期") from None
    if parsed.isoformat() != value.strip():
        raise AdminValidationError(f"{field} 必须为 YYYY-MM-DD 日期")
    return parsed


def _shanghai_day_bounds(day: date) -> tuple[datetime, datetime]:
    if day >= date.max:
        raise AdminValidationError("日期超出可支持查询范围")
    next_day = day + timedelta(days=1)
    lower = datetime(day.year, day.month, day.day, tzinfo=SHANGHAI)
    upper = datetime(next_day.year, next_day.month, next_day.day, tzinfo=SHANGHAI)
    return lower, upper


def _normalize_pagination(page: int, page_size: int) -> tuple[int, int]:
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise AdminValidationError("page 必须为正整数")
    if not isinstance(page_size, int) or isinstance(page_size, bool) or not 1 <= page_size <= 100:
        raise AdminValidationError("page_size 必须在 1 至 100 之间")
    return page, page_size


def _conflict_details(rows: list[dict]) -> dict:
    return {"conflict_count": len(rows), "conflicts": rows[:10]}


def _raise_active_conflict(rows: list[dict], message: str = "存在有效预约，变更未保存。"):
    raise AdminConflict(message, code="ACTIVE_RESERVATION_CONFLICT", extra=_conflict_details(rows))


def _raise_stale(current: dict, message: str = "资源已被其他操作修改，请刷新后重试。"):
    raise AdminConflict(message, code="STALE_WRITE", extra={"current": current})


def _raise_duplicate(message: str = "资源已存在。", *, existing_id=None, field: str | None = None):
    extra = {}
    if existing_id is not None:
        extra["existing_id"] = existing_id
    if field is not None:
        extra["field"] = field
    raise AdminConflict(message, code="DUPLICATE_RESOURCE", extra=extra)


def _room_detail(conn, room: dict) -> dict:
    schedules = repository.list_room_schedules(conn, room["id"])
    full_schedules = [
        schedules.get(weekday, {"weekday": weekday, "open_time": None, "close_time": None})
        for weekday in range(1, 8)
    ]
    seats = repository.list_admin_seats(conn, room["id"])
    return {
        "id": room["id"],
        "name": room["name"],
        "building": room["building"],
        "floor": room["floor"],
        "description": room["description"],
        "status": room["status"],
        "layout_config": room["layout_config"],
        "seat_count": len(seats),
        "maintenance_count": sum(1 for seat in seats if seat["status"] == "MAINTENANCE"),
        "schedules": full_schedules,
        "seats": seats,
    }


def _room_list_item(room: dict) -> dict:
    return {
        "id": room["id"],
        "name": room["name"],
        "building": room["building"],
        "floor": room["floor"],
        "description": room["description"],
        "status": room["status"],
        "seat_count": room["seat_count"],
        "maintenance_count": room["maintenance_count"],
    }


def _user_public(row: dict) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "real_name": row["real_name"],
        "status": row["status"],
        "restricted_until": row["restricted_until"],
        "updated_at": row["updated_at"],
    }


def _seat_public(row: dict) -> dict:
    return {key: row[key] for key in repository.SEAT_COLUMNS}


def _normalize_room_changes(changes: dict, expected: dict, *, check_expected: bool):
    if not isinstance(changes, dict) or not changes:
        raise AdminValidationError("changes 不能为空")
    if not isinstance(expected, dict) or set(changes) != set(expected):
        raise AdminValidationError("expected 必须与 changes 字段一一对应")
    unknown = set(changes) - set(repository.ALLOWED_ROOM_FIELDS)
    if unknown:
        raise AdminValidationError("changes 含不允许修改的字段")
    normalized_changes = {}
    for key, value in changes.items():
        if key in {"name", "building"}:
            normalized_changes[key] = _require_text(value, key, 100)
        elif key == "floor":
            if not isinstance(value, int) or isinstance(value, bool) or not -32768 <= value <= 32767:
                raise AdminValidationError("floor 必须为有效整数楼层")
            normalized_changes[key] = value
        elif key == "description":
            normalized_changes[key] = _optional_text(value, key, 1000)
        elif key == "status":
            if value not in ROOM_STATUSES:
                raise AdminValidationError("status 仅允许 ACTIVE 或 DISABLED")
            normalized_changes[key] = value
    normalized_expected = {}
    for key, value in expected.items():
        if key in {"name", "building"}:
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
                raise AdminValidationError("expected 的文本字段无效")
            normalized_expected[key] = value.strip()
        elif key == "floor":
            if not isinstance(value, int) or isinstance(value, bool) or not -32768 <= value <= 32767:
                raise AdminValidationError("expected.floor 必须为有效整数楼层")
            normalized_expected[key] = value
        elif key == "description":
            normalized_expected[key] = _optional_text(value, key, 1000)
        elif key == "status":
            if value not in ROOM_STATUSES:
                raise AdminValidationError("expected.status 仅允许 ACTIVE 或 DISABLED")
            normalized_expected[key] = value
    if check_expected and set(normalized_changes) != set(normalized_expected):
        raise AdminValidationError("expected 必须与 changes 字段一一对应")
    return normalized_changes, normalized_expected


def list_rooms(*, profile: str = "app", q=None, status=None, page=1, page_size=20) -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    if q is not None:
        q = _require_text(q, "q", 100)
    if status is not None and status not in ROOM_STATUSES:
        raise AdminValidationError("status 仅允许 ACTIVE 或 DISABLED")
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        total = repository.count_admin_rooms(conn, q, status)
        items = repository.list_admin_rooms(conn, q, status, page_size, (page - 1) * page_size)
    return {
        "items": [_room_list_item(item) for item in items],
        "total": total, "page": page, "page_size": page_size,
    }


def get_room(room_id: int, *, profile: str = "app", clock=None) -> dict:
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        room = repository.find_room(conn, room_id)
        if room is None:
            raise AdminNotFound("房间不存在")
        return _room_detail(conn, room)


def _normalize_seat_create(seat: dict, index: int) -> dict:
    if not isinstance(seat, dict):
        raise AdminValidationError(f"seats[{index}] 格式无效")
    allowed = {"seat_number", "position_x", "position_y", "rotation", "has_power", "is_window", "is_quiet"}
    if set(seat) - allowed:
        raise AdminValidationError("座位包含不允许的字段")
    seat_number = _require_text(seat.get("seat_number"), f"seats[{index}].seat_number", 16)
    x = seat.get("position_x")
    y = seat.get("position_y")
    if not isinstance(x, int) or isinstance(x, bool) or not 0 <= x <= 2147483647:
        raise AdminValidationError("position_x 必须为 0 至 2147483647 的整数")
    if not isinstance(y, int) or isinstance(y, bool) or not 0 <= y <= 2147483647:
        raise AdminValidationError("position_y 必须为 0 至 2147483647 的整数")
    rotation = seat.get("rotation", 0)
    if not isinstance(rotation, int) or isinstance(rotation, bool) or rotation not in ROTATIONS:
        raise AdminValidationError("rotation 仅允许 0、90、180、270")
    normalized = {
        "seat_number": seat_number, "position_x": x, "position_y": y, "rotation": rotation,
    }
    for key in ("has_power", "is_window", "is_quiet"):
        value = seat.get(key, False)
        if not isinstance(value, bool):
            raise AdminValidationError(f"{key} 必须为布尔值")
        normalized[key] = value
    return normalized


def create_room(data: dict, *, operator_id: int, profile: str = "app", clock=None) -> dict:
    reason = _require_reason(data.get("reason"))
    name = _require_text(data.get("name"), "name", 100)
    building = _require_text(data.get("building"), "building", 100)
    floor = data.get("floor")
    if not isinstance(floor, int) or isinstance(floor, bool) or not -32768 <= floor <= 32767:
        raise AdminValidationError("floor 必须为有效整数楼层")
    description = _optional_text(data.get("description"), "description", 1000)
    raw_seats = data.get("seats")
    if not isinstance(raw_seats, list) or not raw_seats:
        raise AdminValidationError("seats 至少包含一个座位")
    raw_schedules = data.get("schedules", [])
    if not isinstance(raw_schedules, list):
        raise AdminValidationError("schedules 必须为数组")
    if len(raw_schedules) > 7:
        raise AdminValidationError("schedules 最多包含七天")
    seats = [_normalize_seat_create(seat, index) for index, seat in enumerate(raw_seats)]
    seat_numbers = [seat["seat_number"] for seat in seats]
    if len(set(seat_numbers)) != len(seat_numbers):
        _raise_duplicate("同一房间座号重复。", field="seats.seat_number")
    positions = [(seat["position_x"], seat["position_y"]) for seat in seats]
    if len(set(positions)) != len(positions):
        _raise_duplicate("同一房间座位坐标重复。", field="seats.position")
    schedules = []
    seen_weekdays = set()
    for raw in raw_schedules:
        if not isinstance(raw, dict) or set(raw) != {"weekday", "open_time", "close_time"}:
            raise AdminValidationError("schedules 条目格式无效")
        weekday = raw["weekday"]
        if not isinstance(weekday, int) or isinstance(weekday, bool) or not 1 <= weekday <= 7:
            raise AdminValidationError("weekday 必须为 1 至 7")
        if weekday in seen_weekdays:
            _raise_duplicate("同一星期存在重复计划。", field="schedules.weekday")
        seen_weekdays.add(weekday)
        open_text, open_time = _parse_hhmm(raw["open_time"], "open_time")
        close_text, close_time = _parse_hhmm(raw["close_time"], "close_time")
        if open_time >= close_time:
            raise AdminValidationError("开放开始时间必须早于结束时间")
        schedules.append((weekday, open_time, close_time))
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        _current_time(clock)
        existing_id = repository.find_room_by_location(conn, building, floor, name)
        if existing_id is not None:
            _raise_duplicate("相同楼宇、楼层已有同名空间。", existing_id=existing_id, field="building/floor/name")
        try:
            room = repository.insert_room(conn, name, building, floor, description)
            for seat in seats:
                repository.insert_seat(conn, room["id"], seat)
            for weekday, open_time, close_time in schedules:
                repository.insert_schedule(conn, room["id"], weekday, open_time, close_time)
        except psycopg.errors.UniqueViolation as exc:
            constraint = getattr(exc.diag, "constraint_name", None) or ""
            if "study_rooms" in constraint:
                _raise_duplicate("相同楼宇、楼层已有同名空间。", field="building/floor/name")
            if "seat_number" in constraint:
                _raise_duplicate("同一房间座号重复。", field="seats.seat_number")
            _raise_duplicate("同一房间座位坐标重复。", field="seats.position")
        except psycopg.errors.CheckViolation:
            raise AdminValidationError("房间或座位数据不符合约束") from None
        return _room_detail(conn, room)


def patch_room(room_id: int, changes: dict, expected: dict, reason: str, *,
               operator_id: int, profile: str = "app", clock=None) -> dict:
    reason = _require_reason(reason)
    normalized_changes, normalized_expected = _normalize_room_changes(changes, expected, check_expected=True)
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        room = repository.lock_room(conn, room_id)
        if room is None:
            raise AdminNotFound("房间不存在")
        _current_time(clock)
        if any(room[key] != value for key, value in normalized_expected.items()):
            _raise_stale({key: room[key] for key in repository.ALLOWED_ROOM_FIELDS})
        if normalized_changes.get("status") == "DISABLED":
            conflicts = repository.active_conflicts_for_room(conn, room_id)
            if conflicts:
                _raise_active_conflict(conflicts)
        if any(room[key] != value for key, value in normalized_changes.items()):
            for key in ("building", "floor", "name"):
                if key in normalized_changes:
                    existing_id = repository.find_room_by_location(
                        conn, normalized_changes.get("building", room["building"]),
                        normalized_changes.get("floor", room["floor"]),
                        normalized_changes.get("name", room["name"]), exclude_id=room_id,
                    )
                    if existing_id is not None:
                        _raise_duplicate("相同楼宇、楼层已有同名空间。", existing_id=existing_id, field="building/floor/name")
                    break
            try:
                repository.update_room_fields(conn, room_id, normalized_changes)
            except psycopg.errors.UniqueViolation:
                _raise_duplicate("相同楼宇、楼层已有同名空间。", field="building/floor/name")
            except psycopg.errors.CheckViolation:
                raise AdminValidationError("房间数据不符合约束") from None
        return _room_detail(conn, repository.find_room(conn, room_id))


def _normalize_seat_changes(changes: dict, expected: dict):
    if not isinstance(changes, dict) or not changes:
        raise AdminValidationError("changes 不能为空")
    if not isinstance(expected, dict) or set(changes) != set(expected):
        raise AdminValidationError("expected 必须与 changes 字段一一对应")
    if set(changes) - set(repository.ALLOWED_SEAT_FIELDS):
        raise AdminValidationError("changes 含不允许修改的字段")
    normalized_changes = {}
    for key, value in changes.items():
        if key == "status":
            if value not in SEAT_STATUSES:
                raise AdminValidationError("status 仅允许 ACTIVE、MAINTENANCE 或 DISABLED")
            normalized_changes[key] = value
        else:
            if not isinstance(value, bool):
                raise AdminValidationError(f"{key} 必须为布尔值")
            normalized_changes[key] = value
    normalized_expected = {}
    for key, value in expected.items():
        if key == "status":
            if value not in SEAT_STATUSES:
                raise AdminValidationError("expected.status 无效")
            normalized_expected[key] = value
        else:
            if not isinstance(value, bool):
                raise AdminValidationError(f"expected.{key} 必须为布尔值")
            normalized_expected[key] = value
    return normalized_changes, normalized_expected


def patch_seat(seat_id: int, changes: dict, expected: dict, reason: str, *,
               operator_id: int, profile: str = "app", clock=None) -> dict:
    reason = _require_reason(reason)
    normalized_changes, normalized_expected = _normalize_seat_changes(changes, expected)
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        room_id = repository.find_seat_room(conn, seat_id)
        if room_id is None:
            raise AdminNotFound("座位不存在")
        room = repository.lock_room(conn, room_id)
        if room is None:
            raise AdminNotFound("房间不存在")
        seat = repository.lock_seat(conn, seat_id)
        if seat is None or seat["room_id"] != room_id:
            raise AdminNotFound("座位不存在")
        _current_time(clock)
        if any(seat[key] != value for key, value in normalized_expected.items()):
            _raise_stale({key: seat[key] for key in repository.ALLOWED_SEAT_FIELDS})
        if normalized_changes.get("status") in {"MAINTENANCE", "DISABLED"}:
            conflicts = repository.active_conflicts_for_seat(conn, seat_id)
            if conflicts:
                _raise_active_conflict(conflicts, "座位存在有效预约，变更未保存。")
        if any(seat[key] != value for key, value in normalized_changes.items()):
            updated = repository.update_seat_fields(conn, seat_id, normalized_changes)
            return _seat_public(updated)
        return _seat_public(seat)


def put_schedule(room_id: int, weekday: int, expected, schedule, reason: str, *,
                 operator_id: int, profile: str = "app", clock=None) -> dict:
    if not isinstance(weekday, int) or isinstance(weekday, bool) or not 1 <= weekday <= 7:
        raise AdminValidationError("weekday 必须为 1 至 7")
    reason = _require_reason(reason)
    expected_window = _normalize_window(expected, validate_order=False)
    new_window = _normalize_window(schedule, validate_order=True)
    expected_compare = None if expected_window is None else {
        "open_time": expected_window[0], "close_time": expected_window[1],
    }
    new_compare = None if new_window is None else {
        "open_time": new_window[0], "close_time": new_window[1],
    }
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        room = repository.lock_room(conn, room_id)
        if room is None:
            raise AdminNotFound("房间不存在")
        _current_time(clock)
        current = repository.find_schedule(conn, room_id, weekday)
        current_compare = None if current is None else {
            "open_time": current["open_time"], "close_time": current["close_time"],
        }
        if current_compare != expected_compare:
            _raise_stale({
                "weekday": weekday,
                "open_time": None if current is None else current["open_time"],
                "close_time": None if current is None else current["close_time"],
            })
        if new_compare == current_compare:
            return {
                "weekday": weekday,
                "open_time": None if new_compare is None else new_compare["open_time"],
                "close_time": None if new_compare is None else new_compare["close_time"],
            }
        if new_window is None:
            conflicts = repository.active_conflicts_for_schedule(conn, room_id, weekday, None, None)
        else:
            conflicts = repository.active_conflicts_for_schedule(
                conn, room_id, weekday, new_window[2], new_window[3],
            )
        if conflicts:
            _raise_active_conflict(conflicts, "开放计划存在有效预约，变更未保存。")
        if new_window is None:
            repository.delete_schedule(conn, room_id, weekday)
        else:
            repository.upsert_schedule(conn, room_id, weekday, new_window[2], new_window[3])
        return {
            "weekday": weekday,
            "open_time": None if new_window is None else new_window[0],
            "close_time": None if new_window is None else new_window[1],
        }


def _closure_range(from_raw, to_raw):
    if (from_raw is None) != (to_raw is None):
        raise AdminValidationError("from 与 to 必须成对提供")
    if from_raw is None:
        return None, None
    from_date = _normalize_date(from_raw, "from")
    to_date = _normalize_date(to_raw, "to")
    if from_date > to_date:
        raise AdminValidationError("from 不得晚于 to")
    if to_date >= date.max:
        raise AdminValidationError("日期查询上界超出可支持范围")
    try:
        lower, _ = _shanghai_day_bounds(from_date)
        _, upper = _shanghai_day_bounds(to_date)
    except OverflowError:
        raise AdminValidationError("日期查询区间无法构造") from None
    return lower, upper


def list_closures(room_id: int, from_raw=None, to_raw=None, *, page=1, page_size=20,
                  profile: str = "app") -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    lower, upper = _closure_range(from_raw, to_raw)
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        if repository.find_room(conn, room_id) is None:
            raise AdminNotFound("房间不存在")
        total = repository.count_room_closures(conn, room_id, lower, upper)
        items = repository.list_room_closures(
            conn, room_id, lower, upper, page_size, (page - 1) * page_size,
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _merge_intervals(intervals: list[tuple[datetime, datetime]]):
    ordered = sorted(intervals, key=lambda item: (item[0], item[1]))
    merged = []
    for start, end in ordered:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        elif end > merged[-1][1]:
            merged[-1][1] = end
    return [(start, end) for start, end in merged]


def create_closure(room_id: int, start_raw, end_raw, reason: str, *,
                   operator_id: int, profile: str = "app", clock=None) -> dict:
    reason = _require_reason(reason)
    start_time = _parse_aware_datetime(start_raw, "start_time")
    end_time = _parse_aware_datetime(end_raw, "end_time")
    if start_time >= end_time:
        raise AdminValidationError("闭馆开始时间必须早于结束时间")
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        room = repository.lock_room(conn, room_id)
        if room is None:
            raise AdminNotFound("房间不存在")
        _current_time(clock)
        existing_id = repository.find_exact_closure(conn, room_id, start_time, end_time)
        if existing_id is not None:
            _raise_duplicate("相同区间的闭馆已存在。", existing_id=existing_id, field="start_time/end_time")
        existing = repository.list_closures_for_room(conn, room_id)
        intervals = [(row[1], row[2]) for row in existing] + [(start_time, end_time)]
        merged = _merge_intervals(intervals)
        active = repository.list_active_reservations_for_room(conn, room_id)
        conflicts = [
            row for row in active
            if any(row["start_time"] < end and row["end_time"] > start for start, end in merged)
        ]
        if conflicts:
            _raise_active_conflict(conflicts, "临时闭馆存在有效预约，变更未保存。")
        return repository.insert_closure(conn, room_id, start_time, end_time, reason)


def list_users(*, profile: str = "app", q=None, restricted=None, page=1, page_size=20,
               clock=None) -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    if q is not None:
        q = _require_text(q, "q", 100)
    if restricted is not None and not isinstance(restricted, bool):
        raise AdminValidationError("restricted 必须为布尔值")
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        now = _current_time(clock)
        total = repository.count_students(conn, q, restricted, now)
        items = repository.list_students(
            conn, q, restricted, now, page_size, (page - 1) * page_size,
        )
    return {
        "items": [_user_public(item) for item in items],
        "total": total, "page": page, "page_size": page_size,
    }


def patch_user(user_id: int, restricted_until, expected_updated_at, reason: str, *,
               operator_id: int, profile: str = "app", clock=None) -> dict:
    reason = _require_reason(reason)
    new_restricted = None
    if restricted_until is not None:
        new_restricted = _parse_aware_datetime(restricted_until, "restricted_until")
    expected_updated = _parse_aware_datetime(expected_updated_at, "expected_updated_at")
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        user = repository.lock_user_for_update(conn, user_id)
        if user is None or user["role"] != "STUDENT":
            raise AdminNotFound("学生不存在")
        now = _current_time(clock)
        if user["updated_at"] != expected_updated:
            _raise_stale({"restricted_until": user["restricted_until"], "updated_at": user["updated_at"]})
        if new_restricted is not None and new_restricted <= now:
            raise AdminValidationError("restricted_until 必须晚于当前时间或为空")
        if user["restricted_until"] == new_restricted:
            return _user_public(user)
        updated = repository.update_user_restriction(conn, user_id, new_restricted, now)
        return _user_public(updated)


def list_admin_reservations(
    *, date_raw=None, room_id=None, seat_id=None, status=None, user_id=None, q=None,
    page=1, page_size=20, profile: str = "app",
) -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    local_lower = local_upper = None
    if date_raw is not None:
        local_date = _normalize_date(date_raw, "date")
        local_lower, local_upper = _shanghai_day_bounds(local_date)
    for field, value in (("room_id", room_id), ("seat_id", seat_id), ("user_id", user_id)):
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value <= 0):
            raise AdminValidationError(f"{field} 必须为正整数")
    if status is not None and status not in RESERVATION_STATUSES:
        raise AdminValidationError("status 无效")
    if q is not None:
        q = _require_text(q, "q", 100)
    filters = {"room_id": room_id, "seat_id": seat_id, "status": status, "user_id": user_id, "q": q}
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        total = repository.count_admin_reservations(conn, filters, local_lower, local_upper)
        items = repository.list_admin_reservations(
            conn, filters, local_lower, local_upper, page_size, (page - 1) * page_size,
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def list_violations(
    *, user_id=None, reservation_id=None, from_raw=None, to_raw=None,
    page=1, page_size=20, profile: str = "app",
) -> dict:
    page, page_size = _normalize_pagination(page, page_size)
    for field, value in (("user_id", user_id), ("reservation_id", reservation_id)):
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value <= 0):
            raise AdminValidationError(f"{field} 必须为正整数")
    from_day = _normalize_date(from_raw, "from") if from_raw is not None else None
    to_day = _normalize_date(to_raw, "to") if to_raw is not None else None
    if from_day is not None and to_day is not None and from_day > to_day:
        raise AdminValidationError("from 不得晚于 to")
    lower = _shanghai_day_bounds(from_day)[0] if from_day is not None else None
    upper = _shanghai_day_bounds(to_day)[1] if to_day is not None else None
    filters = {"user_id": user_id, "reservation_id": reservation_id}
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        total = repository.count_violations(conn, filters, lower, upper)
        items = repository.list_violations(
            conn, filters, lower, upper, page_size, (page - 1) * page_size,
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def cancel_reservation_admin(
    reservation_id: int, reason: str, expected_status: str, *,
    operator_id: int, profile: str = "app", clock=None,
) -> dict:
    reason = _require_reason(reason)
    if expected_status != "BOOKED":
        raise AdminValidationError("expected_status 必须为 BOOKED")
    with database.transaction(profile) as conn:
        repository.set_write_context(conn, operator_id, reason)
        row = repository.lock_reservation_for_update(conn, reservation_id)
        if row is None:
            raise AdminNotFound("预约不存在")
        now = _current_time(clock)
        if row["status"] == "CANCELLED":
            return repository.get_admin_reservation(conn, reservation_id)
        if row["status"] == "CHECKED_IN":
            raise AdminConflict("已签到预约不可由管理员取消。", code="RESERVATION_STATE_CONFLICT")
        if row["status"] != "BOOKED":
            raise AdminConflict("当前预约状态不允许管理取消。", code="RESERVATION_STATE_CONFLICT")
        if now >= row["start_time"] + CHECK_IN_LATE:
            raise AdminConflict(
                "预约已超过签到截止时间，处于待结算状态，不能管理取消。",
                code="RESERVATION_STATE_CONFLICT",
            )
        changed = repository.admin_cancel_booked(conn, reservation_id, now, reason)
        if not changed:
            raise AdminConflict("当前预约状态不允许管理取消。", code="RESERVATION_STATE_CONFLICT")
        return repository.get_admin_reservation(conn, reservation_id)
