"""统计仓储：基于 M7.1 视图的参数化只读 SQL。"""
from __future__ import annotations

from app.repositories import audit as audit_repository


def begin_read_snapshot(conn) -> None:
    audit_repository.begin_read_snapshot(conn)


def find_room(conn, room_id: int):
    row = conn.execute("SELECT id, name FROM study_rooms WHERE id = %s", (room_id,)).fetchone()
    return None if row is None else {"id": row[0], "name": row[1]}


def current_occupancy(conn, as_of, room_id: int | None) -> dict:
    row = conn.execute(
        """
        WITH t AS (
            SELECT %s::timestamptz AS ts,
                   (%s::timestamptz AT TIME ZONE 'Asia/Shanghai') AS local_ts
        ), opened AS (
            SELECT c.room_id, c.active_seats, t.ts
            FROM v_room_capacity c
            CROSS JOIN t
            JOIN room_schedules w
              ON w.room_id = c.room_id
             AND w.weekday = extract(isodow FROM t.local_ts)
            WHERE c.room_status = 'ACTIVE'
              AND (%s::bigint IS NULL OR c.room_id = %s::bigint)
              AND w.open_time <= t.local_ts::time
              AND t.local_ts::time < w.close_time
              AND NOT EXISTS (
                  SELECT 1 FROM room_closures x
                  WHERE x.room_id = c.room_id
                    AND x.start_time <= t.ts AND t.ts < x.end_time
              )
        ), per_room AS (
            SELECT o.room_id, o.active_seats,
                   (
                       SELECT count(DISTINCT d.seat_id)
                       FROM v_reservation_details d
                       JOIN seats s ON s.id = d.seat_id
                       WHERE d.room_id = o.room_id
                         AND s.status = 'ACTIVE'
                         AND d.status = 'CHECKED_IN'
                         AND greatest(d.start_time, d.check_in_time) <= o.ts
                         AND o.ts < d.end_time
                   )::bigint AS occupied
            FROM opened o
        )
        SELECT coalesce(sum(occupied), 0)::bigint,
               coalesce(sum(active_seats), 0)::bigint
        FROM per_room
        """,
        (as_of, as_of, room_id, room_id),
    ).fetchone()
    return {"occupied": int(row[0]), "capacity": int(row[1])}


def daily_trend(conn, from_day, to_day, as_of, room_id: int | None) -> list[dict]:
    rows = conn.execute(
        """
        WITH days AS (
            SELECT (%s::date + i) AS day
            FROM generate_series(0, %s::date - %s::date) g(i)
        ), base AS (
            SELECT study_date,
                   sum(reservations_count)::bigint AS reservations_count,
                   sum(study_minutes)::bigint AS study_minutes,
                   sum(no_show_count)::bigint AS no_show_count
            FROM v_daily_room_stats
            WHERE study_date BETWEEN %s::date AND %s::date
              AND (%s::bigint IS NULL OR room_id = %s::bigint)
            GROUP BY study_date
        ), due AS (
            SELECT study_date,
                   count(*)::bigint AS eligible,
                   count(*) FILTER (WHERE attended)::bigint AS signed
            FROM v_reservation_details
            WHERE study_date BETWEEN %s::date AND %s::date
              AND (%s::bigint IS NULL OR room_id = %s::bigint)
              AND status <> 'CANCELLED'
              AND deadline <= %s::timestamptz
            GROUP BY study_date
        )
        SELECT d.day,
               coalesce(b.reservations_count, 0)::bigint,
               coalesce(b.study_minutes, 0)::bigint,
               coalesce(b.no_show_count, 0)::bigint,
               coalesce(u.signed, 0)::bigint,
               coalesce(u.eligible, 0)::bigint
        FROM days d
        LEFT JOIN base b ON b.study_date = d.day
        LEFT JOIN due u ON u.study_date = d.day
        ORDER BY d.day
        """,
        (
            from_day, to_day, from_day,
            from_day, to_day, room_id, room_id,
            from_day, to_day, room_id, room_id, as_of,
        ),
    ).fetchall()
    return [
        {
            "day": row[0],
            "reservations_count": int(row[1]),
            "study_minutes": int(row[2]),
            "no_show_count": int(row[3]),
            "signed": int(row[4]),
            "eligible": int(row[5]),
        }
        for row in rows
    ]


def user_daily(conn, user_id: int, from_day, to_day) -> list[dict]:
    rows = conn.execute(
        """
        WITH days AS (
            SELECT (%s::date + i) AS day
            FROM generate_series(0, %s::date - %s::date) g(i)
        )
        SELECT d.day,
               coalesce(u.study_minutes, 0)::bigint,
               coalesce(u.completed_count, 0)::bigint,
               coalesce(u.no_show_count, 0)::bigint
        FROM days d
        LEFT JOIN v_user_study_stats u
          ON u.user_id = %s::bigint AND u.study_date = d.day
        ORDER BY d.day
        """,
        (from_day, to_day, from_day, user_id),
    ).fetchall()
    return [
        {
            "day": row[0],
            "study_minutes": int(row[1]),
            "completed_count": int(row[2]),
            "no_show_count": int(row[3]),
        }
        for row in rows
    ]


