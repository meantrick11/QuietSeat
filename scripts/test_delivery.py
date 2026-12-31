"""G03 的反例全部运行在项目缓存下的临时仓库。"""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import delivery
import task


class Delivery(unittest.TestCase):
    def setUp(self):
        cache = task.ROOT / ".cache"
        cache.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.flow = task.Flow(self.root)
        self.git("init", "-b", "feat/g03-test")
        for file in [".gitignore", ".gitattributes"]:
            shutil.copyfile(task.ROOT / file, self.root / file)
        shutil.copytree(task.ROOT / "docs/tasks/templates", self.flow.templates)
        task.write(self.root / task.ROADMAP, "- [ ] M0.1 示例")
        task.write(self.root / "scripts/check_project.py", "print('checked')")
        self.git("add", "--", "scripts", "docs", ".gitignore", ".gitattributes")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-m", "test(tooling): 初始化测试基线")
        self.flow.initialize("G03", "feat/g03-test", self.flow.git("rev-parse", "HEAD"), [], [], "")
        self.folder = self.flow.tasks / "active/G03"
        self.round = self.folder / "evidence/round-01"
        for file in ["plan.md", "review.md"]:
            task.write(self.folder / file, task.read(self.folder / file).replace("待填写", "测试"))
        task.write(self.folder / "execution.md", "- [x] S01 测试")
        self.flow.run("plan", "G03")
        self.flow.run("start", "G03", reason="批准 G03")
        self.flow.run("testing", "G03")
        task.write(self.round / "report.md", task.read(self.round / "report.md").replace("待填写", "测试"))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.PIPE)

    def test_no_manual_pass(self):
        results = json.loads(task.read(self.round / "results.json"))
        for row in results.values():
            row["result"] = "PASS"
        task.save(self.round / "results.json", results)
        self.assertIn("未核验", self.flow.run("summary", "G03"))
        task.save(self.round / "results.json", {
            k: dict(result="PASS", actual="ok", evidence="log.txt")
            for k in ("unit", "static", "regression")
        })
        task.write(self.round / "log.txt", "fake")
        with self.assertRaisesRegex(ValueError, "采集"):
            self.flow.run("verify", "G03")

    def test_exit_and_tamper(self):
        task.write(self.root / "scripts/check_project.py", "print('bad'); raise SystemExit(7)")
        with self.assertRaisesRegex(ValueError, "7"):
            self.flow.run("run", "G03", kind="static")
        results = json.loads(task.read(self.round / "results.json"))
        self.assertEqual(results["static"]["result"], "FAIL")
        self.assertEqual(json.loads(task.read(self.round / "manifest.json"))["static"]["exit_code"], 7)
        with self.assertRaises(ValueError):
            self.flow.run("run", "G03", kind="static")

    def test_manifest_edit_and_overwrite(self):
        self.flow.run("run", "G03", kind="static")
        path = self.round / "manifest.json"
        entries = delivery.load(path)
        entries["static"]["duration_ms"] += 1
        delivery.save(path, entries)
        with self.assertRaises(ValueError):
            delivery.validate(self.root, self.round, {"static"})
        delivery.save(path, {"screenshots": []})
        with self.assertRaises(ValueError):
            self.flow.run("run", "G03", kind="unit")

    def test_separate_screenshot(self):
        import base64
        raw = delivery.raw_path(self.root, self.round)
        raw.mkdir(parents=True, exist_ok=True)
        (raw / "sample.png").write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        self.flow.run("run", "G03", kind="static")
        before = (self.round / "manifest.json").read_bytes()
        self.flow.run("collect", "G03", kind="sample.png")
        self.assertEqual(before, (self.round / "manifest.json").read_bytes())
        delivery.validate(self.root, self.round, {"static"})
        for bad in ["sample.png", "../sample.png", "manifest.json"]:
            with self.assertRaises(ValueError):
                self.flow.run("collect", "G03", kind=bad)
        (self.round / "manual/sample.png").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            delivery.validate(self.root, self.round, {"static"})

    def test_unregistered_image_and_missing_receipt(self):
        self.flow.run("run", "G03", kind="static")
        raw = delivery.raw_path(self.root, self.round)
        (raw / "broken.png").write_bytes(b"not png")
        with self.assertRaises(ValueError):
            self.flow.run("collect", "G03", kind="broken.png")
        (raw / "static.receipt").unlink()
        with self.assertRaisesRegex(ValueError, "收据"):
            delivery.validate(self.root, self.round, {"static"})
        (self.round / "loose.png").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "截图"):
            delivery.validate_external(self.root, self.round)

    def test_before_round(self):
        self.flow.run("fail", "G03", reason="测试检查前移")
        self.flow.run("retry", "G03")
        bad = self.root / "scripts/bad.py"
        bad.write_bytes(b"# bad\n\n")
        before = self.git("ls-files", "--stage")
        with self.assertRaisesRegex(ValueError, "bad.py"):
            self.flow.run("testing", "G03")
        self.assertFalse((self.round.parent / "round-02").exists())
        self.assertEqual(before, self.git("ls-files", "--stage"))

    def test_success_and_provenance(self):
        self.flow.run("run", "G03", kind="static")
        original = task.read(self.round / "logs/static.txt")
        self.assertIn("checked", original)
        delivery.validate(self.root, self.round, {"static"})
        task.write(self.round / "logs/static.txt", "changed")
        with self.assertRaises(ValueError):
            delivery.validate(self.root, self.round, {"static"})
        task.write(self.round / "logs/static.txt", original)
        raw = self.root / ".cache/harness/G03/round-01/raw/static.stdout"
        raw.write_bytes(b"forged")
        with self.assertRaises(ValueError):
            delivery.validate(self.root, self.round, {"static"})

    def test_untracked_and_index_isolation(self):
        before = self.git("ls-files", "--stage")
        bad = self.round / "new.txt"
        bad.write_bytes(b"ok\n\n")
        with self.assertRaisesRegex(ValueError, "new.txt"):
            delivery.preflight(self.root, "G03")
        task.write(bad, "ok")
        delivery.preflight(self.root, "G03")
        self.assertEqual(before, self.git("ls-files", "--stage"))
        task.write(bad, "Authorization: Bearer DEMO")
        with self.assertRaisesRegex(ValueError, "敏感"):
            delivery.preflight(self.root, "G03")

    def test_normalize(self):
        raw = b"\x1b[32mFAIL\x1b[0m  \r\nC:\\Users\\Example\\work\r\n\r\n"
        self.assertEqual(delivery.normalize(raw, self.root), "FAIL\n<user-home>\\work\n")
        with self.assertRaisesRegex(ValueError, "敏感"):
            delivery.normalize(b"Cookie: x=demo", self.root)

    def test_input_change_invalidates_pass(self):
        self.flow.run("run", "G03", kind="static")
        task.write(self.root / "scripts/check_project.py", "print('changed')")
        with self.assertRaisesRegex(ValueError, "源码"):
            delivery.validate(self.root, self.round, {"static"})

    def test_external_log_and_summary(self):
        raw = delivery.raw_path(self.root, self.round)
        raw.mkdir(exist_ok=True, parents=True)
        (raw / "browser.txt").write_bytes(b"GET /api/health 200\r\n\r\n")
        self.flow.run("collect", "G03", kind="browser.txt")
        self.assertEqual((self.round / "manual/browser.txt").read_bytes(), b"GET /api/health 200\n")
        self.assertIn("0/3", self.flow.run("summary", "G03"))
        with self.assertRaises(ValueError):
            self.flow.run("collect", "G03", kind="../external.txt")
        (self.round / "manual/browser.txt").write_bytes(b"forged")
        with self.assertRaisesRegex(ValueError, "外部日志"):
            delivery.validate_external(self.root, self.round)

    def test_empty_tests_are_not_success(self):
        with self.assertRaisesRegex(ValueError, "未运行"):
            delivery.checked_count("G03", "unit", b"Ran 0 tests in 0.01s\nOK")

    def test_api_expected_response(self):
        from probe_health import validate_response
        validate_response(200, b'{"service":"quietseat","status":"ok"}')
        for status, payload in [(500, b""), (200, b'{"status":"ok"}')]:
            with self.assertRaises(ValueError):
                validate_response(status, payload)
