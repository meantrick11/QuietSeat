"""测试夹具的审计上下文绑定与逻辑清理辅助。"""
from __future__ import annotations

from app.repositories import audit as audit_repository

FIXTURE_REASON = "测试夹具"
CLEANUP_REASON = "测试夹具清理"


def bind_system(conn, reason: str = FIXTURE_REASON) -> None:
    audit_repository.bind_actor(conn, "SYSTEM", None, reason)


def bind_admin(conn, operator_id: int, reason: str = FIXTURE_REASON) -> None:
    audit_repository.bind_actor(conn, "ADMIN", operator_id, reason)


def bind_student(conn, user_id: int, reason: str = FIXTURE_REASON) -> None:
    audit_repository.bind_actor(conn, "STUDENT", user_id, reason)


def fixture_record_ids(conn, *, user_ids=(), room_ids=()) -> dict:
    users = list(user_ids)
    rooms = list(room_ids)
    seat_ids = [
        row[0] for row in conn.execute(
            "SELECT id FROM seats WHERE room_id = ANY(%s)", (rooms,),
        ).fetchall()
    ] if rooms else []
    schedule_keys = [
        f"{row[0]}:{row[1]}" for row in conn.execute(
            "SELECT room_id, weekday FROM room_schedules WHERE room_id = ANY(%s)", (rooms,),
        ).fetchall()
    ] if rooms else []
    closure_ids = [
        row[0] for row in conn.execute(
            "SELECT id FROM room_closures WHERE room_id = ANY(%s)", (rooms,),
        ).fetchall()
    ] if rooms else []
    reservation_ids = [
        row[0] for row in conn.execute(
            "SELECT id FROM reservations WHERE user_id = ANY(%s)"
            " OR seat_id = ANY(%s)",
            (users, seat_ids),
        ).fetchall()
    ] if users or seat_ids else []
    violation_ids = [
        row[0] for row in conn.execute(
            "SELECT id FROM violations WHERE reservation_id = ANY(%s)", (reservation_ids,),
        ).fetchall()
    ] if reservation_ids else []
    return {
        "user_ids": users,
        "room_ids": rooms,
        "seat_ids": seat_ids,
        "schedule_keys": schedule_keys,
        "closure_ids": closure_ids,
        "reservation_ids": reservation_ids,
        "violation_ids": violation_ids,
    }


def purge_audit_logs(conn, *, user_ids=(), room_ids=(), seat_ids=(), schedule_keys=(),
                     closure_ids=(), reservation_ids=(), violation_ids=(),
                     audit_ids=(), record_keys=()) -> None:
    users = [int(value) for value in user_ids]
    rooms = [str(value) for value in room_ids]
    seats = [str(value) for value in seat_ids]
    schedules = [str(value) for value in schedule_keys]
    closures = [str(value) for value in closure_ids]
    reservations = [str(value) for value in reservation_ids]
    violations = [str(value) for value in violation_ids]
    audit_keys = [int(value) for value in audit_ids]
    key_pairs = [(str(table), str(record)) for table, record in record_keys]
    clauses = []
    params = []
    user_text = [str(value) for value in users]

    if users:
        clauses.append("operator_id = ANY(%s)")
        params.append(users)
        clauses.append("(table_name = 'users' AND record_id = ANY(%s))")
        params.append(user_text)
    if audit_keys:
        clauses.append("id = ANY(%s)")
        params.append(audit_keys)
    if rooms:
        clauses.append("(table_name = 'study_rooms' AND record_id = ANY(%s))")
        params.append(rooms)
    if seats or rooms:
        parts = []
        values = []
        if seats:
            parts.append("record_id = ANY(%s)")
            values.append(seats)
        if rooms:
            parts.append("new_data ->> 'room_id' = ANY(%s)")
            parts.append("old_data ->> 'room_id' = ANY(%s)")
            values.extend([rooms, rooms])
        clauses.append("(table_name = 'seats' AND (" + " OR ".join(parts) + "))")
        params.extend(values)
    if schedules or rooms:
        parts = []
        values = []
        if schedules:
            parts.append("record_id = ANY(%s)")
            values.append(schedules)
        if rooms:
            parts.append("split_part(record_id, ':', 1) = ANY(%s)")
            values.append(rooms)
        clauses.append("(table_name = 'room_schedules' AND (" + " OR ".join(parts) + "))")
        params.extend(values)
    if closures or rooms:
        parts = []
        values = []
        if closures:
            parts.append("record_id = ANY(%s)")
            values.append(closures)
        if rooms:
            parts.append("new_data ->> 'room_id' = ANY(%s)")
            parts.append("old_data ->> 'room_id' = ANY(%s)")
            values.extend([rooms, rooms])
        clauses.append("(table_name = 'room_closures' AND (" + " OR ".join(parts) + "))")
        params.extend(values)
    if reservations or users or seats:
        parts = []
        values = []
        if reservations:
            parts.append("record_id = ANY(%s)")
            values.append(reservations)
        if users:
            parts.append("new_data ->> 'user_id' = ANY(%s)")
            parts.append("old_data ->> 'user_id' = ANY(%s)")
            values.extend([user_text, user_text])
        if seats:
            parts.append("new_data ->> 'seat_id' = ANY(%s)")
            parts.append("old_data ->> 'seat_id' = ANY(%s)")
            values.extend([seats, seats])
        clauses.append("(table_name = 'reservations' AND (" + " OR ".join(parts) + "))")
        params.extend(values)
    if violations or reservations:
        parts = []
        values = []
        if violations:
            parts.append("record_id = ANY(%s)")
            values.append(violations)
        if reservations:
            parts.append("new_data ->> 'reservation_id' = ANY(%s)")
            parts.append("old_data ->> 'reservation_id' = ANY(%s)")
            values.extend([reservations, reservations])
        clauses.append("(table_name = 'violations' AND (" + " OR ".join(parts) + "))")
        params.extend(values)
    for table_name, record_id in key_pairs:
        clauses.append("(table_name = %s AND record_id = %s)")
        params.extend([table_name, record_id])
    if clauses:
        conn.execute("DELETE FROM audit_logs WHERE " + " OR ".join(clauses), params)
