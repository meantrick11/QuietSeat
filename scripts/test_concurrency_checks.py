"""M8.1 独立判定器错误候选与正例测试。仅使用标准库，不连接数据库。"""

import unittest
from datetime import datetime, timezone

from concurrency_checks import (
    EXPECTED_POLICY,
    FIXTURE_AUDIT_EXPECTED,
    MECHANISM_EXPECTED,
    MECHANISMS,
    RESPONSE_KEYS,
    SCENARIOS,
    STUDENT_CREATE_REASON,
    THRESHOLDS,
    compare_digest,
    concurrency_metrics,
    evaluate_concurrency,
    evaluate_mechanism,
    evaluate_round,
    lock_wait_proven,
    parse_digest,
    response_contract_errors,
    validate_target,
    verify_http_db_mapping,
)

SHANGHAI = timezone.utc


def make_request(participant, start, end, status, code=None, reservation_id=None, **overrides):
    record = {
        "participant_id": participant,
        "sent": True,
        "timeout": False,
        "error": None,
        "start": start,
        "end": end,
        "duration_ms": None if start is None or end is None else round((end - start) * 1000, 3),
        "http_status": status,
        "business_code": code,
        "reservation_id": reservation_id,
        "contract_errors": [],
        "database_result": {"ok": True, "detail": "stub"},
        "audit_result": {"ok": True, "detail": "stub"},
    }
    record.update(overrides)
    return record


def barrier_for(scenario):
    n = THRESHOLDS[scenario]["participants"]
    return {"participants": n, "arrived": n, "released": True, "timeout": False}


def valid_requests(scenario):
    policy = EXPECTED_POLICY[scenario]
    if scenario == "C01":
        records = [make_request("p01", 100.000, 100.050, 201, reservation_id=1001)]
        code = next(iter(policy["allowed_409_codes"]))
        for index in range(2, 21):
            records.append(make_request(
                f"p{index:02d}", 100.000 + index * 0.0002, 100.080 + index * 0.0005,
                409, code=code,
            ))
        return records
    if scenario == "C04":
        return [
            make_request(f"p{i:02d}", 100.0 + i * 0.001, 100.2 + i * 0.001, 201, reservation_id=4000 + i)
            for i in range(1, 6)
        ]
    if scenario == "C05":
        return [
            make_request("p01", 100.000, 100.050, 201, reservation_id=5001),
            make_request("p02", 100.001, 100.055, 201, reservation_id=5002),
        ]
    if scenario == "C06":
        return [
            make_request("p01", 100.000, 100.050, 201, reservation_id=6001),
            make_request("p02", 100.001, 100.060, 409, code="SEAT_TIME_CONFLICT"),
        ]
    code = next(iter(policy["allowed_409_codes"]))
    return [
        make_request("p01", 100.000, 100.050, 201, reservation_id=2001),
        make_request("p02", 100.001, 100.060, 409, code=code),
    ]


def valid_db_facts(scenario):
    policy = EXPECTED_POLICY[scenario]
    ids = [r["reservation_id"] for r in valid_requests(scenario) if r["http_status"] == 201]
    return {
        "new_reservation_ids": ids,
        "new_active_count": policy["expected_new_active"],
        "seat_overlap_pairs": 0,
        "user_overlap_pairs": 0,
        "quota": {
            "max_minutes": 480 if scenario == "C03" else 60,
            "target_total": 480 if scenario == "C03" else None,
            "exceeded": [],
        },
        "mapping": {
            "http_db_mismatches": [],
            "missing_in_db": [],
            "unmatched_db_rows": [],
            "failed_residuals": [],
        },
        "side_effects": {"violations": 0, "user_state_changes": 0},
    }


def valid_audit_facts(scenario):
    return {
        "fixture": {"actual": FIXTURE_AUDIT_EXPECTED[scenario], "mismatches": []},
        "competition": {
            "actual": EXPECTED_POLICY[scenario]["status_201"],
            "mismatches": [], "missing_ids": [], "duplicate_ids": [], "extra_ids": [],
        },
        "unexpected": {"count": 0, "details": []},
    }


def valid_extra(scenario):
    if scenario != "C06":
        return None
    return {
        "sequential_repeat": {
            "status": 409,
            "business_code": "USER_TIME_CONFLICT",
            "reservation_id": None,
            "new_reservation_id": None,
            "new_audit_created": 0,
        },
    }


