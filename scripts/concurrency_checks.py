"""M8.1 并发实验纯函数判定器。

只做数据计算与判定，不做 I/O、不连接数据库、不调用被测预约服务。
并发有效性阈值与场景期望在实施前固定，不依据运行结果调整。
"""

from datetime import datetime, timezone

SCENARIOS = ("C01", "C02", "C03", "C04", "C05", "C06")

MECHANISMS = (
    "B01_COMMIT",
    "B01_ROLLBACK",
    "B02_COMMIT",
    "B02_ROLLBACK",
    "B03",
    "B04",
    "B05A",
    "B05B",
)

STUDENT_CREATE_REASON = "学生创建预约"

# 现有接口 POST /api/reservations 201 响应的完整字段集合，不含 user_id。
RESPONSE_KEYS = frozenset({
    "id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    "created_at", "updated_at",
})

# 每轮夹具固定 1 个房间 + 6 个座位 + 7 条周计划；C03 额外 3 条 7 小时前置预约。
FIXTURE_AUDIT_EXPECTED = {
    "C01": 14, "C02": 14, "C03": 17, "C04": 14, "C05": 14, "C06": 14,
}

THRESHOLDS = {
    "C01": {
        "participants": 20, "min_max_inflight": 10,
        "min_overlap_ratio": 0.5, "max_send_span_ms": 2000.0,
    },
    "C02": {
        "participants": 2, "min_max_inflight": 2,
        "min_overlap_ratio": 1.0, "max_send_span_ms": 1000.0,
    },
    "C03": {
        "participants": 2, "min_max_inflight": 2,
        "min_overlap_ratio": 1.0, "max_send_span_ms": 1000.0,
    },
    "C04": {
        "participants": 5, "min_max_inflight": 3,
        "min_overlap_ratio": 0.5, "max_send_span_ms": 2000.0,
    },
    "C05": {
        "participants": 2, "min_max_inflight": 2,
        "min_overlap_ratio": 1.0, "max_send_span_ms": 1000.0,
    },
    "C06": {
        "participants": 2, "min_max_inflight": 2,
        "min_overlap_ratio": 1.0, "max_send_span_ms": 1000.0,
    },
}

EXPECTED_POLICY = {
    "C01": {
        "status_201": 1, "status_409": 19,
        "allowed_409_codes": frozenset({"SEAT_TIME_CONFLICT"}),
        "expected_new_active": 1, "exact_daily_minutes": None,
    },
    "C02": {
        "status_201": 1, "status_409": 1,
        "allowed_409_codes": frozenset({"USER_TIME_CONFLICT"}),
        "expected_new_active": 1, "exact_daily_minutes": None,
    },
    "C03": {
        "status_201": 1, "status_409": 1,
        "allowed_409_codes": frozenset({"DAILY_QUOTA_EXCEEDED"}),
        "expected_new_active": 1, "exact_daily_minutes": 480,
    },
    "C04": {
        "status_201": 5, "status_409": 0,
        "allowed_409_codes": frozenset(),
        "expected_new_active": 5, "exact_daily_minutes": None,
    },
    "C05": {
        "status_201": 2, "status_409": 0,
        "allowed_409_codes": frozenset(),
        "expected_new_active": 2, "exact_daily_minutes": None,
    },
    "C06": {
        "status_201": 1, "status_409": 1,
        "allowed_409_codes": frozenset({"SEAT_TIME_CONFLICT", "USER_TIME_CONFLICT"}),
        "expected_new_active": 1, "exact_daily_minutes": None,
    },
}

