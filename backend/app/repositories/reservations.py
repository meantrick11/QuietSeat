"""预约数据访问：固定锁序、额度累计、条件状态更新与参数化 SQL。"""
from __future__ import annotations

_RESERVATION_COLUMNS = (
    "id", "user_id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    "created_at", "updated_at",
)
_RETURNING = ", ".join(_RESERVATION_COLUMNS)


def _as_reservation(row):
    if row is None:
        return None
    return dict(zip(_RESERVATION_COLUMNS, row))


def lock_user(conn, user_id: int):
    row = conn.execute(
        "SELECT id, status, restricted_until FROM users WHERE id = %s FOR UPDATE",
        (user_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(("id", "status", "restricted_until"), row))


def find_seat_room(conn, seat_id: int):
    row = conn.execute("SELECT room_id FROM seats WHERE id = %s", (seat_id,)).fetchone()
    return row[0] if row is not None else None


def lock_room(conn, room_id: int):
    row = conn.execute(
        "SELECT id, status FROM study_rooms WHERE id = %s FOR SHARE",
        (room_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(("id", "status"), row))


def lock_seat(conn, seat_id: int):
    row = conn.execute(
        "SELECT id, room_id, status FROM seats WHERE id = %s FOR SHARE",
        (seat_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(("id", "room_id", "status"), row))


def find_schedule(conn, room_id: int, weekday: int):
    row = conn.execute(
        "SELECT open_time, close_time FROM room_schedules WHERE room_id = %s AND weekday = %s",
        (room_id, weekday),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(("open_time", "close_time"), row))


def has_closure_overlap(conn, room_id: int, start_time, end_time) -> bool:
    return conn.execute(
        "SELECT EXISTS ("
        "SELECT 1 FROM room_closures c"
        " WHERE c.room_id = %s"
        "   AND tstzrange(c.start_time, c.end_time, '[)') && tstzrange(%s, %s, '[)')"
        ")",
        (room_id, start_time, end_time),
    ).fetchone()[0]


def daily_occupied_minutes(conn, user_id: int, local_date) -> float:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(
            CASE
                WHEN status = 'COMPLETED' THEN
                    GREATEST(0, EXTRACT(EPOCH FROM (
                        LEAST(check_out_time, end_time) - GREATEST(check_in_time, start_time)
                    )) / 60)
                ELSE EXTRACT(EPOCH FROM (end_time - start_time)) / 60
            END
        ), 0)
        FROM reservations
        WHERE user_id = %s
          AND status IN ('BOOKED', 'CHECKED_IN', 'COMPLETED')
          AND (start_time AT TIME ZONE 'Asia/Shanghai')::date = %s
        """,
        (user_id, local_date),
    ).fetchone()
    return float(row[0] or 0)


def insert_reservation(conn, user_id: int, seat_id: int, start_time, end_time, now):
    row = conn.execute(
        "INSERT INTO reservations"
        " (user_id, seat_id, start_time, end_time, status, created_at, updated_at)"
        " VALUES (%s, %s, %s, %s, 'BOOKED', %s, %s)"
        f" RETURNING {_RETURNING}",
        (user_id, seat_id, start_time, end_time, now, now),
    ).fetchone()
    return _as_reservation(row)


def find_own_reservation(conn, user_id: int, reservation_id: int, *, for_update: bool = False):
    suffix = " FOR UPDATE" if for_update else ""
    row = conn.execute(
        f"SELECT {_RETURNING} FROM reservations WHERE id = %s AND user_id = %s{suffix}",
        (reservation_id, user_id),
    ).fetchone()
    return _as_reservation(row)


def list_own_reservations(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        f"SELECT {_RETURNING} FROM reservations WHERE user_id = %s"
        " ORDER BY start_time DESC, id DESC",
        (user_id,),
    ).fetchall()
    return [_as_reservation(row) for row in rows]


def count_own_reservations(conn, user_id: int) -> int:
    return conn.execute(
        "SELECT count(*) FROM reservations WHERE user_id = %s",
        (user_id,),
    ).fetchone()[0]


def list_own_reservations_page(conn, user_id: int, limit: int, offset: int) -> list[dict]:
    rows = conn.execute(
        f"SELECT {_RETURNING} FROM reservations WHERE user_id = %s"
        " ORDER BY start_time DESC, id DESC LIMIT %s OFFSET %s",
        (user_id, limit, offset),
    ).fetchall()
    return [_as_reservation(row) for row in rows]


def cancel_booked(conn, user_id: int, reservation_id: int, now):
    row = conn.execute(
        "UPDATE reservations"
        " SET status = 'CANCELLED', cancelled_at = %s, updated_at = %s"
        " WHERE id = %s AND user_id = %s AND status = 'BOOKED' AND start_time > %s"
        f" RETURNING {_RETURNING}",
        (now, now, reservation_id, user_id, now),
    ).fetchone()
    return _as_reservation(row)


def check_in_booked(conn, user_id: int, reservation_id: int, now):
    row = conn.execute(
        "UPDATE reservations"
        " SET status = 'CHECKED_IN', check_in_time = %s, updated_at = %s"
        " WHERE id = %s AND user_id = %s AND status = 'BOOKED'"
        "   AND start_time - interval '10 minutes' <= %s"
        "   AND %s < start_time + interval '15 minutes'"
        f" RETURNING {_RETURNING}",
        (now, now, reservation_id, user_id, now, now),
    ).fetchone()
    return _as_reservation(row)


def finish_checked_in(conn, user_id: int, reservation_id: int, now):
    row = conn.execute(
        "UPDATE reservations"
        " SET status = 'COMPLETED', check_out_time = %s, updated_at = %s"
        " WHERE id = %s AND user_id = %s AND status = 'CHECKED_IN'"
        "   AND %s >= start_time AND %s <= end_time"
        f" RETURNING {_RETURNING}",
        (now, now, reservation_id, user_id, now, now),
    ).fetchone()
    return _as_reservation(row)
