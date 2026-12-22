"""隔离系统、用户配置和网络，只向本地 bare 仓库写入。"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import shutil
from unittest.mock import patch

import hooks

ROOT = Path(__file__).resolve().parents[1]


def sandbox(case, config):
    for key, value in {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_COUNT": "0"}.items():
        if key in os.environ:
            case.addCleanup(os.environ.__setitem__, key, os.environ[key])
        else:
            case.addCleanup(os.environ.pop, key, None)
        os.environ[key] = value


def assets(repo):
    for rel in [hooks.CONFIG, *("scripts/" + n for n in hooks.FILES),
                *(".githooks/" + n for n in hooks.HOOKS)]:
        (repo / rel).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / rel, repo / rel)


class Native(unittest.TestCase):
    def setUp(self):
        (ROOT / ".cache").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".cache")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "工作 区"
        self.repo.mkdir()
        self.remote = self.base / "origin.git"
        self.global_file = self.base / "global"
        sandbox(self, self.global_file)
        self.git("init", "--bare", str(self.remote))
        self.git("init", "-b", "develop")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", str(self.remote))
        (self.repo / "base").write_bytes(b"start\n")
        assets(self.repo)
        self.git("add", "base", ".githooks", "scripts", "config")
        self.git("commit", "-m", "chore(repo): 初始提交")
        self.git("push", "origin", "develop")

    def git(self, *args, deny=False):
        result = subprocess.run(["git", *args], cwd=self.repo, capture_output=True)
        self.assertEqual(bool(result.returncode), deny, result.stderr.decode(errors="replace"))
        return result.stdout.strip()

    def test_unprotected_control(self):
        self.git("switch", "-c", "feat/g05-sample")
        before = self.git("rev-parse", "HEAD")
        (self.repo / "base").write_bytes(b"changed\n")
        self.git("commit", "-am", "feat(repo): 未验收", "-m", "Task: G99")
        self.assertNotEqual(before, self.git("rev-parse", "HEAD"))
        self.git("push", "origin", "HEAD:refs/heads/main")
        self.assertIn(self.git("rev-parse", "HEAD"), self.git("ls-remote", "origin", "refs/heads/main"))
    def test_index_blobs(self):
        from git_adapter import inspect_index, default_policy
        (self.repo / "中文 文件").write_bytes(b"bad\r\n")
        self.git("add", "--", "中文 文件")
        (self.repo / "中文 文件").write_bytes(b"good\n")
        with self.assertRaisesRegex(ValueError, "FILE"):
            inspect_index(self.repo, default_policy(), "G05")
        self.git("add", "中文 文件")
        inspect_index(self.repo, default_policy(), "G05")
        self.git("update-index", "--chmod=+x", "base")
        with self.assertRaises(ValueError):
            inspect_index(self.repo, default_policy(), "G05")

    def test_native_rejection(self):
        hooks.install(self.repo)
        self.git("switch", "-c", "feat/g05-stub")
        before = self.git("rev-parse", "HEAD")
        (self.repo / "base").write_bytes(b"direct\n")
        self.git("commit", "-am", "feat(repo): 未验收", deny=True)
        self.assertEqual(before, self.git("rev-parse", "HEAD"))
        self.git("push", "origin", "HEAD:refs/heads/main", deny=True)
        self.assertFalse(self.git("ls-remote", "origin", "refs/heads/main"))

    def test_install_chain_and_restore(self):
        prior = self.base / "previous hooks"
        prior.mkdir()
        marker = self.base / "calls"
        hook = prior / "pre-push"
        hook.write_bytes(f'#!/bin/sh\ncat >> "{marker.as_posix()}"\n'.encode())
        hook.chmod(0o755)
        self.git("config", "--global", "core.hooksPath", prior.as_posix())
        original = self.global_file.read_bytes()
        hooks.install(self.repo, preview=True)
        self.assertFalse(hooks.location(self.repo).exists())
        with patch("hooks.audit", side_effect=ValueError("injected")):
            with self.assertRaises(ValueError):
                hooks.install(self.repo)
        self.assertEqual(hooks.prior_path(self.repo), prior)
        hooks.install(self.repo)
        hooks.install(self.repo)
        other = self.base / "second"
        self.git("worktree", "add", "--detach", str(other), "HEAD")
        self.assertEqual(hooks.audit(self.repo), hooks.audit(other))
        self.git("push", "origin", "HEAD:refs/heads/main", deny=True)
        self.assertEqual(len(marker.read_bytes().splitlines()), 1)
        hooks.uninstall(other)
        self.assertEqual(hooks.prior_path(self.repo), prior)
        self.assertEqual(original, self.global_file.read_bytes())

    def test_missing_runtime_and_policy_change(self):
        hooks.install(self.repo)
        path = hooks.location(self.repo)
        (self.repo / hooks.CONFIG).write_bytes(b"{}")
        self.assertNotEqual((path / "git-policy.json").read_bytes(), b"{}")
        (path / "pre-commit").write_bytes(b"#!/bin/sh\nexec missing-runtime-quietseat\n")
        with self.assertRaises(ValueError):
            hooks.audit(self.repo)
        self.git("commit", "-am", "chore(repo): 改写规则", deny=True)

    def test_trusted_policy_and_history(self):
        import git_adapter
        old = self.git("rev-parse", "HEAD").decode()
        (self.repo / hooks.CONFIG).write_bytes(b"{}")
        self.git("add", hooks.CONFIG)
        rules = git_adapter.baseline(self.repo, old)
        self.assertTrue(rules["chinese"])
        with self.assertRaisesRegex(ValueError, "CONFIG"):
            git_adapter.inspect_index(self.repo, rules, "G05")
        self.git("restore", "--staged", "--", hooks.CONFIG)
        self.git("mv", "base", "新文件")
        git_adapter.inspect_index(self.repo, rules, "G05")
        self.git("mv", "新文件", "文件二")
        (self.repo / "文件二").unlink()
        self.git("add", "-u", "--", "文件二")
        git_adapter.inspect_index(self.repo, rules, "G05")
        archive = self.repo / "docs/tasks/archive/G04/plan.md"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"tampered\n")
        self.git("add", "docs")
        with self.assertRaisesRegex(ValueError, "SCOPE"):
            git_adapter.inspect_index(self.repo, rules, "G05")

    def test_native_merge_push_and_old_checkout(self):
        previous = self.git("rev-parse", "HEAD")
        self.git("switch", "-c", "feat/g05-test")
        (self.repo / "base").write_bytes(b"changed\n")
        self.git("commit", "-am", "feat(repo): 候选")
        self.git("switch", "develop")
        hooks.install(self.repo)
        self.git("merge", "--no-ff", "--no-edit", "feat/g05-test", deny=True)
        self.assertEqual(previous, self.git("rev-parse", "HEAD"))
        self.git("push", "origin", ":refs/heads/develop", deny=True)
        self.git("push", "origin", "HEAD:refs/heads/main", "HEAD:refs/heads/other", deny=True)
        self.assertIn(previous, self.git("ls-remote", "origin", "refs/heads/develop"))
        self.assertFalse(self.git("ls-remote", "origin", "refs/heads/main", "refs/heads/other"))
        other = self.base / "linked"
        self.git("worktree", "add", "--detach", str(other), "HEAD")
        (other / hooks.CONFIG).unlink()
        self.git("-C", str(other), "commit", "-am", "docs(repo): 删除配置", deny=True)
        self.assertEqual(previous, self.git("-C", str(other), "rev-parse", "HEAD"))

    def test_policy_asset_scope(self):
        import delivery
        for rel in (".githooks/other", "config/unrelated.json"):
            extra = self.repo / rel
            extra.write_bytes(b"extra\n")
            with self.assertRaisesRegex(ValueError, "治理范围"):
                delivery.preflight(self.repo, "G05")
            extra.unlink()
        (self.repo / hooks.CONFIG).write_bytes(b"{}\n")
        with self.assertRaisesRegex(ValueError, "治理范围"):
            delivery.preflight(self.repo, "G06")
        self.assertEqual(delivery.preflight(self.repo, "G05"), 1)