MECHANISM_EXPECTED = {
    "B01_COMMIT": {
        "wait": True, "status": 409, "business_code": "SEAT_TIME_CONFLICT",
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "commit", "holder_row": True, "http_row": False,
        "active_count": 1, "daily_minutes": None, "insert_audits": 1,
    },
    "B01_ROLLBACK": {
        "wait": True, "status": 201, "business_code": None,
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "rollback", "holder_row": False, "http_row": True,
        "active_count": 1, "daily_minutes": None, "insert_audits": 1,
    },
    "B02_COMMIT": {
        "wait": True, "status": 409, "business_code": "DAILY_QUOTA_EXCEEDED",
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "commit", "holder_row": True, "http_row": False,
        "active_count": 4, "daily_minutes": 480, "insert_audits": 1,
    },
    "B02_ROLLBACK": {
        "wait": True, "status": 201, "business_code": None,
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "rollback", "holder_row": False, "http_row": True,
        "active_count": 4, "daily_minutes": 480, "insert_audits": 1,
    },
    "B03": {
        "wait": True, "status": 409, "business_code": "USER_TIME_CONFLICT",
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "commit", "holder_row": True, "http_row": False,
        "active_count": 1, "daily_minutes": None, "insert_audits": 1,
    },
    "B04": {
        "wait": False, "status": 201, "business_code": None,
        "lock_order": ["users_for_update", "insert_reservation"],
        "release": "commit", "holder_row": True, "http_row": True,
        "active_count": 2, "daily_minutes": None, "insert_audits": 2,
    },
    "B05A": {
        "wait": False, "status": 201, "business_code": None,
        "lock_order": ["room_for_share", "seat_for_share"],
        "release": "commit", "holder_row": False, "http_row": True,
        "active_count": 1, "daily_minutes": None, "insert_audits": 1,
    },
    "B05B": {
        "wait": False, "status": 201, "business_code": None,
        "lock_order": ["room_for_share", "seat_for_share"],
        "release": "commit", "holder_row": False, "http_row": True,
        "active_count": 1, "daily_minutes": None, "insert_audits": 1,
    },
}


def validate_target(database, host, port):
    """目标守卫：仅允许 127.0.0.1:5432/quietseat_test。"""
    if database != "quietseat_test":
        raise ValueError(f"目标数据库不允许: {database}")
    if host != "127.0.0.1":
        raise ValueError(f"目标主机不允许: {host}")
    if isinstance(port, bool) or port != 5432:
        raise ValueError(f"目标端口不允许: {port}")


def concurrency_metrics(requests):
    """由请求在途区间 [start, end) 计算发送数、最大同时在途、重叠比例与发送跨度。"""
    sent = [
        record for record in requests
        if record.get("sent") and record.get("start") is not None and record.get("end") is not None
    ]
    events = []
    for record in sent:
        events.append((record["start"], 1))
        events.append((record["end"], -1))
    events.sort(key=lambda item: (item[0], item[1]))
    current = 0
    max_inflight = 0
    for _, delta in events:
        current += delta
        if current > max_inflight:
            max_inflight = current
    pairs = 0
    for i in range(len(sent)):
        for j in range(i + 1, len(sent)):
            first, second = sent[i], sent[j]
            if first["start"] < second["end"] and second["start"] < first["end"]:
                pairs += 1
    total = len(sent) * (len(sent) - 1) // 2
    span_ms = 0.0
    if len(sent) >= 2:
        start_min = min(record["start"] for record in sent)
        start_max = max(record["start"] for record in sent)
        span_ms = (start_max - start_min) * 1000.0
    return {
        "sent_count": len(sent),
        "max_inflight": max_inflight,
        "overlap_pairs": pairs,
        "total_pairs": total,
        "overlap_ratio": (pairs / total) if total else 0.0,
        "send_span_ms": round(span_ms, 3),
    }