def valid_round(scenario):
    return (
        barrier_for(scenario), valid_requests(scenario),
        valid_db_facts(scenario), valid_audit_facts(scenario), valid_extra(scenario),
    )


def valid_mechanism(name):
    expected = MECHANISM_EXPECTED[name]
    lock = None
    if expected["wait"]:
        lock = {
            "proven": True,
            "waiter_pid": 2001,
            "blocker_pid": 1001,
            "blocking_pids": [1001],
            "wait_event_type": "Lock",
            "wait_event": "transactionid",
            "locks": [{
                "locktype": "transactionid", "mode": "ShareLock",
                "transactionid": "777", "relation": None,
            }],
        }
    return {
        "name": name,
        "lock": lock,
        "holder": {
            "lock_order": list(expected["lock_order"]),
            "release_action": expected["release"],
            "still_open_at_response": not expected["wait"],
        },
        "http": {
            "sent": True, "timeout": False, "status": expected["status"],
            "business_code": expected["business_code"],
            "reservation_id": 9001 if expected["status"] == 201 else None,
        },
        "db": {
            "active_count": expected["active_count"],
            "holder_row_active": expected["holder_row"],
            "http_row_active": expected["http_row"],
            "target_daily_minutes": expected["daily_minutes"],
            "reservation_insert_audits": expected["insert_audits"],
            "expected_insert_audits": expected["insert_audits"],
            "other_audit_residual": 0,
        },
    }


SAMPLE_DIGEST = """STABLE_BEGIN
data_reservations|10000|aaaa
data_users|302|bbbb
existing_tables|9|cccc
STABLE_END
ALLOWED_SEQUENCE_VALUES_BEGIN
allowed_sequence_value|users_id_seq|3100
allowed_sequence_value|reservations_id_seq|20000
ALLOWED_SEQUENCE_VALUES_END
"""


