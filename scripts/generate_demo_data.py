"""生成 QuietSeat 演示数据。默认只预览，明确指定专用库后才写入。"""

import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
import random
import re
import sys

DEMO_DATABASE = "quietseat_test"
PASSWORD_ENV = "QUIETSEAT_DEMO_PASSWORD"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16
OPEN_TIME = "08:00:00"
CLOSE_TIME = "22:00:00"
SEATS_PER_ROW = 8
TABLES = (
    "users", "study_rooms", "seats", "room_schedules", "room_closures",
    "reservations", "violations", "audit_logs", "sessions",
)
ROOM_SPECS = (
    {"name": "静思自习室", "building": "明德楼", "floor": 2, "seat_count": 48, "description": "靠窗安静区"},
    {"name": "求知自习室", "building": "明德楼", "floor": 3, "seat_count": 44, "description": "适合小组自习"},
    {"name": "研读自习室", "building": "博学楼", "floor": 1, "seat_count": 44, "description": "电源座位充足"},
    {"name": "晨光自习室", "building": "博学楼", "floor": 2, "seat_count": 40, "description": "采光良好"},
    {"name": "阅览自习室", "building": "图书馆", "floor": 4, "seat_count": 40, "description": "安静阅览环境"},
)
STUDENT_COUNT = 300
ADMIN_COUNT = 2
TOTAL_SEATS = sum(spec["seat_count"] for spec in ROOM_SPECS)
SHANGHAI = timezone(timedelta(hours=8))
OPEN_MINUTE = 8 * 60
CLOSE_MINUTE = 22 * 60
WINDOW_DAYS = 90
HISTORY_DAYS = WINDOW_DAYS - 1
DURATIONS = (30, 60, 90, 120, 150, 180, 210, 240)
DAILY_LIMIT = 480
RESTRICT_DAYS = 7
VIOLATION_MINUTES = 15
BASE_TIME_MIN = 8 * 60 + 30
BASE_TIME_MAX = 19 * 60
MAINTENANCE_SEATS = tuple(range(TOTAL_SEATS - 4, TOTAL_SEATS))
RESERVATION_STATUS_COUNTS = {
    "COMPLETED": 8000,
    "CANCELLED": 800,
    "NO_SHOW": 800,
    "BOOKED": 300,
    "CHECKED_IN": 100,
}
HISTORY_STATUSES = ("COMPLETED", "CANCELLED", "NO_SHOW")
OFFENDER_COUNT = 60
AUDIT_REASON = "演示数据初始化"
AUDIT_ROLE_SETTING = "quietseat.actor_role"
AUDIT_OPERATOR_SETTING = "quietseat.operator_id"
AUDIT_REASON_SETTING = "quietseat.audit_reason"


class InjectedFailure(RuntimeError):
    """测试用事务失败注入。"""


def hash_password(password: str, salt: bytes) -> str:
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def bind_system_audit_context(cur) -> None:
    """在实际写事务内绑定事务局部 SYSTEM 审计上下文，不提供缺失上下文降级。"""
    cur.execute(
        "SELECT set_config(%s, %s, true), set_config(%s, %s, true), set_config(%s, %s, true)",
        (
            AUDIT_ROLE_SETTING, "SYSTEM",
            AUDIT_OPERATOR_SETTING, "",
            AUDIT_REASON_SETTING, AUDIT_REASON,
        ),
    )


def build_plan(seed: int, base_date: date) -> dict:
    rng = random.Random(seed)
    rooms = []
    for spec in ROOM_SPECS:
        seats = []
        for index in range(1, spec["seat_count"] + 1):
            seats.append({
                "seat_number": f"A{index:02d}",
                "position_x": (index - 1) % SEATS_PER_ROW,
                "position_y": (index - 1) // SEATS_PER_ROW,
                "rotation": 0,
                "has_power": rng.random() < 0.6,
                "is_window": rng.random() < 0.25,
                "is_quiet": rng.random() < 0.3,
            })
        rooms.append({
            "name": spec["name"],
            "building": spec["building"],
            "floor": spec["floor"],
            "description": spec["description"],
            "seats": seats,
        })
    accounts = []
    for index in range(1, STUDENT_COUNT + 1):
        accounts.append({"username": f"student{index:03d}", "real_name": f"演示学生{index:03d}", "role": "STUDENT"})
    for index in range(1, ADMIN_COUNT + 1):
        accounts.append({"username": f"admin{index:02d}", "real_name": f"演示管理员{index}", "role": "ADMIN"})
    return {"seed": seed, "base_date": base_date.isoformat(), "rooms": rooms, "accounts": accounts}


def summarize(plan: dict, mode: str) -> dict:
    return {
        "mode": mode,
        "seed": plan["seed"],
        "base_date": plan["base_date"],
        "password_hash": {
            "scheme": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
            "salt_bytes": SALT_BYTES, "dklen": SCRYPT_DKLEN,
            "format": "scrypt$N$r$p$salt$hash",
        },
        "counts": {
            "study_rooms": len(plan["rooms"]),
            "seats": sum(len(room["seats"]) for room in plan["rooms"]),
            "room_schedules": len(plan["rooms"]) * 7,
            "students": STUDENT_COUNT,
            "admins": ADMIN_COUNT,
            "users": len(plan["accounts"]),
        },
        "rooms": [
            {"building": room["building"], "floor": room["floor"], "name": room["name"], "seat_count": len(room["seats"])}
            for room in plan["rooms"]
        ],
    }