def evaluate_concurrency(scenario, barrier, requests):
    """按预先固定的阈值判定客户端竞争有效性。"""
    threshold = THRESHOLDS[scenario]
    expected = threshold["participants"]
    errors = []
    if not isinstance(barrier, dict):
        errors.append("missing barrier")
    else:
        if barrier.get("participants") != expected:
            errors.append(f"barrier_participants {barrier.get('participants')} != {expected}")
        if barrier.get("arrived") != expected:
            errors.append(f"barrier_arrived {barrier.get('arrived')} != {expected}")
        if barrier.get("released") is not True:
            errors.append("barrier_not_released")
        if barrier.get("timeout"):
            errors.append("barrier_timeout")
    if len(requests) != expected:
        errors.append(f"request_count {len(requests)} != {expected}")
    participants = [record.get("participant_id") for record in requests]
    if any(not item for item in participants):
        errors.append("missing_participant_id")
    if len(set(participants)) != len(participants):
        errors.append("duplicate_participant_id")
    unsent = [record.get("participant_id") for record in requests if not record.get("sent")]
    if unsent:
        errors.append("unsent:" + ",".join(str(item) for item in unsent))
    timeouts = [record.get("participant_id") for record in requests if record.get("timeout")]
    if timeouts:
        errors.append("timeout:" + ",".join(str(item) for item in timeouts))
    transport = [
        record.get("participant_id") for record in requests if record.get("error")
    ]
    if transport:
        errors.append("request_error:" + ",".join(str(item) for item in transport))
    bad_status = [
        record.get("participant_id") for record in requests
        if record.get("http_status") not in (201, 409)
    ]
    if bad_status:
        errors.append("unexpected_status:" + ",".join(str(item) for item in bad_status))
    missing_interval = [
        record.get("participant_id") for record in requests
        if record.get("sent") and (record.get("start") is None or record.get("end") is None)
    ]
    if missing_interval:
        errors.append("missing_interval:" + ",".join(str(item) for item in missing_interval))
    metrics = concurrency_metrics(requests)
    if metrics["sent_count"] != expected:
        errors.append(f"sent_count {metrics['sent_count']} != {expected}")
    if metrics["max_inflight"] < threshold["min_max_inflight"]:
        errors.append(
            f"max_inflight {metrics['max_inflight']} < {threshold['min_max_inflight']}"
        )
    if metrics["overlap_ratio"] + 1e-9 < threshold["min_overlap_ratio"]:
        errors.append(
            f"overlap_ratio {metrics['overlap_ratio']:.6f} < {threshold['min_overlap_ratio']}"
        )
    if metrics["send_span_ms"] > threshold["max_send_span_ms"] + 1e-9:
        errors.append(
            f"send_span_ms {metrics['send_span_ms']:.3f} > {threshold['max_send_span_ms']}"
        )
    return {
        "valid": not errors,
        "errors": errors,
        "metrics": metrics,
        "threshold": dict(threshold),
    }


def response_contract_errors(payload):
    """校验 201 响应字段集合符合现有接口契约（不含 user_id）。"""
    if not isinstance(payload, dict):
        return ["not_object"]
    errors = []
    keys = set(payload)
    missing = sorted(RESPONSE_KEYS - keys)
    extra = sorted(keys - RESPONSE_KEYS)
    if missing:
        errors.append("missing_keys:" + ",".join(missing))
    if extra:
        errors.append("unexpected_keys:" + ",".join(extra))
    if "user_id" in keys:
        errors.append("unexpected_user_id")
    if payload.get("status") != "BOOKED":
        errors.append("status_not_booked")
    for name in ("id", "seat_id"):
        value = payload.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            errors.append(f"{name}_invalid")
    return errors


def _instant(value):
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime")
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("naive datetime")
        return parsed.astimezone(timezone.utc)
    raise ValueError("invalid instant")


def verify_http_db_mapping(payload, db_row, participant_user_id):
    """按会话身份、参与者映射与数据库行核对归属，不依赖响应中的 user_id。"""
    errors = []
    if not isinstance(payload, dict) or not isinstance(db_row, dict):
        return ["missing_payload_or_row"]
    errors.extend(response_contract_errors(payload))
    if db_row.get("user_id") != participant_user_id:
        errors.append(
            f"user_id {db_row.get('user_id')} != participant {participant_user_id}"
        )
    if payload.get("id") != db_row.get("id"):
        errors.append(f"id {payload.get('id')} != {db_row.get('id')}")
    if payload.get("seat_id") != db_row.get("seat_id"):
        errors.append(f"seat_id {payload.get('seat_id')} != {db_row.get('seat_id')}")
    if db_row.get("status") != "BOOKED":
        errors.append(f"db status {db_row.get('status')} != BOOKED")
    for field in ("start_time", "end_time"):
        try:
            if _instant(payload.get(field)) != _instant(db_row.get(field)):
                errors.append(f"{field}_mismatch")
        except (TypeError, ValueError):
            errors.append(f"{field}_invalid")
    return errors


