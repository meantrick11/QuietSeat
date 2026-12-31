"""验证执行边界，使用临时工程和进程原始输出。"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import delivery
import task
import integration
import verification


class Verification(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=delivery.cache(task.ROOT))
        self.addCleanup(temp.cleanup)
        self.web = Path(temp.name)
        (self.web / "tests").mkdir()
        self.case = self.web / "tests/small.test.ts"
        self.case.write_text("import {test} from 'node:test';test('ok',()=>{})", encoding="utf8")
        self.configure("tests/small.test.ts")

    def configure(self, files):
        (self.web / "package.json").write_text(json.dumps({"type": "module", "scripts": {
            "test": "node --experimental-strip-types --test " + files}}), encoding="utf8")

    def run_web(self):
        return subprocess.run([sys.executable, "-B", str(task.ROOT / "scripts/verification.py")],
                              cwd=self.web, capture_output=True, timeout=30)

    def test_real_node_positive_and_negative(self):
        good = self.run_web()
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn(b"tests 1", good.stdout)
        for case in ["test('bad',()=>{throw Error('bad')})", "test.skip('skip',()=>{})", ""]:
            self.case.write_text("import {test} from 'node:test';" + case, encoding="utf8")
            self.assertNotEqual(self.run_web().returncode, 0)

    def test_inventory(self):
        for files in ["", "tests/small.test.ts tests/small.test.ts", "tests/small.test.ts && echo",
                      "tests/absent.test.ts"]:
            self.configure(files)
            self.assertNotEqual(self.run_web().returncode, 0)
        self.configure("tests/small.test.ts")
        (self.web / "tests/sub").mkdir()
        (self.web / "tests/sub/new.test.ts").touch()
        self.assertNotEqual(self.run_web().returncode, 0)

    def test_new_regression_policy(self):
        for name in ["G08", "G12", "M7.1"]:
            argv = [arg for _, command in delivery.commands(name, "regression") for arg in command]
            self.assertIn("../scripts/verification.py", argv)
            self.assertIn("pytest", argv)
            self.assertIn("build", argv)
            with self.assertRaises(ValueError):
                delivery.checked_count(name, "regression", b"Ran 8 tests in 1s\n118 passed\n")

    def test_path_boundaries(self):
        for route in ["/api/admin/users/{id}", "/admin/users/123", "/home", "/api/admin/users/me"]:
            self.assertFalse(delivery.HOME.search(route), route)
            self.assertEqual(delivery.normalize(route.encode(), self.web), route + "\n")
        for prefix in ["C:/Users", "/Users", "/home", "file:///Users"]:
            path = prefix + "/local/data"
            self.assertTrue(delivery.HOME.search(path))
        for raw in [b"password=secret", b"Authorization: Bearer dummy", b"postgres://" + b"a:b@localhost"]:
            with self.assertRaises(ValueError):
                delivery.normalize(raw, self.web)

    def test_integration_refuses_empty_or_failing_node(self):
        class Candidate:
            root = self.web

            def inventory(self):
                raise AssertionError("失败后不得继续集成")

        self.assertEqual(delivery.full_regression(), delivery.commands("G08", "regression"))
        for code, raw in [(0, b"# tests 0\n# pass 0\n"), (1, b"failed")]:
            with patch("delivery.full_regression", return_value=delivery.FRONTEND), \
                    patch("integration.subprocess.run", return_value=subprocess.CompletedProcess([], code, raw)):
                with self.assertRaises(ValueError):
                    integration.regress(Candidate())

    def test_legacy_commands_and_missing_groups(self):
        for name in ("G03", "G04", "G07"):
            self.assertNotIn(delivery.FRONTEND[0], delivery.commands(name, "regression"))
        with self.assertRaises(ValueError):
            delivery.checked_count("G08", "unit", b"Ran 1 test in 1s\nRan 0 tests in 0s\n")
        with self.assertRaises(ValueError):
            verification.check_step(["pytest"], b"no tests ran")
