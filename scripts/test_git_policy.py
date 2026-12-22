import json
from pathlib import Path
import unittest

import git_policy as policy


class Policy(unittest.TestCase):
    def setUp(self):
        self.rules = policy.parse((Path(__file__).resolve().parents[1] / "config/git-policy.json").read_bytes())

    def test_message(self):
        check = lambda s: policy.message(self.rules, s, "G05")
        check("feat(repo): 新增检查\n\nTask: G05")
        check("fix(api)!: 调整接口\n\nBREAKING CHANGE: 迁移接口\nTask: G05")
        for s in ("fix(api): english", "fix(api)!: 改动", "test(unknown): 测试",
                  "feat(repo): " + "标" * 61, "docs(repo): 标题\nTask: G06"):
            with self.assertRaisesRegex(ValueError, "MSG"):
                check(s + "\n\nTask: G05")

    def test_portable(self):
        alt = dict(self.rules, scopes=["lib"], chinese=False, trailer=False)
        policy.message(policy.parse(json.dumps(alt)), "feat(lib): add check", None)
        for value in ({}, dict(alt, chinese=1), dict(alt, scopes=[]), dict(alt, skip=True)):
            with self.assertRaisesRegex(ValueError, "CONFIG"):
                policy.parse(json.dumps(value))

    def test_blob(self):
        for raw in (b"x\r\n", b"\xef\xbb\xbftext", b"<<<<<<< branch\n", b"a\x00b", b"a \n"):
            with self.assertRaisesRegex(ValueError, "FILE"):
                policy.blob(self.rules, "file.txt", "100644", raw)
        for mode in ("120000", "160000", "100755"):
            with self.assertRaises(ValueError):
                policy.blob(self.rules, ".env.prod", mode, b"hello")
        policy.blob(self.rules, "中文 文件", "100644", b"hello\n")

    def test_refs(self):
        sha = "1" * 40
        row = f"HEAD {sha} refs/heads/topic {'0'*40}"
        policy.updates([row], "topic", sha, "0"*40)
        for rows in ([], [row, row], [row.replace("topic", "main")], [row.replace(sha, "0"*40)]):
            with self.assertRaisesRegex(ValueError, "PUSH"):
                policy.updates(rows, "topic", sha, "0"*40)

    def test_branch_and_mode(self):
        policy.branch(self.rules, "feat/g05-rules", "G05")
        for name in ("main", "develop", "feat/g05-", "feat/m0.1-wrong"):
            with self.assertRaisesRegex(ValueError, "BRANCH"):
                policy.branch(self.rules, name, "G05")
        for mode in ("120000", "160000"):
            with self.assertRaisesRegex(ValueError, "FILE"):
                policy.blob(self.rules, "plain", mode, b"x")

    def test_empty_second_suite(self):
        from delivery import checked_count
        with self.assertRaises(ValueError):
            checked_count("G05", "unit", b"Ran 9 tests in 1s\nRan 0 tests in 0s\n")
