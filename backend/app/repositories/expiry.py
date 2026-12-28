"""过期处理与学习分钟数据库函数调用。"""
from __future__ import annotations


def process_expired(conn, now, user_id=None) -> dict:
    row = conn.execute(
        "SELECT no_show_count, completed_count, restricted_count"
        " FROM process_expired_reservations(%s, %s)",
        (now, user_id),
    ).fetchone()
    return {
        "no_show_count": row[0],
        "completed_count": row[1],
        "restricted_count": row[2],
    }


def study_minutes(conn, check_in_time, check_out_time, start_time, end_time) -> int:
    return conn.execute(
        "SELECT calculate_study_minutes(%s, %s, %s, %s)",
        (check_in_time, check_out_time, start_time, end_time),
    ).fetchone()[0]
