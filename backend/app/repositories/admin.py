"""管理端数据访问：参数化 SQL、固定锁序与稳定分页查询。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.repositories import audit as audit_repository

SHANGHAI = timezone(timedelta(hours=8))

ROOM_COLUMNS = ("id", "name", "building", "floor", "description", "status", "layout_config")
ROOM_PUBLIC_COLUMNS = ("id", "name", "building", "floor", "description", "status")
SEAT_COLUMNS = (
    "id", "room_id", "seat_number", "position_x", "position_y", "rotation",
    "has_power", "is_window", "is_quiet", "status",
)
USER_ADMIN_COLUMNS = (
    "id", "username", "real_name", "status", "restricted_until", "updated_at",
)
RESERVATION_ADMIN_COLUMNS = (
    "id", "user_id", "username", "real_name", "room_id", "room_name",
    "seat_id", "seat_number", "start_time", "end_time", "status",
    "updated_at", "cancelled_at", "cancel_reason",
)
RESERVATION_COLUMNS = (
    "id", "user_id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    "created_at", "updated_at",
)

OPERATOR_SETTING = audit_repository.OPERATOR_SETTING
REASON_SETTING = audit_repository.REASON_SETTING
VIOLATION_COLUMNS = (
    "id", "reservation_id", "user_id", "username", "real_name", "type", "created_at",
)
ALLOWED_ROOM_FIELDS = ("name", "building", "floor", "description", "status")
ALLOWED_SEAT_FIELDS = ("status", "has_power", "is_window", "is_quiet")


def _as_dict(columns, row):
    if row is None:
        return None
    return dict(zip(columns, row))


def set_write_context(conn, operator_id: int, reason: str) -> None:
    audit_repository.bind_actor(conn, "ADMIN", operator_id, reason)


def begin_read_snapshot(conn) -> None:
    audit_repository.begin_read_snapshot(conn)


def find_room(conn, room_id: int):
    row = conn.execute(
        "SELECT id, name, building, floor, description, status, layout_config"
        " FROM study_rooms WHERE id = %s",
        (room_id,),
    ).fetchone()
    return _as_dict(ROOM_COLUMNS, row)


def lock_room(conn, room_id: int):
    row = conn.execute(
        "SELECT id, name, building, floor, description, status, layout_config"
        " FROM study_rooms WHERE id = %s FOR UPDATE",
        (room_id,),
    ).fetchone()
    return _as_dict(ROOM_COLUMNS, row)


def find_room_by_location(conn, building: str, floor: int, name: str, *, exclude_id=None):
    if exclude_id is None:
        row = conn.execute(
            "SELECT id FROM study_rooms WHERE building = %s AND floor = %s AND name = %s",
            (building, floor, name),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM study_rooms"
            " WHERE building = %s AND floor = %s AND name = %s AND id <> %s",
            (building, floor, name, exclude_id),
        ).fetchone()
    return None if row is None else row[0]


def count_admin_rooms(conn, q: str | None, status: str | None) -> int:
    where, params = _room_where(q, status)
    return conn.execute(f"SELECT count(*) FROM study_rooms r{where}", params).fetchone()[0]


def list_admin_rooms(conn, q: str | None, status: str | None, limit: int, offset: int) -> list[dict]:
    where, params = _room_where(q, status)
    rows = conn.execute(
        "SELECT r.id, r.name, r.building, r.floor, r.description, r.status,"
        " (SELECT count(*) FROM seats s WHERE s.room_id = r.id) AS seat_count,"
        " (SELECT count(*) FROM seats s WHERE s.room_id = r.id AND s.status = 'MAINTENANCE') AS maintenance_count"
        f" FROM study_rooms r{where} ORDER BY r.id LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    columns = ("id", "name", "building", "floor", "description", "status", "seat_count", "maintenance_count")
    return [_as_dict(columns, row) for row in rows]


def _room_where(q: str | None, status: str | None):
    clauses = []
    params = []
    if status is not None:
        clauses.append("r.status = %s")
        params.append(status)
    if q:
        clauses.append(
            "position(lower(%s) in lower(r.name || ' ' || r.building || ' ' || COALESCE(r.description, ''))) > 0"
        )
        params.append(q)
    return ((" WHERE " + " AND ".join(clauses)) if clauses else ""), params


def list_room_schedules(conn, room_id: int) -> dict[int, dict]:
    rows = conn.execute(
        "SELECT weekday, to_char(open_time, 'HH24:MI'), to_char(close_time, 'HH24:MI')"
        " FROM room_schedules WHERE room_id = %s ORDER BY weekday",
        (room_id,),
    ).fetchall()
    return {
        row[0]: {"weekday": row[0], "open_time": row[1], "close_time": row[2]}
        for row in rows
    }


def list_admin_seats(conn, room_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status"
        " FROM seats WHERE room_id = %s ORDER BY position_y, position_x, seat_number, id",
        (room_id,),
    ).fetchall()
    return [_as_dict(SEAT_COLUMNS, row) for row in rows]


def find_seat(conn, seat_id: int):
    row = conn.execute(
        "SELECT id, room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status FROM seats WHERE id = %s",
        (seat_id,),
    ).fetchone()
    return _as_dict(SEAT_COLUMNS, row)


def find_seat_room(conn, seat_id: int):
    row = conn.execute("SELECT room_id FROM seats WHERE id = %s", (seat_id,)).fetchone()
    return None if row is None else row[0]


def lock_seat(conn, seat_id: int):
    row = conn.execute(
        "SELECT id, room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status FROM seats WHERE id = %s FOR UPDATE",
        (seat_id,),
    ).fetchone()
    return _as_dict(SEAT_COLUMNS, row)


def insert_room(conn, name: str, building: str, floor: int, description: str | None) -> dict:
    row = conn.execute(
        "INSERT INTO study_rooms (name, building, floor, description, status)"
        " VALUES (%s, %s, %s, %s, 'DISABLED')"
        " RETURNING id, name, building, floor, description, status, layout_config",
        (name, building, floor, description),
    ).fetchone()
    return _as_dict(ROOM_COLUMNS, row)


def insert_seat(conn, room_id: int, seat: dict) -> dict:
    row = conn.execute(
        "INSERT INTO seats (room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'ACTIVE')"
        " RETURNING id, room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status",
        (
            room_id, seat["seat_number"], seat["position_x"], seat["position_y"], seat["rotation"],
            seat["has_power"], seat["is_window"], seat["is_quiet"],
        ),
    ).fetchone()
    return _as_dict(SEAT_COLUMNS, row)


def insert_schedule(conn, room_id: int, weekday: int, open_time: time, close_time: time) -> None:
    conn.execute(
        "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
        " VALUES (%s, %s, %s, %s)",
        (room_id, weekday, open_time, close_time),
    )


def update_room_fields(conn, room_id: int, changes: dict) -> None:
    keys = [key for key in ALLOWED_ROOM_FIELDS if key in changes]
    if not keys:
        return
    assignments = ", ".join(f"{key} = %s" for key in keys)
    conn.execute(
        f"UPDATE study_rooms SET {assignments} WHERE id = %s",
        (*(changes[key] for key in keys), room_id),
    )


def update_seat_fields(conn, seat_id: int, changes: dict) -> dict:
    keys = [key for key in ALLOWED_SEAT_FIELDS if key in changes]
    if not keys:
        return find_seat(conn, seat_id)
    assignments = ", ".join(f"{key} = %s" for key in keys)
    row = conn.execute(
        f"UPDATE seats SET {assignments} WHERE id = %s"
        " RETURNING id, room_id, seat_number, position_x, position_y, rotation,"
        " has_power, is_window, is_quiet, status",
        (*(changes[key] for key in keys), seat_id),
    ).fetchone()
    return _as_dict(SEAT_COLUMNS, row)


def active_conflicts_for_seat(conn, seat_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT r.id, s.seat_number, r.status, r.start_time, r.end_time"
        " FROM reservations r JOIN seats s ON s.id = r.seat_id"
        " WHERE r.seat_id = %s AND r.status IN ('BOOKED', 'CHECKED_IN')"
        " ORDER BY r.start_time, r.id",
        (seat_id,),
    ).fetchall()
    return _conflict_dicts(rows)


def active_conflicts_for_room(conn, room_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT r.id, s.seat_number, r.status, r.start_time, r.end_time"
        " FROM reservations r JOIN seats s ON s.id = r.seat_id"
        " WHERE s.room_id = %s AND r.status IN ('BOOKED', 'CHECKED_IN')"
        " ORDER BY r.start_time, r.id",
        (room_id,),
    ).fetchall()
    return _conflict_dicts(rows)


def active_conflicts_for_schedule(
    conn, room_id: int, weekday: int, open_time: time | None, close_time: time | None,
) -> list[dict]:
    clauses = [
        "s.room_id = %s",
        "r.status IN ('BOOKED', 'CHECKED_IN')",
        "extract(isodow FROM (r.start_time AT TIME ZONE 'Asia/Shanghai')) = %s",
    ]
    params = [room_id, weekday]
    if open_time is not None and close_time is not None:
        clauses.append(
            "((r.start_time AT TIME ZONE 'Asia/Shanghai')::time < %s"
            " OR (r.end_time AT TIME ZONE 'Asia/Shanghai')::time > %s)"
        )
        params.extend([open_time, close_time])
    rows = conn.execute(
        "SELECT r.id, s.seat_number, r.status, r.start_time, r.end_time"
        " FROM reservations r JOIN seats s ON s.id = r.seat_id"
        " WHERE " + " AND ".join(clauses) + " ORDER BY r.start_time, r.id",
        tuple(params),
    ).fetchall()
    return _conflict_dicts(rows)


def _conflict_dicts(rows) -> list[dict]:
    return [
        {
            "reservation_id": row[0],
            "seat_number": row[1],
            "status": row[2],
            "start_time": row[3],
            "end_time": row[4],
        }
        for row in rows
    ]


def list_active_reservations_for_room(conn, room_id: int) -> list[dict]:
    return active_conflicts_for_room(conn, room_id)


def find_schedule(conn, room_id: int, weekday: int):
    row = conn.execute(
        "SELECT weekday, to_char(open_time, 'HH24:MI'), to_char(close_time, 'HH24:MI')"
        " FROM room_schedules WHERE room_id = %s AND weekday = %s",
        (room_id, weekday),
    ).fetchone()
    if row is None:
        return None
    return {"weekday": row[0], "open_time": row[1], "close_time": row[2]}


def upsert_schedule(conn, room_id: int, weekday: int, open_time: time, close_time: time) -> None:
    conn.execute(
        "INSERT INTO room_schedules (room_id, weekday, open_time, close_time)"
        " VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (room_id, weekday) DO UPDATE"
        " SET open_time = EXCLUDED.open_time, close_time = EXCLUDED.close_time",
        (room_id, weekday, open_time, close_time),
    )


def delete_schedule(conn, room_id: int, weekday: int) -> None:
    conn.execute(
        "DELETE FROM room_schedules WHERE room_id = %s AND weekday = %s",
        (room_id, weekday),
    )


def list_closures_for_room(conn, room_id: int) -> list[tuple[int, datetime, datetime]]:
    rows = conn.execute(
        "SELECT id, start_time, end_time FROM room_closures WHERE room_id = %s ORDER BY id",
        (room_id,),
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def find_exact_closure(conn, room_id: int, start_time: datetime, end_time: datetime):
    row = conn.execute(
        "SELECT id FROM room_closures"
        " WHERE room_id = %s AND start_time = %s AND end_time = %s ORDER BY id LIMIT 1",
        (room_id, start_time, end_time),
    ).fetchone()
    return None if row is None else row[0]


def insert_closure(conn, room_id: int, start_time: datetime, end_time: datetime, reason: str) -> dict:
    row = conn.execute(
        "INSERT INTO room_closures (room_id, start_time, end_time, reason)"
        " VALUES (%s, %s, %s, %s)"
        " RETURNING id, room_id, start_time, end_time, reason",
        (room_id, start_time, end_time, reason),
    ).fetchone()
    return {
        "id": row[0], "room_id": row[1], "start_time": row[2],
        "end_time": row[3], "reason": row[4],
    }


def count_room_closures(conn, room_id: int, lower: datetime | None, upper: datetime | None) -> int:
    where, params = _closure_where(room_id, lower, upper)
    return conn.execute(f"SELECT count(*) FROM room_closures c{where}", params).fetchone()[0]


def list_room_closures(
    conn, room_id: int, lower: datetime | None, upper: datetime | None, limit: int, offset: int,
) -> list[dict]:
    where, params = _closure_where(room_id, lower, upper)
    rows = conn.execute(
        "SELECT c.id, c.room_id, c.start_time, c.end_time, c.reason"
        f" FROM room_closures c{where} ORDER BY c.start_time, c.id LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    columns = ("id", "room_id", "start_time", "end_time", "reason")
    return [_as_dict(columns, row) for row in rows]


def _closure_where(room_id: int, lower: datetime | None, upper: datetime | None):
    clauses = ["c.room_id = %s"]
    params = [room_id]
    if lower is not None and upper is not None:
        clauses.extend(["c.start_time < %s", "c.end_time > %s"])
        params.extend([upper, lower])
    return " WHERE " + " AND ".join(clauses), params


def lock_user_for_update(conn, user_id: int):
    row = conn.execute(
        "SELECT id, username, real_name, role, status, restricted_until, updated_at"
        " FROM users WHERE id = %s FOR UPDATE",
        (user_id,),
    ).fetchone()
    columns = ("id", "username", "real_name", "role", "status", "restricted_until", "updated_at")
    return _as_dict(columns, row)


def count_students(conn, q: str | None, restricted: bool | None, now: datetime) -> int:
    where, params = _student_where(q, restricted, now)
    return conn.execute(f"SELECT count(*) FROM users u{where}", params).fetchone()[0]


def list_students(
    conn, q: str | None, restricted: bool | None, now: datetime, limit: int, offset: int,
) -> list[dict]:
    where, params = _student_where(q, restricted, now)
    rows = conn.execute(
        "SELECT u.id, u.username, u.real_name, u.status, u.restricted_until, u.updated_at"
        f" FROM users u{where} ORDER BY u.id LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    return [_as_dict(USER_ADMIN_COLUMNS, row) for row in rows]


def _student_where(q: str | None, restricted: bool | None, now: datetime):
    clauses = ["u.role = 'STUDENT'"]
    params = []
    if q:
        clauses.append("position(lower(%s) in lower(u.username || ' ' || u.real_name)) > 0")
        params.append(q)
    if restricted is True:
        clauses.append("u.restricted_until IS NOT NULL AND u.restricted_until > %s")
        params.append(now)
    elif restricted is False:
        clauses.append("(u.restricted_until IS NULL OR u.restricted_until <= %s)")
        params.append(now)
    return " WHERE " + " AND ".join(clauses), params


def update_user_restriction(conn, user_id: int, restricted_until, updated_at: datetime) -> dict:
    row = conn.execute(
        "UPDATE users SET restricted_until = %s, updated_at = %s WHERE id = %s"
        " RETURNING id, username, real_name, status, restricted_until, updated_at",
        (restricted_until, updated_at, user_id),
    ).fetchone()
    return _as_dict(USER_ADMIN_COLUMNS, row)


def lock_reservation_for_update(conn, reservation_id: int):
    row = conn.execute(
        "SELECT id, user_id, seat_id, start_time, end_time, status,"
        " check_in_time, check_out_time, cancelled_at, cancel_reason, created_at, updated_at"
        " FROM reservations WHERE id = %s FOR UPDATE",
        (reservation_id,),
    ).fetchone()
    return _as_dict(RESERVATION_COLUMNS, row)


def get_admin_reservation(conn, reservation_id: int):
    row = conn.execute(
        "SELECT r.id, r.user_id, u.username, u.real_name, rm.id, rm.name,"
        " s.id, s.seat_number, r.start_time, r.end_time, r.status,"
        " r.updated_at, r.cancelled_at, r.cancel_reason"
        " FROM reservations r"
        " JOIN users u ON u.id = r.user_id"
        " JOIN seats s ON s.id = r.seat_id"
        " JOIN study_rooms rm ON rm.id = s.room_id"
        " WHERE r.id = %s",
        (reservation_id,),
    ).fetchone()
    return _as_dict(RESERVATION_ADMIN_COLUMNS, row)


def admin_cancel_booked(conn, reservation_id: int, now: datetime, reason: str) -> bool:
    row = conn.execute(
        "UPDATE reservations"
        " SET status = 'CANCELLED', cancelled_at = %s, cancel_reason = %s, updated_at = %s"
        " WHERE id = %s AND status = 'BOOKED' AND %s < start_time + interval '15 minutes'"
        " RETURNING id",
        (now, reason, now, reservation_id, now),
    ).fetchone()
    return row is not None


def count_admin_reservations(conn, filters: dict, local_lower: datetime | None, local_upper: datetime | None):
    where, params = _reservation_where(filters, local_lower, local_upper)
    return conn.execute(
        "SELECT count(*) FROM reservations r"
        " JOIN users u ON u.id = r.user_id"
        " JOIN seats s ON s.id = r.seat_id"
        " JOIN study_rooms rm ON rm.id = s.room_id"
        + where,
        params,
    ).fetchone()[0]


def list_admin_reservations(
    conn, filters: dict, local_lower: datetime | None, local_upper: datetime | None,
    limit: int, offset: int,
) -> list[dict]:
    where, params = _reservation_where(filters, local_lower, local_upper)
    rows = conn.execute(
        "SELECT r.id, r.user_id, u.username, u.real_name, rm.id, rm.name,"
        " s.id, s.seat_number, r.start_time, r.end_time, r.status,"
        " r.updated_at, r.cancelled_at, r.cancel_reason"
        " FROM reservations r"
        " JOIN users u ON u.id = r.user_id"
        " JOIN seats s ON s.id = r.seat_id"
        " JOIN study_rooms rm ON rm.id = s.room_id"
        + where
        + " ORDER BY r.start_time DESC, r.id DESC LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    return [_as_dict(RESERVATION_ADMIN_COLUMNS, row) for row in rows]


def _reservation_where(filters: dict, local_lower: datetime | None, local_upper: datetime | None):
    clauses = []
    params = []
    if local_lower is not None and local_upper is not None:
        clauses.extend(["r.start_time < %s", "r.end_time > %s"])
        params.extend([local_upper, local_lower])
    if filters.get("room_id") is not None:
        clauses.append("s.room_id = %s")
        params.append(filters["room_id"])
    if filters.get("seat_id") is not None:
        clauses.append("r.seat_id = %s")
        params.append(filters["seat_id"])
    if filters.get("status") is not None:
        clauses.append("r.status = %s")
        params.append(filters["status"])
    if filters.get("user_id") is not None:
        clauses.append("r.user_id = %s")
        params.append(filters["user_id"])
    if filters.get("q"):
        clauses.append("position(lower(%s) in lower(u.username || ' ' || u.real_name)) > 0")
        params.append(filters["q"])
    return ((" WHERE " + " AND ".join(clauses)) if clauses else ""), params


def count_violations(conn, filters: dict, lower, upper) -> int:
    where, params = _violation_where(filters, lower, upper)
    return conn.execute(
        "SELECT count(*) FROM violations v"
        " JOIN reservations r ON r.id = v.reservation_id"
        " JOIN users u ON u.id = r.user_id"
        + where,
        params,
    ).fetchone()[0]


def list_violations(conn, filters: dict, lower, upper, limit: int, offset: int) -> list[dict]:
    where, params = _violation_where(filters, lower, upper)
    rows = conn.execute(
        "SELECT v.id, v.reservation_id, r.user_id, u.username, u.real_name, v.type, v.created_at"
        " FROM violations v"
        " JOIN reservations r ON r.id = v.reservation_id"
        " JOIN users u ON u.id = r.user_id"
        + where
        + " ORDER BY v.created_at DESC, v.id DESC LIMIT %s OFFSET %s",
        (*params, limit, offset),
    ).fetchall()
    return [_as_dict(VIOLATION_COLUMNS, row) for row in rows]


def _violation_where(filters: dict, lower, upper):
    clauses = []
    params = []
    if lower is not None:
        clauses.append("v.created_at >= %s")
        params.append(lower)
    if upper is not None:
        clauses.append("v.created_at < %s")
        params.append(upper)
    if filters.get("user_id") is not None:
        clauses.append("r.user_id = %s")
        params.append(filters["user_id"])
    if filters.get("reservation_id") is not None:
        clauses.append("v.reservation_id = %s")
        params.append(filters["reservation_id"])
    return ((" WHERE " + " AND ".join(clauses)) if clauses else ""), params