def evaluate_round(scenario, barrier, requests, db_facts, audit_facts, extra=None):
    """综合并发有效性、HTTP 结果、独立数据库对账与三类审计给出单轮判定。"""
    policy = EXPECTED_POLICY[scenario]
    failures = []
    concurrency = evaluate_concurrency(scenario, barrier, requests)
    if not concurrency["valid"]:
        failures.extend("concurrency: " + item for item in concurrency["errors"])
    successes = [item for item in requests if item.get("http_status") == 201]
    conflicts = [item for item in requests if item.get("http_status") == 409]
    if len(successes) != policy["status_201"]:
        failures.append(f"http_201 {len(successes)} != {policy['status_201']}")
    if len(conflicts) != policy["status_409"]:
        failures.append(f"http_409 {len(conflicts)} != {policy['status_409']}")
    others = [item for item in requests if item.get("http_status") not in (201, 409)]
    if others:
        failures.append("unexpected_status:" + ",".join(str(item.get("participant_id")) for item in others))
    for item in successes:
        participant = item.get("participant_id")
        reservation_id = item.get("reservation_id")
        if not isinstance(reservation_id, int) or isinstance(reservation_id, bool):
            failures.append(f"{participant} reservation_id missing")
        if item.get("business_code") is not None:
            failures.append(f"{participant} success_with_business_code")
        if item.get("contract_errors"):
            failures.append(
                f"{participant} response_contract:" + ",".join(str(x) for x in item["contract_errors"])
            )
    for item in conflicts:
        participant = item.get("participant_id")
        code = item.get("business_code")
        if code not in policy["allowed_409_codes"]:
            failures.append(f"{participant} business_code {code} not allowed")
        if item.get("reservation_id") is not None:
            failures.append(f"{participant} conflict_with_reservation_id")
    for item in requests:
        participant = item.get("participant_id")
        database_result = item.get("database_result") or {}
        if not database_result.get("ok"):
            failures.append(f"{participant} database_result: {database_result.get('detail')}")
        audit_result = item.get("audit_result") or {}
        if not audit_result.get("ok"):
            failures.append(f"{participant} audit_result: {audit_result.get('detail')}")
    if not isinstance(db_facts, dict):
        failures.append("missing db_facts")
    else:
        if db_facts.get("seat_overlap_pairs") != 0:
            failures.append(f"seat_overlap_pairs {db_facts.get('seat_overlap_pairs')}")
        if db_facts.get("user_overlap_pairs") != 0:
            failures.append(f"user_overlap_pairs {db_facts.get('user_overlap_pairs')}")
        http_ids = [item.get("reservation_id") for item in successes]
        if len(http_ids) != len(set(http_ids)):
            failures.append("duplicate_http_reservation_ids")
        new_ids = list(db_facts.get("new_reservation_ids") or [])
        if sorted(new_ids) != sorted(item for item in http_ids if isinstance(item, int)):
            failures.append(f"new_reservation_ids {sorted(new_ids)} != http {sorted(http_ids)}")
        if db_facts.get("new_active_count") != policy["expected_new_active"]:
            failures.append(
                f"new_active_count {db_facts.get('new_active_count')} != {policy['expected_new_active']}"
            )
        mapping = db_facts.get("mapping") or {}
        for key in ("http_db_mismatches", "missing_in_db", "unmatched_db_rows", "failed_residuals"):
            if mapping.get(key):
                failures.append(f"mapping_{key}:{mapping.get(key)}")
        quota = db_facts.get("quota") or {}
        if quota.get("exceeded"):
            failures.append(f"quota_exceeded:{quota.get('exceeded')}")
        if (quota.get("max_minutes") or 0) > 480:
            failures.append(f"quota_max_minutes {quota.get('max_minutes')} > 480")
        if policy["exact_daily_minutes"] is not None:
            if quota.get("target_total") != policy["exact_daily_minutes"]:
                failures.append(
                    f"quota_target_total {quota.get('target_total')} != {policy['exact_daily_minutes']}"
                )
        side_effects = db_facts.get("side_effects") or {}
        if side_effects.get("violations") != 0:
            failures.append(f"side_effects_violations {side_effects.get('violations')}")
        if side_effects.get("user_state_changes") != 0:
            failures.append(
                f"side_effects_user_state_changes {side_effects.get('user_state_changes')}"
            )
    if not isinstance(audit_facts, dict):
        failures.append("missing audit_facts")
    else:
        fixture = audit_facts.get("fixture") or {}
        fixture_expected = FIXTURE_AUDIT_EXPECTED[scenario]
        if fixture.get("actual") != fixture_expected:
            failures.append(f"fixture_audit {fixture.get('actual')} != {fixture_expected}")
        if fixture.get("mismatches"):
            failures.append(f"fixture_audit_mismatches:{fixture.get('mismatches')}")
        competition = audit_facts.get("competition") or {}
        if competition.get("actual") != policy["status_201"]:
            failures.append(
                f"competition_audit {competition.get('actual')} != {policy['status_201']}"
            )
        for key in ("mismatches", "missing_ids", "duplicate_ids", "extra_ids"):
            if competition.get(key):
                failures.append(f"competition_audit_{key}:{competition.get(key)}")
        unexpected = audit_facts.get("unexpected") or {}
        if unexpected.get("count") != 0:
            failures.append(f"unexpected_audits {unexpected.get('count')}")
    if scenario == "C06":
        sequential = (extra or {}).get("sequential_repeat")
        if not isinstance(sequential, dict):
            failures.append("sequential_repeat missing")
        else:
            if sequential.get("status") != 409:
                failures.append(f"sequential_repeat_status {sequential.get('status')} != 409")
            if sequential.get("business_code") not in policy["allowed_409_codes"]:
                failures.append(
                    f"sequential_repeat_code {sequential.get('business_code')} not allowed"
                )
            if sequential.get("reservation_id") is not None:
                failures.append("sequential_repeat_returned_reservation_id")
            if sequential.get("new_reservation_id") is not None:
                failures.append("sequential_repeat_created_reservation")
            if sequential.get("new_audit_created") != 0:
                failures.append(
                    f"sequential_repeat_new_audit {sequential.get('new_audit_created')}"
                )
    return {
        "verdict": "PASS" if not failures else "FAIL",
        "failures": failures,
        "metrics": concurrency["metrics"],
    }


