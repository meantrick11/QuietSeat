"""生成 QuietSeat 演示基础数据。默认只预览，明确指定专用库后才写入。"""

import argparse
from datetime import date
import hashlib
import json
import os
import random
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


def hash_password(password: str, salt: bytes) -> str:
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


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


def validate_apply_args(args) -> None:
    if not args.database:
        raise ValueError("写入必须指定 --database quietseat_test")
    if args.database != DEMO_DATABASE:
        raise ValueError("只允许写入专用库 quietseat_test")
    if args.host not in {"127.0.0.1", "::1"}:
        raise ValueError("只允许连接本机回环地址")
    if not os.environ.get("PGPASSWORD"):
        raise ValueError("写入需要临时环境变量 PGPASSWORD")
    if not os.environ.get(PASSWORD_ENV):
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
    params = {
        "host": args.host, "port": args.port, "dbname": args.database, "user": args.user,
        "connect_timeout": 5,
    }
    params["password"] = os.environ["PGPASSWORD"]
    with psycopg.connect(**params) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="生成 QuietSeat 演示基础数据")
    parser.add_argument("--seed", type=int, default=20261225, help="固定随机种子")
    parser.add_argument("--base-date", default="", help="基准日期 YYYY-MM-DD，默认当天")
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
        if args.apply:
            validate_apply_args(args)
        plan = build_plan(args.seed, base_date)
        if not args.apply:
            print(json.dumps(summarize(plan, "preview"), ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        result = apply_plan(plan, args, os.environ[PASSWORD_ENV])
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