class TestTargetGuard(unittest.TestCase):
    def test_valid_target(self):
        validate_target("quietseat_test", "127.0.0.1", 5432)

    def test_controlled_invalid_targets(self):
        cases = [
            ("quietseat_other", "127.0.0.1", 5432),
            ("quietseat_test", "10.0.0.5", 5432),
            ("quietseat_test", "127.0.0.1", 5433),
            ("quietseat_test", "::1", 5432),
            (None, "127.0.0.1", 5432),
            ("quietseat_test", None, 5432),
            ("quietseat_test", "127.0.0.1", None),
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    validate_target(*case)


class TestConcurrencyMetrics(unittest.TestCase):
    def test_overlap_and_inflight(self):
        records = [
            make_request("p01", 100.000, 100.050, 201, reservation_id=1),
            make_request("p02", 100.010, 100.060, 201, reservation_id=2),
            make_request("p03", 100.020, 100.070, 201, reservation_id=3),
        ]
        metrics = concurrency_metrics(records)
        self.assertEqual(metrics["sent_count"], 3)
        self.assertEqual(metrics["max_inflight"], 3)
        self.assertEqual(metrics["overlap_pairs"], 3)
        self.assertEqual(metrics["total_pairs"], 3)
        self.assertAlmostEqual(metrics["overlap_ratio"], 1.0)
        self.assertAlmostEqual(metrics["send_span_ms"], 20.0, places=3)

    def test_adjacent_intervals_do_not_overlap(self):
        records = [
            make_request("p01", 100.000, 100.050, 201, reservation_id=1),
            make_request("p02", 100.050, 100.100, 201, reservation_id=2),
        ]
        metrics = concurrency_metrics(records)
        self.assertEqual(metrics["max_inflight"], 1)
        self.assertEqual(metrics["overlap_pairs"], 0)
        self.assertAlmostEqual(metrics["overlap_ratio"], 0.0)

    def test_unsent_requests_are_excluded_from_intervals(self):
        records = [
            make_request("p01", 100.0, 100.1, 201, reservation_id=1),
            make_request("p02", 100.0, 100.1, None, sent=False),
        ]
        metrics = concurrency_metrics(records)
        self.assertEqual(metrics["sent_count"], 1)
        self.assertEqual(metrics["total_pairs"], 0)


class TestConcurrencyValidity(unittest.TestCase):
    def test_all_scenarios_valid(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = evaluate_concurrency(scenario, barrier_for(scenario), valid_requests(scenario))
                self.assertTrue(result["valid"], result["errors"])

    def test_sequential_pair_rejected(self):
        records = [
            make_request("p01", 100.0, 100.05, 201, reservation_id=1),
            make_request("p02", 100.06, 100.12, 409, code="USER_TIME_CONFLICT"),
        ]
        result = evaluate_concurrency("C02", barrier_for("C02"), records)
        self.assertFalse(result["valid"])

    def test_partial_overlap_rejected(self):
        records = [
            make_request("p01", 100.0, 100.05, 201, reservation_id=1001),
            make_request("p02", 100.001, 100.051, 409, code="SEAT_TIME_CONFLICT"),
        ]
        for index in range(3, 21):
            start = 100.1 + (index - 3) * 0.01
            records.append(make_request(
                f"p{index:02d}", start, start + 0.005, 409, code="SEAT_TIME_CONFLICT",
            ))
        result = evaluate_concurrency("C01", barrier_for("C01"), records)
        self.assertFalse(result["valid"])
        self.assertIn("max_inflight", " ".join(result["errors"]))

    def test_barrier_incomplete_rejected(self):
        barrier = barrier_for("C01")
        barrier["arrived"] = 19
        result = evaluate_concurrency("C01", barrier, valid_requests("C01"))
        self.assertFalse(result["valid"])
        barrier = barrier_for("C01")
        barrier["released"] = False
        self.assertFalse(evaluate_concurrency("C01", barrier, valid_requests("C01"))["valid"])

    def test_missing_participant_rejected(self):
        records = valid_requests("C01")[:19]
        result = evaluate_concurrency("C01", barrier_for("C01"), records)
        self.assertFalse(result["valid"])

    def test_unsent_request_rejected(self):
        records = valid_requests("C02")
        records[1] = make_request("p02", None, None, None, sent=False)
        self.assertFalse(evaluate_concurrency("C02", barrier_for("C02"), records)["valid"])

    def test_send_span_exceeded_rejected(self):
        records = valid_requests("C02")
        records[1]["start"] = 103.0
        records[1]["end"] = 103.05
        result = evaluate_concurrency("C02", barrier_for("C02"), records)
        self.assertFalse(result["valid"])
        self.assertIn("send_span", " ".join(result["errors"]))

    def test_timeout_counted_as_conflict_rejected(self):
        records = valid_requests("C02")
        records[1] = make_request(
            "p02", 100.001, 130.0, 409, code="USER_TIME_CONFLICT",
            timeout=True, error="socket.timeout",
        )
        self.assertFalse(evaluate_concurrency("C02", barrier_for("C02"), records)["valid"])

    def test_connection_error_rejected(self):
        records = valid_requests("C02")
        records[1] = make_request(
            "p02", 100.001, None, None, sent=True, error="ConnectionResetError",
        )
        self.assertFalse(evaluate_concurrency("C02", barrier_for("C02"), records)["valid"])


class TestResponseContractAndMapping(unittest.TestCase):
    def payload(self, **changes):
        value = {
            "id": 42, "seat_id": 5,
            "start_time": "2027-01-04T14:00:00+08:00",
            "end_time": "2027-01-04T15:00:00+08:00",
            "status": "BOOKED",
            "check_in_time": None, "check_out_time": None,
            "cancelled_at": None, "cancel_reason": None,
            "created_at": "2027-01-04T13:00:00+08:00",
            "updated_at": "2027-01-04T13:00:00+08:00",
        }
        value.update(changes)
        return value

    def row(self, **changes):
        value = {
            "id": 42, "user_id": 7, "seat_id": 5,
            "start_time": datetime(2027, 1, 4, 6, 0, tzinfo=SHANGHAI),
            "end_time": datetime(2027, 1, 4, 7, 0, tzinfo=SHANGHAI),
            "status": "BOOKED",
        }
        value.update(changes)
        return value

    def test_valid_payload_has_exact_contract_without_user_id(self):
        self.assertEqual(response_contract_errors(self.payload()), [])
        self.assertNotIn("user_id", RESPONSE_KEYS)
        self.assertEqual(set(self.payload()), set(RESPONSE_KEYS))

    def test_payload_with_user_id_rejected(self):
        self.assertTrue(response_contract_errors(self.payload(user_id=7)))

    def test_payload_missing_field_rejected(self):
        payload = self.payload()
        del payload["updated_at"]
        self.assertTrue(response_contract_errors(payload))
        self.assertTrue(response_contract_errors(None))

    def test_mapping_uses_session_identity_not_response_user_id(self):
        self.assertEqual(verify_http_db_mapping(self.payload(), self.row(), 7), [])

    def test_mapping_rejects_wrong_owner(self):
        errors = verify_http_db_mapping(self.payload(), self.row(user_id=8), 7)
        self.assertTrue(any("user_id" in item for item in errors))

    def test_mapping_rejects_seat_or_time_or_status_mismatch(self):
        self.assertTrue(verify_http_db_mapping(self.payload(seat_id=6), self.row(), 7))
        self.assertTrue(verify_http_db_mapping(self.payload(), self.row(status="CANCELLED"), 7))
        self.assertTrue(verify_http_db_mapping(
            self.payload(), self.row(end_time=datetime(2027, 1, 4, 7, 30, tzinfo=SHANGHAI)), 7,
        ))
        self.assertTrue(verify_http_db_mapping(
            self.payload(id=43), self.row(), 7,
        ))


class TestRoundVerdict(unittest.TestCase):
    def evaluate(self, scenario, barrier=None, requests=None, db=None, audits=None, extra=None):
        base_barrier, base_requests, base_db, base_audits, base_extra = valid_round(scenario)
        return evaluate_round(
            scenario,
            barrier if barrier is not None else base_barrier,
            requests if requests is not None else base_requests,
            db if db is not None else base_db,
            audits if audits is not None else base_audits,
            extra if extra is not None else base_extra,
        )

    def assert_fail(self, result, contains=None):
        self.assertEqual(result["verdict"], "FAIL")
        if contains:
            self.assertIn(contains, " ".join(result["failures"]))

    def test_all_scenarios_valid_rounds_pass(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = self.evaluate(scenario)
                self.assertEqual(result["verdict"], "PASS", result["failures"])

    def test_e1_correct_http_count_but_duplicate_active_rows(self):
        db = valid_db_facts("C01")
        db["user_overlap_pairs"] = 1
        self.assert_fail(self.evaluate("C01", db=db))
        db = valid_db_facts("C01")
        db["new_reservation_ids"] = db["new_reservation_ids"] + [9999]
        self.assert_fail(self.evaluate("C01", db=db))
        db = valid_db_facts("C02")
        db["seat_overlap_pairs"] = 1
        self.assert_fail(self.evaluate("C02", db=db))

    def test_e2_wrong_business_code(self):
        requests = valid_requests("C01")
        requests[1]["business_code"] = "USER_TIME_CONFLICT"
        self.assert_fail(self.evaluate("C01", requests=requests), "business_code")
        requests = valid_requests("C06")
        requests[1]["business_code"] = "DAILY_QUOTA_EXCEEDED"
        self.assert_fail(self.evaluate("C06", requests=requests), "business_code")

    def test_e3_daily_quota_exceeded(self):
        db = valid_db_facts("C03")
        db["quota"] = {"max_minutes": 540, "target_total": 540, "exceeded": ["u01"]}
        self.assert_fail(self.evaluate("C03", db=db))

    def test_e4_missing_or_duplicate_or_mixed_audits(self):
        audits = valid_audit_facts("C02")
        audits["competition"]["actual"] = 0
        self.assert_fail(self.evaluate("C02", audits=audits))
        audits = valid_audit_facts("C02")
        audits["competition"]["duplicate_ids"] = ["2001"]
        self.assert_fail(self.evaluate("C02", audits=audits))
        audits = valid_audit_facts("C02")
        audits["fixture"]["actual"] = 15
        self.assert_fail(self.evaluate("C02", audits=audits))
        audits = valid_audit_facts("C02")
        audits["competition"]["actual"] = FIXTURE_AUDIT_EXPECTED["C02"] + 1
        self.assert_fail(self.evaluate("C02", audits=audits))
        audits = valid_audit_facts("C02")
        audits["unexpected"] = {"count": 1, "details": ["orphan"]}
        self.assert_fail(self.evaluate("C02", audits=audits))

    def test_e5a_sequential_execution(self):
        requests = valid_requests("C02")
        requests[1]["start"] = 100.10
        requests[1]["end"] = 100.15
        result = self.evaluate("C02", requests=requests)
        self.assert_fail(result)

    def test_e5b_partial_overlap(self):
        requests = valid_requests("C01")
        for index, record in enumerate(requests[2:], start=2):
            record["start"] = 101.0 + index * 0.01
            record["end"] = record["start"] + 0.005
        result = self.evaluate("C01", requests=requests)
        self.assert_fail(result, "max_inflight")

    def test_e5c_barrier_incomplete_and_missing_participant(self):
        barrier = barrier_for("C01")
        barrier["arrived"] = 19
        self.assert_fail(self.evaluate("C01", barrier=barrier))
        requests = valid_requests("C01")[:19]
        self.assert_fail(self.evaluate("C01", requests=requests))

    def test_e5d_unsent_or_span(self):
        requests = valid_requests("C02")
        requests[1]["sent"] = False
        requests[1]["start"] = None
        requests[1]["end"] = None
        self.assert_fail(self.evaluate("C02", requests=requests))
        requests = valid_requests("C02")
        requests[1]["start"] = 102.5
        requests[1]["end"] = 102.55
        self.assert_fail(self.evaluate("C02", requests=requests))

    def test_e6_timeout_counted_as_conflict(self):
        requests = valid_requests("C01")
        requests[5] = make_request(
            "p06", 100.002, 130.0, 409, code="SEAT_TIME_CONFLICT",
            timeout=True, error="socket.timeout",
        )
        self.assert_fail(self.evaluate("C01", requests=requests))

    def test_response_contract_and_mapping_candidates(self):
        requests = valid_requests("C02")
        requests[0]["contract_errors"] = ["unexpected_user_id"]
        self.assert_fail(self.evaluate("C02", requests=requests))
        requests = valid_requests("C02")
        requests[0]["database_result"] = {"ok": False, "detail": "mismatch"}
        self.assert_fail(self.evaluate("C02", requests=requests))
        requests = valid_requests("C02")
        requests[1]["audit_result"] = {"ok": False, "detail": "residual audit"}
        self.assert_fail(self.evaluate("C02", requests=requests))
        db = valid_db_facts("C02")
        db["mapping"]["http_db_mismatches"] = ["2001"]
        self.assert_fail(self.evaluate("C02", db=db))
        db = valid_db_facts("C02")
        db["mapping"]["failed_residuals"] = ["extra row"]
        self.assert_fail(self.evaluate("C02", db=db))
        db = valid_db_facts("C02")
        db["side_effects"]["violations"] = 1
        self.assert_fail(self.evaluate("C02", db=db))

    def test_c06_sequential_repeat_candidates(self):
        self.assert_fail(self.evaluate("C06", extra={}), "sequential_repeat")
        extra = valid_extra("C06")
        extra["sequential_repeat"]["status"] = 201
        self.assert_fail(self.evaluate("C06", extra=extra))
        extra = valid_extra("C06")
        extra["sequential_repeat"]["business_code"] = "DAILY_QUOTA_EXCEEDED"
        self.assert_fail(self.evaluate("C06", extra=extra))
        extra = valid_extra("C06")
        extra["sequential_repeat"]["new_audit_created"] = 1
        self.assert_fail(self.evaluate("C06", extra=extra))
        extra = valid_extra("C06")
        extra["sequential_repeat"]["reservation_id"] = 6001
        self.assert_fail(self.evaluate("C06", extra=extra))

    def test_student_create_reason_is_fixed(self):
        self.assertEqual(STUDENT_CREATE_REASON, "学生创建预约")


class TestMechanismVerdict(unittest.TestCase):
    def test_all_mechanisms_valid(self):
        for name in MECHANISMS:
            with self.subTest(name=name):
                observation = valid_mechanism(name)
                result = evaluate_mechanism(name, observation)
                self.assertEqual(result["verdict"], "PASS", result["failures"])

    def test_unrelated_lock_wait_rejected(self):
        observation = valid_mechanism("B01_COMMIT")
        observation["lock"]["blocking_pids"] = [9999]
        self.assertEqual(evaluate_mechanism("B01_COMMIT", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B01_COMMIT")
        observation["lock"]["blocker_pid"] = observation["lock"]["waiter_pid"]
        self.assertEqual(evaluate_mechanism("B01_COMMIT", observation)["verdict"], "FAIL")

    def test_wrong_wait_event_or_missing_locks_rejected(self):
        observation = valid_mechanism("B03")
        observation["lock"]["wait_event_type"] = "IO"
        self.assertEqual(evaluate_mechanism("B03", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B03")
        observation["lock"]["locks"] = []
        self.assertEqual(evaluate_mechanism("B03", observation)["verdict"], "FAIL")
        self.assertFalse(lock_wait_proven({
            "waiter_pid": 1, "blocker_pid": 2, "blocking_pids": [3],
            "wait_event_type": "Lock", "wait_event": "transactionid", "locks": [],
        }))

    def test_transactionid_wait_without_relation_allowed(self):
        observation = valid_mechanism("B01_COMMIT")
        observation["lock"]["locks"][0]["relation"] = None
        self.assertEqual(evaluate_mechanism("B01_COMMIT", observation)["verdict"], "PASS")

    def test_b03_requires_explicit_user_row_lock_order(self):
        observation = valid_mechanism("B03")
        observation["holder"]["lock_order"] = ["insert_reservation"]
        self.assertEqual(evaluate_mechanism("B03", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B03")
        observation["holder"]["lock_order"] = ["insert_reservation", "users_for_update"]
        self.assertEqual(evaluate_mechanism("B03", observation)["verdict"], "FAIL")

    def test_b04_b05_require_holder_open_and_success(self):
        observation = valid_mechanism("B04")
        observation["holder"]["still_open_at_response"] = False
        self.assertEqual(evaluate_mechanism("B04", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B04")
        observation["lock"] = valid_mechanism("B01_COMMIT")["lock"]
        self.assertEqual(evaluate_mechanism("B04", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B05B")
        observation["holder"]["still_open_at_response"] = False
        self.assertEqual(evaluate_mechanism("B05B", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B05A")
        observation["holder"]["lock_order"] = ["seat_for_share", "room_for_share"]
        self.assertEqual(evaluate_mechanism("B05A", observation)["verdict"], "FAIL")

    def test_response_quota_and_audit_mismatches_rejected(self):
        observation = valid_mechanism("B01_ROLLBACK")
        observation["http"]["status"] = 409
        observation["http"]["business_code"] = "SEAT_TIME_CONFLICT"
        observation["http"]["reservation_id"] = None
        self.assertEqual(evaluate_mechanism("B01_ROLLBACK", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B02_ROLLBACK")
        observation["db"]["target_daily_minutes"] = 540
        self.assertEqual(evaluate_mechanism("B02_ROLLBACK", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B02_COMMIT")
        observation["db"]["reservation_insert_audits"] = 2
        self.assertEqual(evaluate_mechanism("B02_COMMIT", observation)["verdict"], "FAIL")
        observation = valid_mechanism("B04")
        observation["db"]["active_count"] = 1
        self.assertEqual(evaluate_mechanism("B04", observation)["verdict"], "FAIL")


class TestDigest(unittest.TestCase):
    def test_parse_and_match(self):
        parsed = parse_digest(SAMPLE_DIGEST)
        self.assertEqual(parsed["stable"]["data_users"]["count"], 302)
        self.assertEqual(parsed["stable"]["data_users"]["sha256"], "bbbb")
        self.assertEqual(parsed["sequences"]["users_id_seq"], 3100)
        result = compare_digest(parsed, parse_digest(SAMPLE_DIGEST))
        self.assertTrue(result["stable_match"])
        self.assertEqual(result["mismatched_sections"], [])
        self.assertTrue(result["sequences_not_reset"])

    def test_changed_data_rejected(self):
        changed = SAMPLE_DIGEST.replace("data_users|302|bbbb", "data_users|303|dddd")
        result = compare_digest(parse_digest(SAMPLE_DIGEST), parse_digest(changed))
        self.assertFalse(result["stable_match"])
        self.assertEqual(result["mismatched_sections"], ["data_users"])

    def test_missing_section_rejected(self):
        changed = SAMPLE_DIGEST.replace("existing_tables|9|cccc\n", "")
        result = compare_digest(parse_digest(SAMPLE_DIGEST), parse_digest(changed))
        self.assertFalse(result["stable_match"])
        self.assertIn("existing_tables", result["mismatched_sections"])

    def test_sequences_may_advance_but_not_reset(self):
        advanced = SAMPLE_DIGEST.replace("|3100", "|3105").replace("|20000", "|20050")
        result = compare_digest(parse_digest(SAMPLE_DIGEST), parse_digest(advanced))
        self.assertTrue(result["stable_match"])
        self.assertTrue(result["sequences_not_reset"])
        decreased = SAMPLE_DIGEST.replace("|20000", "|19999")
        result = compare_digest(parse_digest(SAMPLE_DIGEST), parse_digest(decreased))
        self.assertFalse(result["sequences_not_reset"])
        self.assertEqual(result["sequence_resets"], ["reservations_id_seq"])


if __name__ == "__main__":
    unittest.main()