def lock_wait_proven(lock):
    """判断目标锁等待证据是否满足精确 waiter/blocker PID 匹配。"""
    if not isinstance(lock, dict):
        return False
    waiter = lock.get("waiter_pid")
    blocker = lock.get("blocker_pid")
    if not isinstance(waiter, int) or isinstance(waiter, bool) or waiter <= 0:
        return False
    if not isinstance(blocker, int) or isinstance(blocker, bool) or blocker <= 0:
        return False
    if waiter == blocker:
        return False
    blocking = lock.get("blocking_pids")
    if not isinstance(blocking, list):
        return False
    normalized = []
    for item in blocking:
        if not isinstance(item, int) or isinstance(item, bool):
            return False
        normalized.append(item)
    if blocker not in normalized:
        return False
    if lock.get("wait_event_type") != "Lock":
        return False
    if not lock.get("wait_event"):
        return False
    locks = lock.get("locks")
    if not isinstance(locks, list) or not locks:
        return False
    for entry in locks:
        if not isinstance(entry, dict):
            return False
        if not entry.get("locktype") or not entry.get("mode"):
            return False
    return True


def evaluate_mechanism(name, observation):
    """判定受控机制实验：锁证据、显式锁序、持有事务状态、HTTP 与数据库终局。"""
    expected = MECHANISM_EXPECTED[name]
    failures = []
    if not isinstance(observation, dict):
        return {"verdict": "FAIL", "failures": ["observations missing"]}
    lock = observation.get("lock")
    proven = lock_wait_proven(lock) if isinstance(lock, dict) else False
    if expected["wait"]:
        if not isinstance(lock, dict):
            failures.append("missing lock observation")
        elif not proven:
            failures.append("target lock wait not proven")
    else:
        if proven:
            failures.append("unexpected target lock wait for non-blocking mechanism")
        if isinstance(lock, dict) and lock.get("proven") is True:
            failures.append("unexpected lock wait flag for non-blocking mechanism")
    holder = observation.get("holder") or {}
    order = list(holder.get("lock_order") or [])
    if order != expected["lock_order"]:
        failures.append(f"holder lock_order {order} != {expected['lock_order']}")
    if holder.get("release_action") != expected["release"]:
        failures.append(
            f"holder release {holder.get('release_action')} != {expected['release']}"
        )
    if expected["wait"]:
        if holder.get("still_open_at_response") is True:
            failures.append("holder still open when waiting response returned")
    elif holder.get("still_open_at_response") is not True:
        failures.append("holder was not open at response time")
    http = observation.get("http") or {}
    if not http.get("sent"):
        failures.append("request not sent")
    if http.get("timeout"):
        failures.append("request timeout")
    if http.get("error"):
        failures.append(f"request error {http.get('error')}")
    if http.get("status") != expected["status"]:
        failures.append(f"http status {http.get('status')} != {expected['status']}")
    if http.get("business_code") != expected["business_code"]:
        failures.append(
            f"business_code {http.get('business_code')} != {expected['business_code']}"
        )
    reservation_id = http.get("reservation_id")
    if expected["status"] == 201:
        if not isinstance(reservation_id, int) or isinstance(reservation_id, bool):
            failures.append("reservation_id missing on success")
    elif reservation_id is not None:
        failures.append("reservation_id present on conflict")
    db = observation.get("db") or {}
    if db.get("active_count") != expected["active_count"]:
        failures.append(f"active_count {db.get('active_count')} != {expected['active_count']}")
    if db.get("holder_row_active") != expected["holder_row"]:
        failures.append(
            f"holder_row_active {db.get('holder_row_active')} != {expected['holder_row']}"
        )
    if db.get("http_row_active") != expected["http_row"]:
        failures.append(f"http_row_active {db.get('http_row_active')} != {expected['http_row']}")
    if expected["daily_minutes"] is not None:
        if db.get("target_daily_minutes") != expected["daily_minutes"]:
            failures.append(
                f"target_daily_minutes {db.get('target_daily_minutes')} != {expected['daily_minutes']}"
            )
    if db.get("expected_insert_audits") != expected["insert_audits"]:
        failures.append(
            f"expected_insert_audits {db.get('expected_insert_audits')} != {expected['insert_audits']}"
        )
    if db.get("reservation_insert_audits") != expected["insert_audits"]:
        failures.append(
            f"reservation_insert_audits {db.get('reservation_insert_audits')} != {expected['insert_audits']}"
        )
    if db.get("other_audit_residual") != 0:
        failures.append(f"other_audit_residual {db.get('other_audit_residual')}")
    return {"verdict": "PASS" if not failures else "FAIL", "failures": failures}


