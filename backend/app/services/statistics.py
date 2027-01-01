"""统计服务：严格参数校验、单次采样时点、只读快照与响应装配。"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from app import database
from app.repositories import statistics as repository

SHANGHAI = timezone(timedelta(hours=8))
MAX_RANGE_DAYS = 31
MAX_BIGINT = 2**63 - 1
MAX_BIGINT_DIGITS = len(str(MAX_BIGINT))
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_POSITIVE_INT_RE = re.compile(r"^[1-9][0-9]*$")


class StatisticsError(Exception):
    status_code = 400
    code = "STATISTICS_ERROR"
    default_message = "统计请求失败"

    def __init__(self, message: str | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)


class StatisticsValidationError(StatisticsError):
    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "请求参数不符合要求"


class StatisticsNotFound(StatisticsError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "资源不存在"


class StatisticsInconsistent(StatisticsError):
    status_code = 500
    code = "STATISTICS_INCONSISTENT"
    default_message = "统计数据不一致，请稍后重试"


def _current_time(clock) -> datetime:
    if clock is None:
        value = datetime.now(timezone.utc)
    else:
        value = clock() if callable(clock) else clock
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("统计当前时间必须带时区")
    return value


def _parse_day(raw, field: str) -> date:
    if not isinstance(raw, str):
        raise StatisticsValidationError(f"{field} 必须为 YYYY-MM-DD 日期")
    text = raw.strip()
    if not _DAY_RE.fullmatch(text):
        raise StatisticsValidationError(f"{field} 必须为 YYYY-MM-DD 日期")
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise StatisticsValidationError(f"{field} 必须为 YYYY-MM-DD 日期") from None
    if parsed.isoformat() != text:
        raise StatisticsValidationError(f"{field} 必须为 YYYY-MM-DD 日期")
    return parsed


def _parse_room_id(raw):
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise StatisticsValidationError("room_id 必须为正整数")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if len(text) > MAX_BIGINT_DIGITS or not _POSITIVE_INT_RE.fullmatch(text):
            raise StatisticsValidationError("room_id 必须为正整数")
        value = int(text)
    else:
        raise StatisticsValidationError("room_id 必须为正整数")
    if value <= 0 or value > MAX_BIGINT:
        raise StatisticsValidationError("room_id 必须为正整数")
    return value


def _parse_bool(raw, field: str) -> bool:
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if text == "true":
            return True
        if text == "false":
            return False
    raise StatisticsValidationError(f"{field} 必须为 true 或 false")


def _validate_range(from_raw, to_raw, clock):
    now = _current_time(clock)
    as_of = now.astimezone(SHANGHAI)
    from_day = _parse_day(from_raw, "from")
    to_day = _parse_day(to_raw, "to")
    if from_day > to_day:
        raise StatisticsValidationError("from 不得晚于 to")
    if (to_day - from_day).days + 1 > MAX_RANGE_DAYS:
        raise StatisticsValidationError("日期跨度不得超过 31 天")
    if to_day >= date.max:
        raise StatisticsValidationError("日期查询上界超出可支持范围")
    if to_day > as_of.date():
        raise StatisticsValidationError("to 不得晚于上海今天")
    return from_day, to_day, as_of


def _meta(from_day: date, to_day: date, as_of: datetime, room_id):
    return {
        "from": from_day.isoformat(),
        "to": to_day.isoformat(),
        "timezone": "Asia/Shanghai",
        "as_of": as_of.isoformat(),
        "room_id": room_id,
    }


def _rate(numerator: int, denominator: int):
    return None if denominator == 0 else numerator / denominator


def _iso_time(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(SHANGHAI).isoformat()


def _inconsistent():
    raise StatisticsInconsistent()


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _nonneg_int(mapping: dict, key: str) -> int:
    value = mapping.get(key)
    if not _is_int(value) or value < 0:
        _inconsistent()
    return value


def _rate_matches(value, numerator: int, denominator: int) -> bool:
    expected = _rate(numerator, denominator)
    if expected is None:
        return value is None
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == expected


def _validate_day_list(days, from_day: date, to_day: date) -> None:
    if not isinstance(days, list):
        _inconsistent()
    expected_count = (to_day - from_day).days + 1
    if len(days) != expected_count:
        _inconsistent()
    for offset, row in enumerate(days):
        if not isinstance(row, dict):
            _inconsistent()
        expected_day = (from_day + timedelta(days=offset)).isoformat()
        if row.get("day") != expected_day:
            _inconsistent()


def validate_heatmap_payload(heatmap) -> None:
    if not isinstance(heatmap, dict) or heatmap.get("unit") != "seat_minutes":
        _inconsistent()
    cells = heatmap.get("cells")
    if not isinstance(cells, list) or len(cells) != 168:
        _inconsistent()
    seen = set()
    for cell in cells:
        if not isinstance(cell, dict):
            _inconsistent()
        weekday = cell.get("weekday")
        hour = cell.get("hour")
        minutes = cell.get("seat_minutes")
        if not _is_int(weekday) or not 1 <= weekday <= 7:
            _inconsistent()
        if not _is_int(hour) or not 0 <= hour <= 23:
            _inconsistent()
        if not _is_int(minutes) or minutes < 0:
            _inconsistent()
        key = (weekday, hour)
        if key in seen:
            _inconsistent()
        seen.add(key)


def validate_admin_dashboard(payload: dict, from_day: date, to_day: date) -> None:
    if not isinstance(payload, dict):
        _inconsistent()
    current = payload.get("current")
    if not isinstance(current, dict):
        _inconsistent()
    occupied = _nonneg_int(current, "occupied")
    capacity = _nonneg_int(current, "capacity")
    if occupied > capacity or not _rate_matches(current.get("occupancy_rate"), occupied, capacity):
        _inconsistent()

    days = payload.get("days")
    _validate_day_list(days, from_day, to_day)
    sums = {
        "reservations_count": 0,
        "study_minutes": 0,
        "no_show_count": 0,
        "signed": 0,
        "eligible": 0,
    }
    for row in days:
        reservations_count = _nonneg_int(row, "reservations_count")
        study_minutes = _nonneg_int(row, "study_minutes")
        no_show_count = _nonneg_int(row, "no_show_count")
        signed = _nonneg_int(row, "signed")
        eligible = _nonneg_int(row, "eligible")
        if signed > eligible or not _rate_matches(row.get("attendance_rate"), signed, eligible):
            _inconsistent()
        sums["reservations_count"] += reservations_count
        sums["study_minutes"] += study_minutes
        sums["no_show_count"] += no_show_count
        sums["signed"] += signed
        sums["eligible"] += eligible

    summary = payload.get("summary")
    if not isinstance(summary, dict):
        _inconsistent()
    for key, expected in sums.items():
        if _nonneg_int(summary, key) != expected:
            _inconsistent()
    if summary["signed"] > summary["eligible"] or not _rate_matches(
        summary.get("attendance_rate"), summary["signed"], summary["eligible"]
    ):
        _inconsistent()
    if "heatmap" in payload:
        validate_heatmap_payload(payload["heatmap"])


def validate_student_statistics(payload: dict, from_day: date, to_day: date) -> None:
    if not isinstance(payload, dict):
        _inconsistent()
    days = payload.get("days")
    _validate_day_list(days, from_day, to_day)
    totals = {
        "study_minutes": 0,
        "study_days": 0,
        "completed_count": 0,
        "no_show_count": 0,
    }
    daily_map = {}
    for row in days:
        study_minutes = _nonneg_int(row, "study_minutes")
        completed_count = _nonneg_int(row, "completed_count")
        no_show_count = _nonneg_int(row, "no_show_count")
        totals["study_minutes"] += study_minutes
        totals["study_days"] += 1 if study_minutes > 0 else 0
        totals["completed_count"] += completed_count
        totals["no_show_count"] += no_show_count
        daily_map[row["day"]] = (study_minutes, completed_count)

    summary = payload.get("summary")
    if not isinstance(summary, dict):
        _inconsistent()
    for key, expected in totals.items():
        if _nonneg_int(summary, key) != expected:
            _inconsistent()

    sessions = payload.get("sessions")
    if not isinstance(sessions, list):
        _inconsistent()
    session_minutes = {}
    session_counts = {}
    for item in sessions:
        if not isinstance(item, dict):
            _inconsistent()
        day = item.get("day")
        if day not in daily_map:
            _inconsistent()
        reservation_id = item.get("reservation_id")
        if not _is_int(reservation_id) or reservation_id <= 0:
            _inconsistent()
        minutes = _nonneg_int(item, "study_minutes")
        session_minutes[day] = session_minutes.get(day, 0) + minutes
        session_counts[day] = session_counts.get(day, 0) + 1
    for day, (study_minutes, completed_count) in daily_map.items():
        if session_counts.get(day, 0) != completed_count:
            _inconsistent()
        if session_minutes.get(day, 0) != study_minutes:
            _inconsistent()


def get_student_statistics(
    user_id: int, from_raw, to_raw, *, clock=None, profile: str = "app",
) -> dict:
    from_day, to_day, as_of = _validate_range(from_raw, to_raw, clock)
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        daily = repository.user_daily(conn, user_id, from_day, to_day)
        sessions = repository.user_sessions(conn, user_id, from_day, to_day)
    days = [
        {
            "day": row["day"].isoformat(),
            "study_minutes": row["study_minutes"],
            "completed_count": row["completed_count"],
            "no_show_count": row["no_show_count"],
        }
        for row in daily
    ]
    summary = {
        "study_minutes": sum(row["study_minutes"] for row in daily),
        "study_days": sum(1 for row in daily if row["study_minutes"] > 0),
        "completed_count": sum(row["completed_count"] for row in daily),
        "no_show_count": sum(row["no_show_count"] for row in daily),
    }
    session_items = [
        {
            "reservation_id": row["reservation_id"],
            "day": row["day"].isoformat(),
            "room_id": row["room_id"],
            "room_name": row["room_name"],
            "seat_number": row["seat_number"],
            "start_time": _iso_time(row["start_time"]),
            "end_time": _iso_time(row["end_time"]),
            "study_minutes": row["study_minutes"],
        }
        for row in sessions
    ]
    payload = {
        "meta": _meta(from_day, to_day, as_of, None),
        "summary": summary,
        "days": days,
        "sessions": session_items,
    }
    return _validated_student(payload, from_day, to_day)


def _validated_student(payload: dict, from_day: date, to_day: date) -> dict:
    validate_student_statistics(payload, from_day, to_day)
    return payload


def _trend_view(daily: list[dict]) -> tuple[dict, list[dict]]:
    summary = {
        "reservations_count": sum(row["reservations_count"] for row in daily),
        "study_minutes": sum(row["study_minutes"] for row in daily),
        "no_show_count": sum(row["no_show_count"] for row in daily),
        "signed": sum(row["signed"] for row in daily),
        "eligible": sum(row["eligible"] for row in daily),
    }
    summary["attendance_rate"] = _rate(summary["signed"], summary["eligible"])
    days = [
        {
            "day": row["day"].isoformat(),
            "reservations_count": row["reservations_count"],
            "study_minutes": row["study_minutes"],
            "no_show_count": row["no_show_count"],
            "signed": row["signed"],
            "eligible": row["eligible"],
            "attendance_rate": _rate(row["signed"], row["eligible"]),
        }
        for row in daily
    ]
    return summary, days


def _heatmap_payload(cells: list[dict]) -> dict:
    return {
        "unit": "seat_minutes",
        "cells": [
            {
                "weekday": cell["weekday"],
                "hour": cell["hour"],
                "seat_minutes": cell["seat_minutes"],
            }
            for cell in cells
        ],
    }


def get_admin_dashboard(
    from_raw, to_raw, room_id_raw=None, include_heatmap_raw=None, *,
    clock: Callable | None = None, profile: str = "app",
) -> dict:
    from_day, to_day, as_of = _validate_range(from_raw, to_raw, clock)
    room_id = _parse_room_id(room_id_raw)
    include_heatmap = _parse_bool(include_heatmap_raw, "include_heatmap")
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        if room_id is not None and repository.find_room(conn, room_id) is None:
            raise StatisticsNotFound("空间不存在")
        current_counts = repository.current_occupancy(conn, as_of, room_id)
        trend = repository.daily_trend(conn, from_day, to_day, as_of, room_id)
        top = repository.top_seats(conn, from_day, to_day, room_id)
        unused = repository.unused_seats(conn, from_day, to_day, room_id)
        cells = repository.heatmap(conn, from_day, to_day, room_id) if include_heatmap else None
    summary, days = _trend_view(trend)
    payload = {
        "meta": _meta(from_day, to_day, as_of, room_id),
        "current": {
            "occupied": current_counts["occupied"],
            "capacity": current_counts["capacity"],
            "occupancy_rate": _rate(current_counts["occupied"], current_counts["capacity"]),
        },
        "summary": summary,
        "days": days,
        "top_seats": top,
        "unused_seats": unused,
    }
    if cells is not None:
        payload["heatmap"] = _heatmap_payload(cells)
    validate_admin_dashboard(payload, from_day, to_day)
    return payload


def get_admin_heatmap(
    from_raw, to_raw, room_id_raw=None, *, clock: Callable | None = None,
    profile: str = "app",
) -> dict:
    from_day, to_day, as_of = _validate_range(from_raw, to_raw, clock)
    room_id = _parse_room_id(room_id_raw)
    with database.transaction(profile) as conn:
        repository.begin_read_snapshot(conn)
        if room_id is not None and repository.find_room(conn, room_id) is None:
            raise StatisticsNotFound("空间不存在")
        cells = repository.heatmap(conn, from_day, to_day, room_id)
    payload = {
        "meta": _meta(from_day, to_day, as_of, room_id),
        "heatmap": _heatmap_payload(cells),
    }
    validate_heatmap_payload(payload["heatmap"])
    return payload