def parse_base_time(text: str) -> int:
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", text):
        raise ValueError("--base-time 需为 HH:MM")
    hour, minute = int(text[:2]), int(text[3:])
    total = hour * 60 + minute
    if hour > 23 or minute > 59 or total % 30:
        raise ValueError("--base-time 需对齐整点或半点")
    if total < BASE_TIME_MIN or total > BASE_TIME_MAX:
        raise ValueError("--base-time 需在 08:30–19:00 之间")
    return total


def format_base_time(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def day_dt(day: date, minutes: int) -> datetime:
    return datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=SHANGHAI)


def iso(moment):
    return None if moment is None else moment.astimezone(SHANGHAI).isoformat()


def seat_label(index: int) -> str:
    offset = index
    for spec in ROOM_SPECS:
        if offset < spec["seat_count"]:
            return f"{spec['name']}/A{offset + 1:02d}"
        offset -= spec["seat_count"]
    raise IndexError(index)


def overlaps(intervals: list, start: datetime, end: datetime) -> bool:
    return any(old_start < end and start < old_end for old_start, old_end in intervals)


def quota_cost(status: str, start: datetime, end: datetime, check_in, check_out) -> int:
    if status in ("BOOKED", "CHECKED_IN"):
        return int((end - start).total_seconds() // 60)
    if status == "COMPLETED":
        actual = min(check_out, end) - max(check_in, start)
        return max(0, int(actual.total_seconds() // 60))
    return 0


def calculate_restrictions(times: list):
    intervals = []
    until = None
    ordered = sorted(times)
    for moment in ordered:
        count = sum(1 for other in ordered if timedelta(0) <= moment - other <= timedelta(days=30))
        if count >= 3 and (until is None or moment >= until):
            until = moment + timedelta(days=RESTRICT_DAYS)
            intervals.append((moment, until))
    return intervals, until


class ReservationState:
    def __init__(self, base_dt: datetime, offender_users: list):
        self.base_dt = base_dt
        self.offender_users = offender_users
        self.user_intervals = [[] for _ in range(STUDENT_COUNT)]
        self.seat_intervals = [[] for _ in range(TOTAL_SEATS)]
        self.daily_used = {}
        self.violation_times = [[] for _ in range(STUDENT_COUNT)]
        self.restricted_until = [None] * STUDENT_COUNT
        self.restriction_intervals = [[] for _ in range(STUDENT_COUNT)]
        self.reservations = []
        self.maintenance = set(MAINTENANCE_SEATS)

    def is_restricted(self, user: int, moment: datetime) -> bool:
        return any(start <= moment < end for start, end in self.restriction_intervals[user])

    def add_violation(self, user: int, moment: datetime) -> None:
        times = self.violation_times[user]
        times.append(moment)
        count = sum(1 for other in times if timedelta(0) <= moment - other <= timedelta(days=30))
        current = self.restricted_until[user]
        if count >= 3 and (current is None or moment >= current):
            until = moment + timedelta(days=RESTRICT_DAYS)
            self.restricted_until[user] = until
            self.restriction_intervals[user].append((moment, until))


def build_timestamps(status: str, start: datetime, end: datetime, base_dt: datetime, rng: random.Random) -> dict:
    lead = rng.choice((30, 60, 90, 120))
    if start.date() == base_dt.date():
        created_at = min(start - timedelta(minutes=lead), base_dt)
    else:
        created_at = start - timedelta(minutes=lead)
    check_in = None
    check_out = None
    cancelled_at = None
    if status == "COMPLETED":
        check_in = start + timedelta(minutes=rng.randint(-10, 14))
        lower = max(start, check_in)
        span = int((end - lower).total_seconds() // 60)
        if rng.random() < 0.35:
            check_out = end
        else:
            check_out = end - timedelta(minutes=rng.randint(0, min(span, 90)))
    elif status == "CANCELLED":
        offset = rng.randint(5, max(5, lead - 1))
        cancelled_at = created_at + timedelta(minutes=offset)
    elif status == "CHECKED_IN":
        check_in = start + timedelta(minutes=rng.randint(-10, 14))
        if check_in > base_dt:
            check_in = base_dt
    return {
        "created_at": created_at,
        "check_in_time": check_in,
        "check_out_time": check_out,
        "cancelled_at": cancelled_at,
        "cancel_reason": None,
    }


def pick_user(rng, state, day, start, end, created_at, cost, status):
    pools = [state.offender_users, range(STUDENT_COUNT)] if status == "NO_SHOW" else [range(STUDENT_COUNT)]
    for pool in pools:
        for _ in range(160):
            user = rng.choice(pool)
            if state.is_restricted(user, created_at):
                continue
            if overlaps(state.user_intervals[user], start, end):
                continue
            if state.daily_used.get((user, day), 0) + cost > DAILY_LIMIT:
                continue
            return user
    return None


def pick_seat(rng, state, start, end, excluded):
    for _ in range(160):
        seat = rng.randrange(TOTAL_SEATS)
        if seat in excluded or overlaps(state.seat_intervals[seat], start, end):
            continue
        return seat
    order = list(range(TOTAL_SEATS))
    rng.shuffle(order)
    for seat in order:
        if seat not in excluded and not overlaps(state.seat_intervals[seat], start, end):
            return seat
    return None


def place_reservation(rng, state, day, status, start_min, duration, excluded_seats, stamps=None):
    start = day_dt(day, start_min)
    end = day_dt(day, start_min + duration)
    for _ in range(40):
        current = stamps if stamps is not None else build_timestamps(status, start, end, state.base_dt, rng)
        created_at = current["created_at"]
        cost = quota_cost(status, start, end, current["check_in_time"], current["check_out_time"])
        user = pick_user(rng, state, day, start, end, created_at, cost, status)
        if user is None:
            continue
        seat = pick_seat(rng, state, start, end, excluded_seats)
        if seat is None:
            continue
        record = {
            "user_index": user,
            "seat_index": seat,
            "status": status,
            "start": start,
            "end": end,
            "created_at": created_at,
            "check_in_time": current["check_in_time"],
            "check_out_time": current["check_out_time"],
            "cancelled_at": current["cancelled_at"],
            "cancel_reason": current["cancel_reason"],
        }
        state.user_intervals[user].append((start, end))
        state.seat_intervals[seat].append((start, end))
        if cost:
            state.daily_used[(user, day)] = state.daily_used.get((user, day), 0) + cost
        if status == "NO_SHOW":
            state.add_violation(user, start + timedelta(minutes=VIOLATION_MINUTES))
        state.reservations.append(record)
        return record
    raise RuntimeError(f"无法放置 {status} 预约 {day.isoformat()} {start_min}")


def build_history_stage(rng, state, base_date, base_dt, base_minutes):
    history_statuses = [status for status, count in RESERVATION_STATUS_COUNTS.items()
                        if status in HISTORY_STATUSES for _ in range(count)]
    rng.shuffle(history_statuses)
    window_start = base_date - timedelta(days=HISTORY_DAYS)
    base_daily, remainder = divmod(len(history_statuses), HISTORY_DAYS)
    cursor = 0
    for day_index in range(HISTORY_DAYS):
        day = window_start + timedelta(days=day_index)
        count = base_daily + (1 if day_index < remainder else 0)
        day_statuses = history_statuses[cursor:cursor + count]
        cursor += count
        descriptors = []
        for status in day_statuses:
            start_min = rng.choice(list(range(OPEN_MINUTE, CLOSE_MINUTE, 30)))
            durations = [value for value in DURATIONS if start_min + value <= CLOSE_MINUTE]
            descriptors.append((start_min, status, rng.choice(durations)))
        descriptors.sort(key=lambda item: item[0])
        for start_min, status, duration in descriptors:
            place_reservation(rng, state, day, status, start_min, duration, excluded_seats=set())

    base_day = base_date
    samples = {}

    def fixed_stamps(start, lead_minutes, check_in=None):
        return {
            "created_at": start - timedelta(minutes=lead_minutes),
            "check_in_time": check_in,
            "check_out_time": None,
            "cancelled_at": None,
            "cancel_reason": None,
        }

    pending_start = day_dt(base_day, OPEN_MINUTE)
    pending = place_reservation(
        rng, state, base_day, "BOOKED", OPEN_MINUTE, 60, state.maintenance,
        stamps=fixed_stamps(pending_start, 60),
    )
    checkable_start = base_dt
    checkable = place_reservation(
        rng, state, base_day, "BOOKED", base_minutes, 180, state.maintenance,
        stamps=fixed_stamps(checkable_start, 60),
    )
    checked_start = base_dt
    checked = place_reservation(
        rng, state, base_day, "CHECKED_IN", base_minutes, 180, state.maintenance,
        stamps=fixed_stamps(checked_start, 60, check_in=checked_start - timedelta(minutes=5)),
    )
    samples["pending_no_show"] = pending
    samples["checkable"] = checkable
    samples["checked_in"] = checked

    for _ in range(RESERVATION_STATUS_COUNTS["BOOKED"] - 2):
        start_min = rng.randrange(base_minutes + 30, CLOSE_MINUTE, 30)
        durations = [value for value in DURATIONS if start_min + value <= CLOSE_MINUTE]
        place_reservation(
            rng, state, base_day, "BOOKED", start_min, rng.choice(durations), state.maintenance,
        )
    low_start = max(OPEN_MINUTE, base_minutes - 210)
    start_choices = list(range(low_start, base_minutes + 1, 30))
    for _ in range(RESERVATION_STATUS_COUNTS["CHECKED_IN"] - 1):
        start_min = rng.choice(start_choices)
        durations = [value for value in DURATIONS
                     if start_min + value > base_minutes and start_min + value <= CLOSE_MINUTE]
        place_reservation(
            rng, state, base_day, "CHECKED_IN", start_min, rng.choice(durations), state.maintenance,
        )

    busy_at_base = set()
    for record in state.reservations:
        if record["status"] in ("BOOKED", "CHECKED_IN") and record["start"] <= base_dt < record["end"]:
            busy_at_base.add(record["seat_index"])
    idle_index = next(
        index for index in range(TOTAL_SEATS)
        if index not in state.maintenance and index not in busy_at_base
    )
    samples["idle_seat"] = idle_index
    samples["maintenance_seats"] = list(MAINTENANCE_SEATS)
    return samples


def build_reservation_plan(seed: int, base_date: date, base_minutes: int) -> dict:
    rng = random.Random(f"{seed}:{base_date.isoformat()}:{base_minutes}")
    base_dt = day_dt(base_date, base_minutes)
    offender_users = rng.sample(range(STUDENT_COUNT), OFFENDER_COUNT)
    state = ReservationState(base_dt, offender_users)
    samples = build_history_stage(rng, state, base_date, base_dt, base_minutes)
    violations = []
    for record in state.reservations:
        if record["status"] == "NO_SHOW":
            violations.append({
                "user_index": record["user_index"],
                "created_at": record["start"] + timedelta(minutes=VIOLATION_MINUTES),
            })
    violations.sort(key=lambda item: (item["created_at"], item["user_index"]))
    window_start = base_date - timedelta(days=HISTORY_DAYS)
    plan = {
        "seed": seed,
        "base_date": base_date.isoformat(),
        "base_time": format_base_time(base_minutes),
        "base_minutes": base_minutes,
        "window_start": window_start.isoformat(),
        "reservations": state.reservations,
        "violations": violations,
        "restricted_until": state.restricted_until,
        "restriction_intervals": state.restriction_intervals,
        "maintenance_seats": list(MAINTENANCE_SEATS),
        "samples": samples,
        "counts": {status: count for status, count in RESERVATION_STATUS_COUNTS.items()},
    }
    return plan


def validate_reservation_plan(plan: dict) -> dict:
    base_date = date.fromisoformat(plan["base_date"])
    base_dt = day_dt(base_date, plan["base_minutes"])
    records = plan["reservations"]
    status_counts = {}
    seat_intervals = {}
    user_intervals = {}
    records_by_user = {}
    daily_used = {}
    violations_by_user = {}
    for record in records:
        status = record["status"]
        status_counts[status] = status_counts.get(status, 0) + 1
        start, end = record["start"], record["end"]
        if not (int(start.timestamp()) % 1800 == 0 and int(end.timestamp()) % 1800 == 0):
            raise RuntimeError("预约时间未对齐半小时")
        if start.astimezone(SHANGHAI).date() != end.astimezone(SHANGHAI).date():
            raise RuntimeError("预约跨越上海日期")
        minutes = int((end - start).total_seconds() // 60)
        if minutes not in DURATIONS:
            raise RuntimeError("预约时长超出 30 分钟至 4 小时")
        if not (start.astimezone(SHANGHAI).hour * 60 + start.astimezone(SHANGHAI).minute >= OPEN_MINUTE
                and end.astimezone(SHANGHAI).hour * 60 + end.astimezone(SHANGHAI).minute <= CLOSE_MINUTE):
            raise RuntimeError("预约超出开放时段")
        if not (record["created_at"] < start and record["created_at"] <= base_dt):
            raise RuntimeError("预约创建时间不符合基准时刻")
        check_in = record["check_in_time"]
        check_out = record["check_out_time"]
        cancelled_at = record["cancelled_at"]
        if status == "BOOKED":
            if any(value is not None for value in (check_in, check_out, cancelled_at)):
                raise RuntimeError("BOOKED 附带多余时间字段")
        elif status == "CHECKED_IN":
            if check_in is None or check_out is not None or cancelled_at is not None:
                raise RuntimeError("CHECKED_IN 时间字段不符")
            if not (start - timedelta(minutes=10) <= check_in < start + timedelta(minutes=15)):
                raise RuntimeError("CHECKED_IN 签到窗口不符")
            if check_in > base_dt:
                raise RuntimeError("CHECKED_IN 签到时间晚于基准时刻")
        elif status == "COMPLETED":
            if check_in is None or check_out is None or cancelled_at is not None:
                raise RuntimeError("COMPLETED 时间字段不符")
            if not (start - timedelta(minutes=10) <= check_in < start + timedelta(minutes=15)):
                raise RuntimeError("COMPLETED 签到窗口不符")
            if not (start <= check_out <= end and check_out >= check_in):
                raise RuntimeError("COMPLETED 签退时间不符")
        elif status == "CANCELLED":
            if cancelled_at is None or check_in is not None or check_out is not None:
                raise RuntimeError("CANCELLED 时间字段不符")
            if not (record["created_at"] <= cancelled_at < start):
                raise RuntimeError("CANCELLED 时间不符")
        elif status == "NO_SHOW":
            if any(value is not None for value in (check_in, check_out, cancelled_at)):
                raise RuntimeError("NO_SHOW 附带多余时间字段")
            violations_by_user.setdefault(record["user_index"], []).append(
                start + timedelta(minutes=VIOLATION_MINUTES)
            )
        seat_intervals.setdefault(record["seat_index"], []).append((start, end))
        user_intervals.setdefault(record["user_index"], []).append((start, end))
        records_by_user.setdefault(record["user_index"], []).append(record)
        cost = quota_cost(status, start, end, check_in, check_out)
        key = (record["user_index"], start.astimezone(SHANGHAI).date())
        daily_used[key] = daily_used.get(key, 0) + cost

    if status_counts != plan["counts"] or len(records) != sum(plan["counts"].values()):
        raise RuntimeError(f"预约状态数量不符：{status_counts}")
    for intervals in list(seat_intervals.values()) + list(user_intervals.values()):
        ordered = sorted(intervals)
        for first, second in zip(ordered, ordered[1:]):
            if first[1] > second[0]:
                raise RuntimeError("存在预约时间重叠")
    max_daily = max(daily_used.values()) if daily_used else 0
    if max_daily > DAILY_LIMIT:
        raise RuntimeError(f"R05 每日额度超限：{max_daily}")
    expected_violations = [(record["user_index"], record["start"] + timedelta(minutes=VIOLATION_MINUTES))
                           for record in records if record["status"] == "NO_SHOW"]
    actual_violations = [(item["user_index"], item["created_at"]) for item in plan["violations"]]
    if sorted(expected_violations) != sorted(actual_violations):
        raise RuntimeError("违约记录与 NO_SHOW 预约不一致")

    restricted_users = 0
    active_at_base = 0
    r06_violations = 0
    for user in range(STUDENT_COUNT):
        intervals, until = calculate_restrictions(violations_by_user.get(user, []))
        if until != plan["restricted_until"][user] or intervals != plan["restriction_intervals"][user]:
            raise RuntimeError(f"R09 重算不一致：{user}")
        if until is not None:
            restricted_users += 1
            if until > base_dt:
                active_at_base += 1
        for start, end in intervals:
            for record in records_by_user.get(user, []):
                if start <= record["created_at"] < end:
                    r06_violations += 1
    if r06_violations:
        raise RuntimeError(f"R06 限制期内存在新建预约：{r06_violations}")
    if restricted_users < 1:
        raise RuntimeError("未生成任何受限用户")

    maintenance = set(plan["maintenance_seats"])
    for record in records:
        if record["status"] in ("BOOKED", "CHECKED_IN") and record["seat_index"] in maintenance:
            raise RuntimeError("维修座位承载有效预约")
    samples = plan["samples"]
    checkable = samples["checkable"]
    if not (checkable["status"] == "BOOKED" and checkable["start"] == base_dt
            and checkable["end"] == base_dt + timedelta(minutes=180)):
        raise RuntimeError("可签到样例不符合基准时刻")
    pending = samples["pending_no_show"]
    if not (pending["status"] == "BOOKED" and pending["start"] == day_dt(base_date, OPEN_MINUTE)
            and pending["end"] == day_dt(base_date, OPEN_MINUTE + 60)
            and pending["start"] + timedelta(minutes=15) <= base_dt):
        raise RuntimeError("待违约样例不符合基准时刻")
    checked = samples["checked_in"]
    if not (checked["status"] == "CHECKED_IN" and checked["end"] > base_dt
            and checked["check_in_time"] == base_dt - timedelta(minutes=5)):
        raise RuntimeError("CHECKED_IN 样例不符合签到窗口")
    for record in records:
        if record["status"] in ("BOOKED", "CHECKED_IN") and record["start"] <= base_dt < record["end"]:
            if record["seat_index"] == samples["idle_seat"]:
                raise RuntimeError("空闲座位样例在基准时刻仍有有效预约")
    return {
        "max_daily_minutes": max_daily,
        "restricted_users": restricted_users,
        "restricted_active_at_base_time": active_at_base,
        "overlaps": 0,
        "r06_violations": r06_violations,
    }


def reservation_view(record: dict, mapping=None) -> dict:
    view = {
        "status": record["status"],
        "username": f"student{record['user_index'] + 1:03d}",
        "seat_index": record["seat_index"],
        "seat_label": seat_label(record["seat_index"]),
        "start": iso(record["start"]),
        "end": iso(record["end"]),
        "created_at": iso(record["created_at"]),
        "check_in_time": iso(record["check_in_time"]),
        "check_out_time": iso(record["check_out_time"]),
        "cancelled_at": iso(record["cancelled_at"]),
        "check_in_window": [
            iso(record["start"] - timedelta(minutes=10)),
            iso(record["start"] + timedelta(minutes=15)),
        ],
    }
    if mapping:
        room, number = mapping["seat_info"][record["seat_index"]]
        view["seat"] = {
            "id": mapping["seats"][record["seat_index"]],
            "room": room,
            "seat_number": number,
        }
    return view


def summarize_reservations(plan: dict, mode: str, mapping=None, snapshot=None) -> dict:
    stats = plan["stats"]
    restricted_times = [value for value in plan["restricted_until"] if value is not None]
    samples = plan["samples"]
    maintenance = []
    for index in plan["maintenance_seats"]:
        item = {"seat_index": index, "label": seat_label(index)}
        if mapping:
            room, number = mapping["seat_info"][index]
            item.update({"id": mapping["seats"][index], "room": room, "seat_number": number})
        maintenance.append(item)
    summary = {
        "mode": mode,
        "stage": "reservations",
        "seed": plan["seed"],
        "base_date": plan["base_date"],
        "base_time": plan["base_time"],
        "window": {"start_date": plan["window_start"], "end_date": plan["base_date"]},
        "counts": {
            "reservations": len(plan["reservations"]),
            **plan["counts"],
            "violations": len(plan["violations"]),
            "restricted_users": stats["restricted_users"],
            "restricted_active_at_base_time": stats["restricted_active_at_base_time"],
            "maintenance_seats": len(plan["maintenance_seats"]),
        },
        "restrictions": {
            "users_with_restriction": stats["restricted_users"],
            "active_at_base_time": stats["restricted_active_at_base_time"],
            "expired": stats["restricted_users"] - stats["restricted_active_at_base_time"],
            "min_until": iso(min(restricted_times)) if restricted_times else None,
            "max_until": iso(max(restricted_times)) if restricted_times else None,
        },
        "max_daily_minutes": stats["max_daily_minutes"],
        "checks": {
            "r05_over_limit": 0,
            "r06_violations": stats["r06_violations"],
            "overlaps": stats["overlaps"],
        },
        "samples": {
            "checkable": reservation_view(samples["checkable"], mapping),
            "pending_no_show": reservation_view(samples["pending_no_show"], mapping),
            "checked_in": reservation_view(samples["checked_in"], mapping),
            "idle_seat": {
                "seat_index": samples["idle_seat"],
                "label": seat_label(samples["idle_seat"]),
            },
            "maintenance_seats": maintenance,
        },
    }
    if snapshot is not None:
        summary["database"] = {"name": DEMO_DATABASE, "snapshot": snapshot}
    return summary


def snapshot_db(cur) -> dict:
    counts = {}
    for table in TABLES:
        cur.execute(f"SELECT count(*) FROM {table}")
        counts[table] = cur.fetchone()[0]
    cur.execute("SELECT status, count(*) FROM seats GROUP BY status")
    by_status = dict(cur.fetchall())
    seat_status = {name: by_status.get(name, 0) for name in ("ACTIVE", "MAINTENANCE", "DISABLED")}
    cur.execute(
        "SELECT r.name, s.seat_number, s.status FROM seats s JOIN study_rooms r ON r.id = s.room_id "
        "WHERE s.status <> 'ACTIVE' ORDER BY s.id"
    )
    non_active_seats = [
        {"room": room, "seat_number": number, "status": status}
        for room, number, status in cur.fetchall()
    ]
    cur.execute("SELECT username, restricted_until FROM users WHERE restricted_until IS NOT NULL ORDER BY username")
    restricted_users = [
        [username, moment.astimezone(timezone.utc).isoformat()]
        for username, moment in cur.fetchall()
    ]
    return {
        "counts": counts,
        "seat_status": seat_status,
        "non_active_seats": non_active_seats,
        "restricted_users": restricted_users,
    }


def load_mapping(cur) -> dict:
    expected_counts = {
        "study_rooms": len(ROOM_SPECS),
        "seats": TOTAL_SEATS,
        "room_schedules": len(ROOM_SPECS) * 7,
        "users": STUDENT_COUNT + ADMIN_COUNT,
        "room_closures": 0,
        "reservations": 0,
        "violations": 0,
    }
    for table, want in expected_counts.items():
        cur.execute(f"SELECT count(*) FROM {table}")
        got = cur.fetchone()[0]
        if got != want:
            raise ValueError(f"基础数据不完整：{table} 应为 {want} 行，实际 {got} 行")
    cur.execute("SELECT id, username, role, status FROM users ORDER BY id")
    users = cur.fetchall()
    students = sorted(
        (row for row in users if row[2] == "STUDENT" and row[3] == "ACTIVE"),
        key=lambda row: row[1],
    )
    admins = [row for row in users if row[2] == "ADMIN" and row[3] == "ACTIVE"]
    expected_students = [f"student{index:03d}" for index in range(1, STUDENT_COUNT + 1)]
    if [row[1] for row in students] != expected_students or len(admins) != ADMIN_COUNT or len(users) != STUDENT_COUNT + ADMIN_COUNT:
        raise ValueError("基础数据账号与 M2.1 约定不一致")
    cur.execute("SELECT count(*) FROM users WHERE restricted_until IS NOT NULL")
    if cur.fetchone()[0] != 0:
        raise ValueError("基础数据已存在受限用户，拒绝重复写入")
    cur.execute(
        "SELECT s.id, r.name, s.seat_number, s.status FROM seats s "
        "JOIN study_rooms r ON r.id = s.room_id ORDER BY s.id"
    )
    seats = cur.fetchall()
    expected_seats = [
        (spec["name"], f"A{index:02d}")
        for spec in ROOM_SPECS
        for index in range(1, spec["seat_count"] + 1)
    ]
    if [(row[1], row[2]) for row in seats] != expected_seats:
        raise ValueError("基础数据座位与 M2.1 布局不一致")
    if any(row[3] != "ACTIVE" for row in seats):
        raise ValueError("基础数据座位状态不是全部 ACTIVE，拒绝写入")
    cur.execute(
        "SELECT room_id, count(*), min(open_time), max(close_time) FROM room_schedules GROUP BY room_id"
    )
    schedules = cur.fetchall()
    if len(schedules) != len(ROOM_SPECS) or any(
        row[1] != 7 or str(row[2]) != OPEN_TIME or str(row[3]) != CLOSE_TIME for row in schedules
    ):
        raise ValueError("基础数据周开放计划不符合 08:00–22:00 七天")
    cur.execute("SELECT id FROM study_rooms ORDER BY id")
    room_ids = {row[0] for row in cur.fetchall()}
    if {row[0] for row in schedules} != room_ids:
        raise ValueError("基础数据开放计划未覆盖全部房间")
    return {
        "users": [row[0] for row in students],
        "usernames": [row[1] for row in students],
        "seats": [row[0] for row in seats],
        "seat_info": {index: (row[1], row[2]) for index, row in enumerate(seats)},
    }


def write_reservations(cur, plan: dict, mapping: dict) -> None:
    user_ids = mapping["users"]
    seat_ids = mapping["seats"]
    rows = [
        (
            user_ids[record["user_index"]], seat_ids[record["seat_index"]],
            record["start"], record["end"], record["status"],
            record["check_in_time"], record["check_out_time"],
            record["cancelled_at"], record["cancel_reason"], record["created_at"],
        )
        for record in plan["reservations"]
    ]
    cur.executemany(
        "INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, "
        "check_in_time, check_out_time, cancelled_at, cancel_reason, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        rows,
    )
    cur.execute(
        "INSERT INTO violations (reservation_id, type, created_at) "
        "SELECT id, 'NO_SHOW', start_time + interval '15 minutes' FROM reservations "
        "WHERE status = 'NO_SHOW' ORDER BY id"
    )
    if cur.rowcount != plan["counts"]["NO_SHOW"]:
        raise RuntimeError(f"违约记录写入 {cur.rowcount} 行，预期 {plan['counts']['NO_SHOW']}")
    restricted_rows = [
        (until, user_ids[user])
        for user, until in enumerate(plan["restricted_until"])
        if until is not None
    ]
    if restricted_rows:
        cur.executemany("UPDATE users SET restricted_until = %s WHERE id = %s", restricted_rows)
    maintenance_ids = [seat_ids[index] for index in plan["maintenance_seats"]]
    cur.execute("UPDATE seats SET status = 'MAINTENANCE' WHERE id = ANY(%s)", (maintenance_ids,))
    if cur.rowcount != len(maintenance_ids):
        raise RuntimeError(f"维修座位更新 {cur.rowcount} 行，预期 {len(maintenance_ids)}")


def verify_written(cur, plan: dict) -> None:
    cur.execute("SELECT status, count(*) FROM reservations GROUP BY status")
    got = dict(cur.fetchall())
    want = {status: plan["counts"][status] for status in plan["counts"]}
    if got != want:
        raise RuntimeError(f"写入后预约状态分布不符：{got}")
    cur.execute("SELECT count(*) FROM violations WHERE type = 'NO_SHOW'")
    if cur.fetchone()[0] != plan["counts"]["NO_SHOW"]:
        raise RuntimeError("写入后违约记录数量不符")
    cur.execute(
        "SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id "
        "WHERE v.created_at <> r.start_time + interval '15 minutes'"
    )
    if cur.fetchone()[0]:
        raise RuntimeError("违约时间与预约开始后 15 分钟不一致")
    cur.execute("SELECT count(*) FROM users WHERE restricted_until IS NOT NULL")
    expected_restricted = sum(1 for value in plan["restricted_until"] if value is not None)
    if cur.fetchone()[0] != expected_restricted:
        raise RuntimeError("写入后受限用户数量不符")
    cur.execute("SELECT count(*) FROM seats WHERE status = 'MAINTENANCE'")
    if cur.fetchone()[0] != len(plan["maintenance_seats"]):
        raise RuntimeError("写入后维修座位数量不符")


def connect_params(args) -> dict:
    params = {
        "host": args.host,
        "port": args.port,
        "dbname": args.database,
        "user": args.user,
        "connect_timeout": 5,
    }
    params["password"] = os.environ["PGPASSWORD"]
    return params


def validate_apply_args(args, stage="base") -> None:
    if not args.database:
        raise ValueError("写入必须指定 --database quietseat_test")
    if args.database != DEMO_DATABASE:
        raise ValueError("只允许写入专用库 quietseat_test")
    if args.host not in {"127.0.0.1", "::1"}:
        raise ValueError("只允许连接本机回环地址")
    if not os.environ.get("PGPASSWORD"):
        raise ValueError("写入需要临时环境变量 PGPASSWORD")
    if stage == "base" and not os.environ.get(PASSWORD_ENV):
        raise ValueError(f"写入需要临时环境变量 {PASSWORD_ENV}")


def build_account_rows(plan: dict, password: str) -> list:
    rows = []
    for account in plan["accounts"]:
        salt = hashlib.sha256(f"{plan['seed']}:{account['username']}".encode("utf-8")).digest()[:SALT_BYTES]
        rows.append((account["username"], hash_password(password, salt), account["real_name"], account["role"]))
    return rows


def apply_plan(plan: dict, args, demo_password: str) -> dict:
    import psycopg

    account_rows = build_account_rows(plan, demo_password)
    params = connect_params(args)
    with psycopg.connect(**params) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                bind_system_audit_context(cur)
                for table in TABLES:
                    cur.execute(f"SELECT count(*) FROM {table}")
                    existing = cur.fetchone()[0]
                    if existing:
                        raise ValueError(f"目标库表 {table} 已有 {existing} 行，拒绝写入")
                for room in plan["rooms"]:
                    cur.execute(
                        "INSERT INTO study_rooms (name, building, floor, description) VALUES (%s, %s, %s, %s) RETURNING id",
                        (room["name"], room["building"], room["floor"], room["description"]),
                    )
                    room_id = cur.fetchone()[0]
                    cur.executemany(
                        "INSERT INTO seats (room_id, seat_number, position_x, position_y, rotation, has_power, is_window, is_quiet) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        [
                            (
                                room_id, seat["seat_number"], seat["position_x"], seat["position_y"],
                                seat["rotation"], seat["has_power"], seat["is_window"], seat["is_quiet"],
                            )
                            for seat in room["seats"]
                        ],
                    )
                    cur.executemany(
                        "INSERT INTO room_schedules (room_id, weekday, open_time, close_time) VALUES (%s, %s, %s, %s)",
                        [(room_id, weekday, OPEN_TIME, CLOSE_TIME) for weekday in range(1, 8)],
                    )
                cur.executemany(
                    "INSERT INTO users (username, password_hash, real_name, role) VALUES (%s, %s, %s, %s)",
                    account_rows,
                )
                expected = {"study_rooms": 5, "seats": 216, "room_schedules": 35, "users": 302}
                for table, want in expected.items():
                    cur.execute(f"SELECT count(*) FROM {table}")
                    got = cur.fetchone()[0]
                    if got != want:
                        raise ValueError(f"表 {table} 写入后为 {got} 行，预期 {want}")
    return summarize(plan, "apply")


def apply_reservations(plan: dict, args) -> dict:
    import psycopg

    params = connect_params(args)
    with psycopg.connect(**params) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                bind_system_audit_context(cur)
                mapping = load_mapping(cur)
                write_reservations(cur, plan, mapping)
                verify_written(cur, plan)
        with conn.cursor() as cur:
            after = snapshot_db(cur)
    return summarize_reservations(plan, "apply", mapping=mapping, snapshot=after)


def rollback_check(plan: dict, args) -> dict:
    import psycopg

    params = connect_params(args)
    with psycopg.connect(**params) as conn:
        with conn.cursor() as cur:
            before = snapshot_db(cur)
        try:
            with conn.transaction():
                with conn.cursor() as cur:
                    bind_system_audit_context(cur)
                    mapping = load_mapping(cur)
                    write_reservations(cur, plan, mapping)
                    verify_written(cur, plan)
                    staged = snapshot_db(cur)
                    raise InjectedFailure("测试失败注入，整批回滚")
        except InjectedFailure:
            pass
        with conn.cursor() as cur:
            after = snapshot_db(cur)
    return {
        "mode": "rollback-check",
        "stage": "reservations",
        "seed": plan["seed"],
        "base_date": plan["base_date"],
        "base_time": plan["base_time"],
        "injected_failure": True,
        "before": before,
        "staged": staged,
        "after": after,
        "restored": before == after,
        "checks": {
            "before_equals_after": before == after,
            "staged_changed": staged != before,
            "staged_reservations": staged["counts"]["reservations"],
            "staged_violations": staged["counts"]["violations"],
            "staged_maintenance_seats": staged["seat_status"]["MAINTENANCE"],
            "staged_restricted_users": len(staged["restricted_users"]),
            "after_restricted_users": len(after["restricted_users"]),
            "after_maintenance_seats": after["seat_status"]["MAINTENANCE"],
        },
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="生成 QuietSeat 演示数据")
    parser.add_argument("--seed", type=int, default=20261225, help="固定随机种子")
    parser.add_argument("--base-date", default="", help="基准日期 YYYY-MM-DD，默认当天")
    parser.add_argument("--base-time", default="14:00", help="基准时刻 HH:MM（Asia/Shanghai，默认 14:00）")
    parser.add_argument("--stage", default="base", help="生成阶段：base 或 reservations")
    parser.add_argument("--inject-failure", action="store_true", help="仅 reservations 写入：事务末尾注入失败验证整批回滚")
    parser.add_argument("--apply", action="store_true", help="实际写入专用库，默认仅预览")
    parser.add_argument("--database", default="", help="目标库，写入时必须为 quietseat_test")
    parser.add_argument("--host", default="127.0.0.1", help="数据库地址，仅允许回环地址")
    parser.add_argument("--port", type=int, default=5432, help="数据库端口")
    parser.add_argument("--user", default="postgres", help="数据库用户")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        base_date = date.fromisoformat(args.base_date) if args.base_date else date.today()
    except ValueError:
        print("拒绝执行：--base-date 需为 YYYY-MM-DD", file=sys.stderr)
        return 2
    try:
        if args.stage not in {"base", "reservations"}:
            raise ValueError("--stage 仅支持 base 或 reservations")
        if args.inject_failure and (not args.apply or args.stage != "reservations"):
            raise ValueError("--inject-failure 仅用于 reservations 阶段写入")
        if args.stage == "base":
            if args.apply:
                validate_apply_args(args, "base")
            plan = build_plan(args.seed, base_date)
            if not args.apply:
                print(json.dumps(summarize(plan, "preview"), ensure_ascii=False, indent=2, sort_keys=True))
                return 0
            result = apply_plan(plan, args, os.environ[PASSWORD_ENV])
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        base_minutes = parse_base_time(args.base_time)
        if args.apply:
            validate_apply_args(args, "reservations")
        plan = build_reservation_plan(args.seed, base_date, base_minutes)
        plan["stats"] = validate_reservation_plan(plan)
        if not args.apply:
            print(json.dumps(summarize_reservations(plan, "preview"), ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.inject_failure:
            result = rollback_check(plan, args)
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
            print("注入失败：测试异常触发整批回滚", file=sys.stderr)
            return 1
        result = apply_reservations(plan, args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (ValueError, OSError) as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"执行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
