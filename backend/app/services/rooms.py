"""房间查询服务：参数校验、可用座位筛选与响应组装。"""
from __future__ import annotations

from datetime import datetime

from app import database
from app.repositories import rooms as repository

FILTER_FIELDS = ("has_power", "is_window", "is_quiet")


class RoomQueryError(Exception):
    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "请求参数不符合要求"

    def __init__(self, message: str | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)


class RoomNotFound(RoomQueryError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "房间不存在"


def _parse_time(raw, name: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise RoomQueryError(f"{name} 必须为带偏移量的 ISO 8601 时间")
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        raise RoomQueryError(f"{name} 必须为带偏移量的 ISO 8601 时间") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RoomQueryError(f"{name} 必须为带偏移量的 ISO 8601 时间")
    return parsed


def parse_time_range(start_raw, end_raw, *, required: bool):
    if start_raw is None and end_raw is None:
        if required:
            raise RoomQueryError("必须同时提供 start_time 与 end_time")
        return None
    if start_raw is None or end_raw is None:
        raise RoomQueryError("start_time 与 end_time 必须成对提供")
    start = _parse_time(start_raw, "start_time")
    end = _parse_time(end_raw, "end_time")
    if start >= end:
        raise RoomQueryError("start_time 必须早于 end_time")
    return start, end


def _matches(seat: dict, filters: dict) -> bool:
    for field in FILTER_FIELDS:
        wanted = filters[field]
        if wanted is not None and bool(seat[field]) != wanted:
            return False
    return True


def _filters(has_power, is_window, is_quiet) -> dict:
    return {"has_power": has_power, "is_window": is_window, "is_quiet": is_quiet}


def _room_fields(room: dict) -> dict:
    return {
        "id": room["id"],
        "name": room["name"],
        "building": room["building"],
        "floor": room["floor"],
        "description": room["description"],
        "image_url": room["image_url"],
    }


def _require_room(conn, room_id: int) -> dict:
    room = repository.find_active_room(conn, room_id)
    if room is None:
        raise RoomNotFound()
    return room


def list_rooms(
    *, profile: str = "app", start_time=None, end_time=None,
    has_power=None, is_window=None, is_quiet=None, page: int = 1, page_size: int = 20,
) -> dict:
    if page < 1 or not 1 <= page_size <= 100:
        raise RoomQueryError("分页参数超出范围")
    time_range = parse_time_range(start_time, end_time, required=False)
    filters = _filters(has_power, is_window, is_quiet)
    with database.transaction(profile) as conn:
        total = repository.count_active_rooms(conn)
        rooms = repository.list_active_rooms(conn, page_size, (page - 1) * page_size)
        items = []
        for room in rooms:
            schedule = repository.list_room_schedule(conn, room["id"])
            available_count = None
            if time_range is not None:
                available = repository.list_available_seats(conn, room["id"], time_range[0], time_range[1])
                available_count = sum(1 for seat in available if _matches(seat, filters))
            item = _room_fields(room)
            item["schedule"] = schedule
            item["available_count"] = available_count
            items.append(item)
    return {"items": items, "total": total}


def get_room(*, profile: str = "app", room_id: int, start_time=None, end_time=None) -> dict:
    time_range = parse_time_range(start_time, end_time, required=False)
    with database.transaction(profile) as conn:
        room = _require_room(conn, room_id)
        schedule = repository.list_room_schedule(conn, room_id)
        available_count = None
        if time_range is not None:
            available = repository.list_available_seats(conn, room_id, time_range[0], time_range[1])
            available_count = len(available)
    result = _room_fields(room)
    result["layout_config"] = room["layout_config"]
    result["schedule"] = schedule
    result["available_count"] = available_count
    return result


def get_room_schedule(*, profile: str = "app", room_id: int) -> dict:
    with database.transaction(profile) as conn:
        _require_room(conn, room_id)
        schedule = repository.list_room_schedule(conn, room_id)
    return {"room_id": room_id, "items": schedule, "total": len(schedule)}


def get_room_seats(
    *, profile: str = "app", room_id: int, start_time=None, end_time=None,
    has_power=None, is_window=None, is_quiet=None,
) -> dict:
    time_range = parse_time_range(start_time, end_time, required=True)
    filters = _filters(has_power, is_window, is_quiet)
    with database.transaction(profile) as conn:
        _require_room(conn, room_id)
        seats = repository.list_room_seats(conn, room_id)
        available = repository.list_available_seats(conn, room_id, time_range[0], time_range[1])
    available_ids = {seat["seat_id"] for seat in available}
    items = []
    for seat in seats:
        if not _matches(seat, filters):
            continue
        items.append({
            "id": seat["id"],
            "seat_number": seat["seat_number"],
            "position_x": seat["position_x"],
            "position_y": seat["position_y"],
            "rotation": seat["rotation"],
            "has_power": seat["has_power"],
            "is_window": seat["is_window"],
            "is_quiet": seat["is_quiet"],
            "status": seat["status"],
            "available": seat["status"] == "ACTIVE" and seat["id"] in available_ids,
        })
    return {
        "room_id": room_id,
        "start_time": time_range[0].isoformat(),
        "end_time": time_range[1].isoformat(),
        "items": items,
        "total": len(items),
        "available_count": sum(1 for item in items if item["available"]),
    }


def get_room_availability(
    *, profile: str = "app", room_id: int, start_time=None, end_time=None,
    has_power=None, is_window=None, is_quiet=None,
) -> dict:
    time_range = parse_time_range(start_time, end_time, required=True)
    filters = _filters(has_power, is_window, is_quiet)
    with database.transaction(profile) as conn:
        _require_room(conn, room_id)
        available = repository.list_available_seats(conn, room_id, time_range[0], time_range[1])
    available_count = sum(1 for seat in available if _matches(seat, filters))
    return {
        "room_id": room_id,
        "start_time": time_range[0].isoformat(),
        "end_time": time_range[1].isoformat(),
        "available_count": available_count,
    }