def parse_digest(text):
    """解析 views_digest.sql 输出的稳定段与允许变化的序列段。"""
    stable = {}
    sequences = {}
    mode = None
    for raw in text.splitlines():
        line = raw.strip()
        if line == "STABLE_BEGIN":
            mode = "stable"
            continue
        if line == "STABLE_END":
            mode = None
            continue
        if line == "ALLOWED_SEQUENCE_VALUES_BEGIN":
            mode = "seq"
            continue
        if line == "ALLOWED_SEQUENCE_VALUES_END":
            mode = None
            continue
        if not line:
            continue
        parts = line.split("|")
        if mode == "stable" and len(parts) == 3:
            stable[parts[0]] = {"count": int(parts[1]), "sha256": parts[2]}
        elif mode == "seq" and len(parts) == 3 and parts[0] == "allowed_sequence_value":
            value = None if parts[2] == "<null>" else int(parts[2])
            sequences[parts[1]] = value
    return {"stable": stable, "sequences": sequences}


def compare_digest(before, after):
    """比较稳定摘要并检查序列只前进不重置。"""
    before_stable = (before or {}).get("stable") or {}
    after_stable = (after or {}).get("stable") or {}
    mismatched = []
    for name in sorted(set(before_stable) | set(after_stable)):
        if before_stable.get(name) != after_stable.get(name):
            mismatched.append(name)
    stable_match = bool(before_stable) and bool(after_stable) and not mismatched
    before_seq = (before or {}).get("sequences") or {}
    after_seq = (after or {}).get("sequences") or {}
    resets = []
    for name, value in before_seq.items():
        if name not in after_seq:
            resets.append(name)
            continue
        current = after_seq[name]
        if current is None or (value is not None and current < value):
            resets.append(name)
    new_sequences = sorted(set(after_seq) - set(before_seq))
    return {
        "stable_match": stable_match,
        "mismatched_sections": mismatched,
        "sequences_not_reset": not resets,
        "sequence_resets": resets,
        "new_sequences": new_sequences,
        "before_sequences": before_seq,
        "after_sequences": after_seq,
    }

