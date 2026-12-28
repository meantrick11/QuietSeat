"""房间、开放计划、座位布局与可用座位的参数化查询。"""
from __future__ import annotations

_ROOM_COLUMNS = ("id", "name", "building", "floor", "description", "image_url", "layout_config", "status")
_SCHEDULE_COLUMNS = ("weekday", "open_time", "close_time")
_SEAT_COLUMNS = (
    "id", "seat_number", "position_x", "position_y", "rotation",
    "has_power", "is_window", "is_quiet", "status",
)
_AVAILABLE_COLUMNS = (
    "seat_id", "seat_number", "position_x", "position_y", "rotation",
    "has_power", "is_window", "is_quiet",
)


def _rows_as_dicts(columns, rows) -> list[dict]:
    return [dict(zip(columns, row)) for row in rows]


def count_active_rooms(conn) -> int:
    return conn.execute("SELECT count(*) FROM study_rooms WHERE status = 'ACTIVE'").fetchone()[0]


def list_active_rooms(conn, limit: int, offset: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, name, building, floor, description, image_url, layout_config, status"
        " FROM study_rooms WHERE status = 'ACTIVE' ORDER BY id LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()
    return _rows_as_dicts(_ROOM_COLUMNS, rows)


def find_active_room(conn, room_id: int):
    row = conn.execute(
        "SELECT id, name, building, floor, description, image_url, layout_config, status"
        " FROM study_rooms WHERE id = %s AND status = 'ACTIVE'",
        (room_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(_ROOM_COLUMNS, row))


def list_room_schedule(conn, room_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT weekday, to_char(open_time, 'HH24:MI'), to_char(close_time, 'HH24:MI')"
        " FROM room_schedules WHERE room_id = %s ORDER BY weekday",
        (room_id,),
    ).fetchall()
    return _rows_as_dicts(_SCHEDULE_COLUMNS, rows)


def list_room_seats(conn, room_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status"
        " FROM seats WHERE room_id = %s"
        " ORDER BY position_y, position_x, seat_number, id",
        (room_id,),
    ).fetchall()
    return _rows_as_dicts(_SEAT_COLUMNS, rows)


def list_available_seats(conn, room_id: int, start_time, end_time) -> list[dict]:
    rows = conn.execute(
        "SELECT seat_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet"
        " FROM get_available_seats(%s, %s, %s) ORDER BY seat_number, seat_id",
        (room_id, start_time, end_time),
    ).fetchall()
    return _rows_as_dicts(_AVAILABLE_COLUMNS, rows)
