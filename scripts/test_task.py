"""只在临时目录创建本地 Git 仓库，不接触产品库、网络和项目分支。"""

import json
import sys
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import task
import hooks
from test_git_hooks import assets, sandbox


class Workflow(unittest.TestCase):
    def setUp(self):
        cache = task.ROOT / ".cache"
        cache.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        sandbox(self, root / "global")
        self.repo = root / "work"
        self.remote = root / "origin.git"
        self.repo.mkdir()
        self.flow = task.Flow(self.repo)
        self.branch = "feat/g02-test"
        url = patch.object(task, "ORIGIN", str(self.remote))
        url.start()
        self.addCleanup(url.stop)
        runner = patch("delivery.commands", return_value=[(".", [sys.executable, "-c", "print('Ran 1 test in 0.01s')"])])
        runner.start()
        self.addCleanup(runner.stop)
        # 临时仓库没有前后端依赖，集成改走独立入口后仍使用同一命令替身。
        suite = patch("delivery.full_regression", return_value=[(".", [sys.executable, "-c", "print(1)"])])
        suite.start()
        self.addCleanup(suite.stop)
        self.git("init", "--bare", str(self.remote))
        self.git("init", "-b", "develop")
        self.git("remote", "add", "origin", str(self.remote))
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.autocrlf", "false")
        shutil.copytree(task.ROOT / "docs/tasks/templates", self.repo / "docs/tasks/templates")
        roadmap = self.repo / task.ROADMAP
        roadmap.parent.mkdir(parents=True)
        roadmap.write_text("- [ ] M0.1 示例\n- [ ] M0.2 次项\n- [ ] M1.1 新阶段\n", encoding="utf8", newline="\n")
        shutil.copyfile(task.ROOT / ".gitattributes", self.repo / ".gitattributes")
        shutil.copyfile(task.ROOT / ".gitignore", self.repo / ".gitignore")
        assets(self.repo)
        self.git("add", ".githooks", "scripts", "config", "docs", ".gitattributes", ".gitignore")
        self.git("commit", "-m", "chore(repo): 基线", "-m", "Task: G01")
        self.git("push", "origin", "HEAD")
        self.call("create", branch=self.branch, kinds=["ui"] if self._testMethodName == "test_ui_gate" else [])
        self.folder = self.repo / "docs/tasks/active/G02"

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, stderr=subprocess.PIPE)

    def call(self, action, name="G02", **kwargs):
        return self.flow.run(action, name, **kwargs)

    def denied(self, *args, **kwargs):
        with self.assertRaises(ValueError):
            self.call(*args, **kwargs)

    def fill(self, name):
        path = self.folder / name
        path.write_text(path.read_text(encoding="utf8").replace("待填写", "测试内容"), encoding="utf8", newline="\n")

    def start(self):
        self.fill("plan.md")
        self.call("plan")
        self.call("start", reason="测试用户批准 G02 计划")

    def begin_tests(self):
        task.write(self.folder / "execution.md", "- [x] S01 最小步骤，测试记录")
        self.fill("review.md")
        self.call("testing")

    def test_step_and_round_guards(self):
        self.start()
        task.write(self.folder / "execution.md", "仅记录自己已完成")
        self.denied("testing")
        self.begin_tests()
        self.verify()
        self.assertIn("本轮证据复核", self.call("summary"))
        self.call("reject", reason="测试返工")
        self.call("retry")
        self.begin_tests()
        self.denied("verify")

    def verify(self, number=1):
        path = f"evidence/round-{number:02}"
        self.fill(path + "/report.md")
        folder = self.folder / path
        (folder / "log.txt").write_text("OK", encoding="utf8")
        results = json.loads((folder / "results.json").read_text(encoding="utf8"))
        for data in results.values():
            data.update(result="PASS", evidence="log.txt", actual="OK")
        (folder / "results.json").write_text(json.dumps(results), encoding="utf8")
        for kind in ("static", "unit", "regression"):
            self.call("run", kind=kind)
        self.call("verify")
        self.call("review")

    def test_plan_refusal_is_atomic(self):
        previous = task.ROOT / "docs/tasks/archive/M0.2/plan-v02.md"
        task.write(self.folder / "plan.md", task.read(previous))
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with self.assertRaisesRegex(ValueError, "S04.*S05"):
            self.call("plan")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})
        self.fill("plan.md")
        path = self.folder / "plan.md"
        task.write(path, task.read(path).replace("| static |", "| unit |"))
        with self.assertRaisesRegex(ValueError, "P203"):
            self.call("plan")
        self.assertEqual(before["task.json"], (self.folder / "task.json").read_bytes())

    def test_goal_gate_preserves_draft(self):
        self.fill("plan.md")
        path = self.folder / "plan.md"
        before = (self.folder / "task.json").read_bytes()
        task.write(path, task.read(path).replace("## 建设目标", "## 临时"))
        with self.assertRaisesRegex(ValueError, "P401"):
            self.call("plan")
        self.assertEqual(before, (self.folder / "task.json").read_bytes())

    def test_order_branch_and_approval(self):
        self.denied("create", "M0.1", branch="test/m0.1-next")
        self.denied("accept", reason="测试验收")
        self.denied("plan")
        self.fill("plan.md")
        self.call("plan")
        before = (self.folder / "task.json").read_bytes()
        summary = self.call("summary")
        self.assertIn("验收 3", summary)
        self.assertLessEqual(len(summary), 300)
        self.assertEqual(before, (self.folder / "task.json").read_bytes())
        self.denied("start")
        self.git("switch", "-c", "wrong")
        self.denied("start", reason="批准 G02")
        self.git("switch", self.branch)
        self.call("start", reason="批准 G02")
        self.denied("testing")

    def test_rework_and_block(self):
        self.start()
        self.call("block", reason="缺少服务")
        self.denied("verify")
        self.call("resume", reason="服务恢复")
        self.begin_tests()
        self.denied("verify")
        self.call("fail", reason="命令失败")
        self.call("retry")
        self.begin_tests()
        self.verify(2)
        self.denied("accept")
        self.denied("accept", reason="G02 验收不通过")
        self.call("reject", reason="请返工")
        self.call("retry")
        self.begin_tests()
        self.verify(3)
        self.assertTrue((self.folder / "evidence/round-02/log.txt").exists())
        self.call("audit")
        (self.folder / "evidence/round-02/log.txt").write_text("overwrite")
        self.denied("audit")

    def test_changes_invalidate_review(self):
        self.start()
        self.begin_tests()
        self.verify()
        (self.repo / "late.py").write_text("changed")
        self.denied("summary")
        self.denied("accept", reason="验收 G02")

    def test_cancel_and_dependencies(self):
        self.denied("cancel")
        self.call("cancel", reason="取消 G02")
        self.assertTrue((self.repo / "docs/tasks/cancelled/G02/task.json").exists())
        self.denied("create", "M0.2", branch="test/m0.2-next")

    def test_ui_gate(self):
        self.start()
        self.begin_tests()
        with self.assertRaisesRegex(task.Gate, "PNG"):
            self.verify()
        self.assertEqual(task.Flow(self.repo).inventory()[0]["G02"][2], "TESTING")

    def test_approved_plan_locked(self):
        self.start()
        (self.folder / "plan.md").write_text("different")
        self.denied("testing")

    def test_real_git_delivery(self):
        hooks.install(self.repo)
        self.start()
        self.begin_tests()
        self.verify()
        self.call("accept", reason="验收 G02")
        self.denied("archive")
        self.git("add", "docs")
        self.denied("commit", subject="update")
        secret = self.repo / ".env.local"
        secret.write_bytes(b"not-a-secret")
        self.git("add", "-f", "--", ".env.local")
        self.denied("commit", subject="feat(tooling): 任务治理")
        self.git("restore", "--staged", "--", ".env.local")
        self.call("commit", subject="feat(tooling): 任务治理")
        self.denied("archive")
        self.call("push")
        self.git("update-ref", "refs/remotes/origin/" + self.branch, "HEAD")
        self.assertIn("PUSHED", self.call("status"))
        self.denied("archive")
        self.call("audit")
        self.assertEqual(self.git("status", "--porcelain"), b"")
        clone = self.repo.parent / "clone"
        self.git("clone", "-b", self.branch, str(self.remote), str(clone))
        with self.assertRaises(ValueError):
            task.Flow(clone).run("archive", "G02")
        self.denied("create", "M0.1", branch="test/m0.1-next")
        self.git("branch", "drift")
        self.git("--git-dir", str(self.remote), "update-ref", "refs/heads/develop",
                 self.flow.git("rev-parse", "drift"))
        self.denied("integrate", mode="check")
        # 仅隔离 bare 远端模拟管理员还原测试起点。
        self.git("--git-dir", str(self.remote), "update-ref", "refs/heads/develop",
                 self.flow.git("rev-parse", "develop"))
        self.git("fetch", "origin")
        self.call("integrate", mode="check")
        with patch("integration.regress", side_effect=ValueError("failed")):
            self.denied("integrate", mode="apply", reason="批准 G02 合入 develop")
        self.denied("integrate", mode="publish", reason="批准 G02 推送 develop")
        self.assertEqual(self.flow.remote("develop"), self.flow.git("rev-parse", "HEAD"))
        self.call("integrate", mode="apply", reason="批准 G02 合入 develop")
        self.assertIn("LOCAL_MERGED", self.call("list"))
        self.denied("integrate", mode="publish")
        run = next((self.repo / ".cache/harness").glob("integration-*/0"))
        raw = run.read_bytes()
        run.write_bytes(b"tampered")
        self.denied("integrate", mode="publish", reason="批准 G02 推送 develop")
        run.write_bytes(raw)
        self.call("integrate", mode="publish", reason="批准 G02 推送 develop")
        self.assertIn("PUBLISHED", self.call("list"))
        self.call("archive")
        self.assertIn("ARCHIVED", self.call("list"))
        self.call("integrate", mode="publish", reason="批准 G02 推送 develop")
        fresh = self.repo.parent / "fresh"
        self.git("clone", "-b", "develop", str(self.remote), str(fresh))
        restored = task.Flow(fresh)
        restored.run("recover", mode="dry-run")
        self.assertFalse(restored.receipt("G02").exists())
        restored.run("recover", mode="apply")
        self.assertIn("ARCHIVED", restored.run("list"))
        task.save(restored.receipt("G02"), {"sha": "bad"})
        with self.assertRaises(ValueError):
            restored.run("audit")
        self.denied("create", "M0.2", branch="test/m0.2-next")
        self.call("create", "M0.1", branch="test/m0.1-next")
        archived = self.repo / "docs/tasks/archive/G02/plan.md"
        archived.write_text("tampered")
        self.denied("audit")

    def test_shared_receipt(self):
        other = self.repo.parent / "other"
        self.git("worktree", "add", str(other), "develop")
        self.assertEqual(self.flow.receipt("G02").resolve(), task.Flow(other).receipt("G02").resolve())
        receipt = self.flow.receipt("G02")
        task.save(receipt, {"test": 1})
        self.assertEqual(task.Flow(other).receipt("G02").read_bytes(), receipt.read_bytes())
        task.save(task.Flow(other).receipt("G02"), {"test": 2})
        self.assertEqual(json.loads(receipt.read_bytes()), {"test": 2})
        with self.assertRaises(ValueError):
            task.Flow(other).run("create", "G05", branch="feat/g05-test")

    def test_wrong_base(self):
        self.git("worktree", "add", "-b", "wrong", str(self.repo.parent / "other"), "develop")
        other = task.Flow(self.repo.parent / "other")
        other.git("push", "origin", "HEAD")
        with self.assertRaises(ValueError):
            other.run("create", "G05", branch="feat/g05-next")
