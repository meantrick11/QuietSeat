"""M8.1 执行器异常清理保护与归属判定的受控路径测试。

使用受控替身与本地临时目录，不连接、不操作真实数据库。
"""

import json
import sys
import tempfile
import threading
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import concurrency_checks as checks  # noqa: E402


def _load_runner():
    """以最小替身模块加载 runner，避免测试依赖数据库驱动或真实应用导入。"""
    for name in (
        "test_concurrency", "psycopg", "psycopg.conninfo", "psycopg.rows",
        "app", "app.database",
    ):
        sys.modules.pop(name, None)
    psycopg = types.ModuleType("psycopg")
    psycopg.Error = Exception
    psycopg.IsolationLevel = types.SimpleNamespace(
        READ_COMMITTED=2, REPEATABLE_READ=3,
    )
    conninfo = types.ModuleType("psycopg.conninfo")
    conninfo.conninfo_to_dict = lambda url: {}
    rows = types.ModuleType("psycopg.rows")
    rows.dict_row = object()
    psycopg.conninfo = conninfo
    psycopg.rows = rows
    app = types.ModuleType("app")
    database = types.ModuleType("app.database")
    database.resolve_database_url = lambda *args, **kwargs: url_factory
    app.database = database
    sys.modules["psycopg"] = psycopg
    sys.modules["psycopg.conninfo"] = conninfo
    sys.modules["psycopg.rows"] = rows
    sys.modules["app"] = app
    sys.modules["app.database"] = database
    import test_concurrency
    return test_concurrency


url_factory = "postgresql://postgres@127.0.0.1:5432/quietseat_test"
runner = _load_runner()


class FakeServer:
    def __init__(self, port=54321):
        self.port = port
        self.stopped = False
        self.proc = types.SimpleNamespace(pid=1234)

    def stop(self):
        self.stopped = True


def fixture_for(label):
    return {
        "label": label,
        "usernames": ["m81stub1", "m81stub2"],
        "user_ids": [101],
        "room_ids": [201],
        "seat_ids": [301, 302, 303, 304, 305, 306],
        "seat_map": {f"A{index:02d}": 300 + index for index in range(1, 7)},
        "schedule_keys": [f"201:{weekday}" for weekday in range(1, 8)],
        "closure_ids": [],
        "fixture_reservation_ids": [],
        "fixture_audit_ids": [9001, 9002],
        "sessions_expected": 0,
    }


CLEANUP_RESULT = {
    "label": "c02r01",
    "deleted": {
        "sessions_users": 1, "violations": 0, "reservations": 1,
        "room_closures": 0, "room_schedules": 7, "seats": 6, "study_rooms": 1,
    },
    "expected_delete_audits": 15,
    "cleanup_audits_generated": 15,
    "mismatches": [],
    "residual": {"users": 0, "study_rooms": 0, "seats": 0, "reservations": 0},
    "audit_residual": 0,
    "ok": True,
}


def requests_result():
    return [
        {
            "sent": True, "timeout": False, "error": None,
            "start": 100.0, "end": 100.05, "duration_ms": 50.0,
            "http_status": 201, "business_code": None, "reservation_id": 7001,
            "response_payload": {},
        },
        {
            "sent": True, "timeout": False, "error": None,
            "start": 100.001, "end": 100.06, "duration_ms": 59.0,
            "http_status": 409, "business_code": "USER_TIME_CONFLICT",
            "reservation_id": None, "response_payload": {},
        },
    ]


def barrier_info():
    return {
        "participants": 2, "arrived": 2, "released": True, "timeout": False,
        "first_arrival": "x", "last_arrival": "y", "release_time": "z",
    }