def user_sessions(conn, user_id: int, from_day, to_day) -> list[dict]:
    rows = conn.execute(
        """
        SELECT d.reservation_id, d.study_date, d.room_id, h.name AS room_name,
               d.seat_number, d.start_time, d.end_time, d.study_minutes
        FROM v_reservation_details d
        JOIN study_rooms h ON h.id = d.room_id
        WHERE d.user_id = %s::bigint
          AND d.study_date BETWEEN %s::date AND %s::date
          AND d.status = 'COMPLETED'
        ORDER BY d.start_time, d.reservation_id
        """,
        (user_id, from_day, to_day),
    ).fetchall()
    return [
        {
            "reservation_id": int(row[0]),
            "day": row[1],
            "room_id": int(row[2]),
            "room_name": row[3],
            "seat_number": row[4],
            "start_time": row[5],
            "end_time": row[6],
            "study_minutes": int(row[7]),
        }
        for row in rows
    ]


def heatmap(conn, from_day, to_day, room_id: int | None) -> list[dict]:
    rows = conn.execute(
        """
        WITH bounds AS (
            SELECT %s::date AS d1, %s::date AS d2
        ), slots AS (
            SELECT (b.d1 + i) AS day,
                   extract(isodow FROM (b.d1 + i))::int AS weekday,
                   h,
                   (((b.d1 + i) + make_time(h, 0, 0)) AT TIME ZONE 'Asia/Shanghai') AS lo
            FROM bounds b,
                 generate_series(0, b.d2 - b.d1) g(i),
                 generate_series(0, 23) k(h)
        ), volume AS (
            SELECT s.weekday, s.h,
                   sum(extract(epoch FROM (
                       least(d.end_time, s.lo + interval '1 hour')
                       - greatest(d.start_time, s.lo)
                   )) / 60) AS minutes
            FROM slots s
            JOIN v_reservation_details d
              ON d.study_date = s.day
             AND d.status <> 'CANCELLED'
             AND (%s::bigint IS NULL OR d.room_id = %s::bigint)
             AND d.start_time < s.lo + interval '1 hour'
             AND d.end_time > s.lo
            GROUP BY s.weekday, s.h
        )
        SELECT w.weekday, k.h, coalesce(v.minutes, 0)::bigint
        FROM generate_series(1, 7) w(weekday)
        CROSS JOIN generate_series(0, 23) k(h)
        LEFT JOIN volume v ON v.weekday = w.weekday AND v.h = k.h
        ORDER BY w.weekday, k.h
        """,
        (from_day, to_day, room_id, room_id),
    ).fetchall()
    return [
        {"weekday": int(row[0]), "hour": int(row[1]), "seat_minutes": int(row[2])}
        for row in rows
    ]


def top_seats(conn, from_day, to_day, room_id: int | None) -> list[dict]:
    rows = conn.execute(
        """
        WITH totals AS (
            SELECT d.room_id, h.name AS room_name, d.seat_id, d.seat_number,
                   count(*)::bigint AS n
            FROM v_reservation_details d
            JOIN study_rooms h ON h.id = d.room_id
            WHERE d.study_date BETWEEN %s::date AND %s::date
              AND d.status <> 'CANCELLED'
              AND (%s::bigint IS NULL OR d.room_id = %s::bigint)
            GROUP BY d.room_id, h.name, d.seat_id, d.seat_number
        ), ranked AS (
            SELECT dense_rank() OVER (ORDER BY n DESC)::bigint AS rank,
                   room_id, room_name, seat_id, seat_number, n
            FROM totals
        )
        SELECT rank, room_id, room_name, seat_id, seat_number, n
        FROM ranked
        ORDER BY n DESC, room_id, seat_id
        LIMIT 5
        """,
        (from_day, to_day, room_id, room_id),
    ).fetchall()
    return [
        {
            "rank": int(row[0]),
            "room_id": int(row[1]),
            "room_name": row[2],
            "seat_id": int(row[3]),
            "seat_number": row[4],
            "count": int(row[5]),
        }
        for row in rows
    ]


def unused_seats(conn, from_day, to_day, room_id: int | None) -> list[dict]:
    rows = conn.execute(
        """
        SELECT s.room_id, h.name AS room_name, s.id AS seat_id, s.seat_number
        FROM seats s
        JOIN study_rooms h ON h.id = s.room_id
        WHERE (%s::bigint IS NULL OR s.room_id = %s::bigint)
          AND NOT EXISTS (
              SELECT 1 FROM reservations r
              WHERE r.seat_id = s.id
                AND r.status <> 'CANCELLED'
                AND r.start_time >= (%s::date::timestamp AT TIME ZONE 'Asia/Shanghai')
                AND r.start_time < ((%s::date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai')
          )
        ORDER BY s.room_id, s.id
        """,
        (room_id, room_id, from_day, to_day),
    ).fetchall()
    return [
        {
            "room_id": int(row[0]),
            "room_name": row[1],
            "seat_id": int(row[2]),
            "seat_number": row[3],
        }
        for row in rows
    ]
