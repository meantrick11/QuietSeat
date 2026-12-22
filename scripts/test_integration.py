"""Git 规范必须在执行变更前失败。"""
import unittest

import archive_store
import integration


class Gates(unittest.TestCase):
    def test_message(self):
        archive_store.message("feat(tooling): 新增检查\n\nTask: G04", "G04")
        for title in ("feat: 变更", "feat(repo): change", "bad(repo): 新增", "feat(repo)!: 破坏性变更"):
            with self.assertRaises(ValueError):
                archive_store.message(title + "\n\nTask: G04", "G04")
        with self.assertRaises(ValueError):
            archive_store.message("feat(repo): 新增\n\nTask: G03", "G04")

    def test_authority(self):
        for reason in ("", "不同意 G04 合入 develop", "批准 G03 合入 develop", "批准 G04 推送 develop"):
            with self.assertRaises(ValueError):
                integration.authorize("G04", "apply", reason)

    def test_block_sensitive(self):
        for name in ("backend/.env.local", ".venv/bin/python", "frontend/node_modules/a", "server.pem"):
            with self.assertRaises(ValueError):
                integration.safe_path(name)

    def test_legacy_pin(self):
        self.assertEqual(archive_store.legacy_anchor("M0.1", "deb8bcd33ecc5f7869b7a08acb9021401a1c1b89"),
                         "deb8bcd33ecc5f7869b7a08acb9021401a1c1b89")
        self.assertIsNone(archive_store.legacy_anchor("M0.1", "a" * 40))
        self.assertIsNone(archive_store.legacy_anchor("G04", archive_store.BASELINE))