def oracle_request_public():
    return [
        {
            "participant_id": "p01", "sent": True, "timeout": False, "error": None,
            "start": 100.0, "end": 100.05, "duration_ms": 50.0,
            "http_status": 201, "business_code": None, "reservation_id": 7001,
            "contract_errors": [],
            "database_result": {"ok": True, "detail": "matched"},
            "audit_result": {"ok": True, "detail": "single matching creation audit"},
        },
        {
            "participant_id": "p02", "sent": True, "timeout": False, "error": None,
            "start": 100.001, "end": 100.06, "duration_ms": 59.0,
            "http_status": 409, "business_code": "USER_TIME_CONFLICT",
            "reservation_id": None, "contract_errors": [],
            "database_result": {"ok": True, "detail": "no reservation returned"},
            "audit_result": {"ok": True, "detail": "no creation audit residual"},
        },
    ]


ORACLE_DB_FACTS = {
    "new_reservation_ids": [7001], "new_active_count": 1,
    "seat_overlap_pairs": 0, "user_overlap_pairs": 0,
    "quota": {"max_minutes": 60.0, "target_total": 60, "exceeded": []},
    "mapping": {
        "http_db_mismatches": [], "missing_in_db": [], "unmatched_db_rows": [],
        "failed_residuals": [],
    },
    "side_effects": {"violations": 0, "user_state_changes": 0},
}
ORACLE_AUDIT_FACTS = {
    "fixture": {"actual": 14, "mismatches": []},
    "competition": {
        "actual": 1, "mismatches": [], "missing_ids": [], "duplicate_ids": [],
        "extra_ids": [],
    },
    "unexpected": {"count": 0, "details": []},
}


class RunnerPathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=SCRIPTS.parent / ".cache")
        self.addCleanup(self.temp.cleanup)
        self.manifest_path = Path(self.temp.name) / "manifest.json"
        self.manifest = runner.Manifest(self.manifest_path, {
            "version": 1, "run_id": "stub-run", "app_name": "stub-app",
            "rounds": {}, "mechanisms": {}, "isolation_check": {},
            "unknown_requests": [], "cleanup_progress": [],
        })
        self.ctx = runner.Context(
            url_factory, "stub-run", "stubtoken", "stub-app", date(2027, 1, 4),
            "stub-secret-value", self.manifest, {"rounds": [], "mechanisms": [], "failures": []},
        )
        self.ctx.server = FakeServer()

    def _participants(self, *args):
        return [
            {"participant_id": "p01", "user_index": 0, "user_id": 101, "cookie": "c1"},
            {"participant_id": "p02", "user_index": 0, "user_id": 101, "cookie": "c2"},
        ]

    def test_ownership_unproven_blocks_cleanup_and_preserves_scene(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        with mock.patch.object(runner, "create_fixture", return_value=fixture_for("c02r01")), \
                mock.patch.object(runner, "participant_logins", side_effect=self._participants), \
                mock.patch.object(
                    runner, "run_concurrent_requests",
                    side_effect=runner.OwnershipUnproven("target backend ownership unproven"),
                ), \
                mock.patch.object(runner, "cleanup_owned", cleanup):
            with self.assertRaises(getattr(runner, "PreserveRequired", Exception)):
                runner.run_black_box_round(self.ctx, "C02", 1)
        self.assertEqual(cleanup.call_count, 0)
        record = self.manifest["rounds"]["c02r01"]
        self.assertEqual(record["stage"], "preserved")
        self.assertIn("ownership", record.get("preserve_reason", ""))
        self.assertEqual(record["owned"]["user_ids"], [101])
        self.assertTrue(self.manifest_path.is_file())

    def test_settled_false_blocks_cleanup(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        with mock.patch.object(runner, "create_fixture", return_value=fixture_for("c02r01")), \
                mock.patch.object(runner, "participant_logins", side_effect=self._participants), \
                mock.patch.object(
                    runner, "run_concurrent_requests",
                    return_value=(requests_result(), barrier_info(), {
                        "unknown": [], "settle": None, "alive_remaining": [],
                    }),
                ), \
                mock.patch.object(runner, "server_active_rows", return_value=[{"pid": 1}]), \
                mock.patch.object(runner, "settle_server", return_value={
                    "settled": False, "stopped_server": True, "terminated": [], "proof": [],
                }), \
                mock.patch.object(runner, "cleanup_owned", cleanup):
            with self.assertRaises(getattr(runner, "PreserveRequired", Exception)):
                runner.run_black_box_round(self.ctx, "C02", 1)
        self.assertEqual(cleanup.call_count, 0)
        record = self.manifest["rounds"]["c02r01"]
        self.assertEqual(record["stage"], "preserved")
        self.assertIn("settle", record.get("preserve_reason", "").lower())

    def test_worker_thread_alive_blocks_cleanup(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        with mock.patch.object(runner, "create_fixture", return_value=fixture_for("c02r01")), \
                mock.patch.object(runner, "participant_logins", side_effect=self._participants), \
                mock.patch.object(
                    runner, "run_concurrent_requests",
                    return_value=(requests_result(), barrier_info(), {
                        "unknown": ["p02"], "settle": None, "alive_remaining": ["p02"],
                    }),
                ), \
                mock.patch.object(runner, "cleanup_owned", cleanup):
            with self.assertRaises(getattr(runner, "PreserveRequired", Exception)):
                runner.run_black_box_round(self.ctx, "C02", 1)
        self.assertEqual(cleanup.call_count, 0)
        record = self.manifest["rounds"]["c02r01"]
        self.assertEqual(record["stage"], "preserved")
        self.assertIn("thread", record.get("preserve_reason", "").lower())

    def test_outer_recovery_cannot_bypass_preserve(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        self.manifest["rounds"]["c02r01"] = {
            "key": "c02r01", "stage": "preserved",
            "owned": fixture_for("c02r01"),
            "preserve_reason": "ownership unproven",
        }
        self.ctx.preserve_reason = "ownership unproven"
        with mock.patch.object(runner, "cleanup_owned", cleanup):
            runner.recover_unclosed(self.ctx, self.manifest)
        self.assertEqual(cleanup.call_count, 0)
        self.assertEqual(self.manifest["rounds"]["c02r01"]["stage"], "preserved")

    def test_outer_recovery_cleans_safe_ordinary_failure(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        self.manifest["rounds"]["c02r01"] = {
            "key": "c02r01", "stage": "starting",
            "owned": fixture_for("c02r01"),
        }
        self.ctx.server = None
        with mock.patch.object(runner, "cleanup_owned", cleanup), \
                mock.patch.object(runner, "server_active_rows", return_value=[]):
            runner.recover_unclosed(self.ctx, self.manifest)
        self.assertEqual(cleanup.call_count, 1)
        self.assertEqual(self.manifest["rounds"]["c02r01"]["stage"], "cleaned")

    def test_ordinary_failure_can_still_cleanup_safely(self):
        cleanup = mock.Mock(return_value=CLEANUP_RESULT)
        with mock.patch.object(runner, "create_fixture", return_value=fixture_for("c02r01")), \
                mock.patch.object(runner, "participant_logins", side_effect=self._participants), \
                mock.patch.object(
                    runner, "run_concurrent_requests",
                    return_value=(requests_result(), barrier_info(), {
                        "unknown": [], "settle": None, "alive_remaining": [],
                    }),
                ), \
                mock.patch.object(runner, "server_active_rows", return_value=[]), \
                mock.patch.object(runner, "collect_oracle", side_effect=RuntimeError("ordinary failure")), \
                mock.patch.object(runner, "cleanup_owned", cleanup):
            with self.assertRaises(RuntimeError):
                runner.run_black_box_round(self.ctx, "C02", 1)
        self.assertEqual(cleanup.call_count, 1)
        self.assertEqual(self.manifest["rounds"]["c02r01"]["stage"], "cleaned")


class CleanupGateTests(unittest.TestCase):
    def _ctx(self):
        with tempfile.TemporaryDirectory(dir=SCRIPTS.parent / ".cache") as tmp:
            manifest = runner.Manifest(Path(tmp) / "manifest.json", {"rounds": {}, "mechanisms": {}})
            ctx = runner.Context(
                url_factory, "stub-run", "stubtoken", "stub-app", date(2027, 1, 4),
                "stub-secret-value", manifest,
                {"rounds": [], "mechanisms": [], "failures": []},
            )
            ctx.server = None
            return ctx

    def test_alive_worker_thread_blocks_gate(self):
        event = threading.Event()
        thread = threading.Thread(target=event.wait, daemon=True)
        thread.start()
        ctx = self._ctx()
        try:
            with self.assertRaises(runner.CleanupBlocked):
                runner.cleanup_gate(ctx, threads=[thread], settle=None)
            self.assertIn("thread", ctx.preserve_reason)
        finally:
            event.set()
            thread.join(2.0)

    def test_unsettled_server_blocks_gate(self):
        ctx = self._ctx()
        with self.assertRaises(runner.CleanupBlocked):
            runner.cleanup_gate(ctx, threads=(), settle={"settled": False})
        self.assertIn("settle", ctx.preserve_reason)

    def test_preserve_reason_blocks_gate(self):
        ctx = self._ctx()
        ctx.mark_preserved("ownership unproven")
        with self.assertRaises(runner.CleanupBlocked):
            runner.cleanup_gate(ctx, threads=(), settle=None)


class OwnershipClassifierTests(unittest.TestCase):
    def owned(self):
        return {
            "user_ids": [101], "room_ids": [201],
            "seat_ids": [301, 302, 303, 304, 305, 306],
            "schedule_keys": [f"201:{weekday}" for weekday in range(1, 8)],
            "closure_ids": [],
            "fixture_reservation_ids": [401],
            "request_reservation_ids": [402],
            "controlled_reservation_ids": [],
            "fixture_violation_ids": [],
            "fixture_audit_ids": [9001, 9002],
            "generated_audit_ids": [9003],
            "sessions_expected": 1,
        }

    def observed(self):
        return {
            "reservations": [
                {"id": 401, "user_id": 101, "seat_id": 301},
                {"id": 402, "user_id": 101, "seat_id": 302},
            ],
            "violations": [],
            "seats": [301, 302, 303, 304, 305, 306],
            "schedules": [f"201:{weekday}" for weekday in range(1, 8)],
            "closures": [],
            "sessions_count": 1,
            "audits": [{"id": 9001}, {"id": 9002}, {"id": 9003}],
        }

    def test_exact_owned_objects_pass(self):
        result = checks.ownership_conflicts(self.owned(), self.observed())
        self.assertTrue(result["ok"], result["conflicts"])

    def test_external_reservation_on_shared_seat_is_conflict(self):
        observed = self.observed()
        observed["reservations"].append({"id": 999, "user_id": 777, "seat_id": 301})
        result = checks.ownership_conflicts(self.owned(), observed)
        self.assertFalse(result["ok"])
        self.assertTrue(any("reservation" in item for item in result["conflicts"]))

    def test_shared_seat_owned_reservation_allowed_for_external_owner(self):
        owned = self.owned()
        owned["controlled_reservation_ids"] = [403]
        owned["shared_seat_ids"] = [999]
        observed = self.observed()
        observed["reservations"].append({"id": 403, "user_id": 101, "seat_id": 999})
        result = checks.ownership_conflicts(owned, observed)
        self.assertTrue(result["ok"], result["conflicts"])

    def test_external_audit_or_violation_or_session_is_conflict(self):
        observed = self.observed()
        observed["audits"].append({"id": 9999})
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])
        observed = self.observed()
        observed["violations"] = [{"id": 555, "reservation_id": 401}]
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])
        observed = self.observed()
        observed["sessions_count"] = 2
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])
        observed = self.observed()
        observed["seats"].append(399)
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])
        observed = self.observed()
        observed["schedules"].append("201:8")
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])
        observed = self.observed()
        observed["closures"] = [{"id": 801, "room_id": 201}]
        self.assertFalse(checks.ownership_conflicts(self.owned(), observed)["ok"])


class RunnerSelfTestDocumentation(unittest.TestCase):
    def test_cleanup_gate_requires_explicit_safe_state(self):
        self.assertTrue(hasattr(runner, "cleanup_gate"))
        self.assertTrue(hasattr(runner, "recover_unclosed"))


if __name__ == "__main__":
    unittest.main()