def ownership_conflicts(owned, observed):
    """比对清理事务观察到的关联对象、会话与审计是否全部可证明属于本次运行。"""
    conflicts = []
    owned_users = set(int(v) for v in owned.get("user_ids", []))
    owned_rooms = set(int(v) for v in owned.get("room_ids", []))
    owned_seats = set(int(v) for v in owned.get("seat_ids", []))
    shared_seats = set(int(v) for v in owned.get("shared_seat_ids", []))
    owned_schedules = set(str(v) for v in owned.get("schedule_keys", []))
    owned_closures = set(int(v) for v in owned.get("closure_ids", []))
    owned_reservations = set(
        int(v) for v in list(owned.get("fixture_reservation_ids", []))
        + list(owned.get("request_reservation_ids", []))
        + list(owned.get("controlled_reservation_ids", []))
    )
    owned_violations = set(int(v) for v in owned.get("fixture_violation_ids", []))
    owned_audits = set(
        int(v) for v in list(owned.get("fixture_audit_ids", []))
        + list(owned.get("generated_audit_ids", []))
    )
    sessions_expected = int(owned.get("sessions_expected", 0))

    observed_reservations = observed.get("reservations", [])
    observed_res_ids = set(int(item["id"]) for item in observed_reservations)
    extra = sorted(observed_res_ids - owned_reservations)
    missing = sorted(owned_reservations - observed_res_ids)
    if extra:
        conflicts.append(f"unregistered reservations {extra}")
    if missing:
        conflicts.append(f"missing owned reservations {missing}")
    for item in observed_reservations:
        if (
            item.get("user_id") not in owned_users
            or item.get("seat_id") not in (owned_seats | shared_seats)
        ):
            conflicts.append(
                f"reservation {item.get('id')} outside owned users/seats"
            )

    observed_violations = observed.get("violations", [])
    observed_viol_ids = set(int(item["id"]) for item in observed_violations)
    extra = sorted(observed_viol_ids - owned_violations)
    missing = sorted(owned_violations - observed_viol_ids)
    if extra:
        conflicts.append(f"unregistered violations {extra}")
    if missing:
        conflicts.append(f"missing owned violations {missing}")
    for item in observed_violations:
        if item.get("reservation_id") not in owned_reservations:
            conflicts.append(
                f"violation {item.get('id')} outside owned reservations"
            )

    observed_seats = set(int(v) for v in observed.get("seats", []))
    extra = sorted(observed_seats - owned_seats)
    missing = sorted(owned_seats - observed_seats)
    if extra:
        conflicts.append(f"unregistered seats in owned rooms {extra}")
    if missing:
        conflicts.append(f"missing owned seats {missing}")

    observed_schedules = set(str(v) for v in observed.get("schedules", []))
    extra = sorted(observed_schedules - owned_schedules)
    missing = sorted(owned_schedules - observed_schedules)
    if extra:
        conflicts.append(f"unregistered schedules in owned rooms {extra}")
    if missing:
        conflicts.append(f"missing owned schedules {missing}")

    observed_closures = set(
        int(item["id"]) if isinstance(item, dict) else int(item)
        for item in observed.get("closures", [])
    )
    extra = sorted(observed_closures - owned_closures)
    missing = sorted(owned_closures - observed_closures)
    if extra:
        conflicts.append(f"unregistered closures in owned rooms {extra}")
    if missing:
        conflicts.append(f"missing owned closures {missing}")

    if int(observed.get("sessions_count", 0)) != sessions_expected:
        conflicts.append(
            f"sessions {observed.get('sessions_count')} != expected {sessions_expected}"
        )

    observed_audits = set(
        int(item["id"]) if isinstance(item, dict) else int(item)
        for item in observed.get("audits", [])
    )
    extra = sorted(observed_audits - owned_audits)
    missing = sorted(owned_audits - observed_audits)
    if extra:
        conflicts.append(f"unregistered related audits {extra}")
    if missing:
        conflicts.append(f"missing owned audits {missing}")
    return {"ok": not conflicts, "conflicts": conflicts}
