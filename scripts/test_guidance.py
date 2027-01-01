"""通过真实计划解析和摘要检查专项建议，不写任务状态。"""
from copy import deepcopy
import unittest

from test_plan_summary import example
import plan_adapter
import plan_summary


def describe(goal, state="PLAN_REVIEW", schema=2, extra=""):
    text = example().replace("## 建设目标\n", "## 建设目标\n" + goal)
    text = text.replace("## 文件与权限\n", "## 文件与权限\n" + extra)
    parsed = plan_adapter.contract(text, {"static"}, schema)
    before = deepcopy(parsed)
    rows = plan_summary.describe(text, parsed, ["static"], "", "", state)
    if before != parsed:
        raise AssertionError('摘要修改了计划契约')
    return [line for line in rows if line.startswith("专项建议")]


class GuidanceTests(unittest.TestCase):
    def test_scenarios(self):
        for goal, key in [
            ("编写 v_daily_room_stats 统计视图", "统计口径"),
            ("核对预约提交回执丢失", "写入归属"),
            ("并发修改座位", "并发竞争"),
            ("清理测试夹具", "清理边界"),
            ("筛选座位与余座", "跨源一致"),
            ("移动端弹窗", "视口遮挡"),
            ("重建数据库视图并更新 init.sql", "初始化兼容"),
        ]:
            with self.subTest(goal=goal):
                self.assertIn(key, " ".join(describe(goal)))

    def test_noise_and_exclusions(self):
        self.assertEqual(describe("修复文档链接", extra="禁止清理测试夹具、并发修改和统计视图"), [])
        self.assertEqual(describe("修正接口字段拼写"), [])

    def test_limited_and_unique(self):
        hints = describe("清理夹具，清理夹具，核对回执丢失，验证移动端弹窗")
        self.assertEqual(len(hints), 2)
        self.assertIn("清理边界", hints[0])
        self.assertIn("写入归属", hints[1])
        self.assertIn("视口遮挡", hints[1])
        self.assertIn("docs/risk-guidance.md", hints[1])

    def test_state_and_legacy(self):
        goal = "统计视图"
        self.assertTrue(describe(goal, "ACCEPTANCE"))
        self.assertEqual(describe(goal, "IN_PROGRESS"), [])
        self.assertEqual(describe(goal, schema=1), [])

    def test_custom_policy(self):
        from guidance import Card, match
        cards = (Card("示例", (("Index", "索引"), ("迁移",)), "对照旧环境"),)
        self.assertFalse(match("索引", cards))
        self.assertEqual(match("INDEX 迁移 索引", cards), list(cards))
        self.assertEqual(match("迁移", ()), [])

    def test_focus_before_incidental_steps(self):
        text = example().replace("## 建设目标\n", "## 建设目标\n统计视图")
        text = text.replace("1. 测试说明", "1. 并发查询后清理夹具")
        parsed = plan_adapter.contract(text, {"static"}, 2)
        rows = plan_summary.describe(text, parsed, ["static"], "", "")
        hints = [line for line in rows if line.startswith("专项建议")]
        self.assertIn("统计口径", hints[0])
        self.assertIn("清理边界", hints[1])
        self.assertEqual(rows[-1], "待决策事项  测试说明")

    def test_explicit_exclusion(self):
        self.assertFalse(describe("修订说明，不涉及触发器，不做并发测试。"))

    def test_catalog_has_evidence_guide(self):
        from pathlib import Path
        from plan_guidance import CARDS
        names = [card.name for card in CARDS]
        self.assertEqual(len(names), len(set(names)))
        guide = (Path(__file__).resolve().parents[1] / "docs/risk-guidance.md").read_text(encoding="utf8")
        for name in names:
            self.assertIn("| " + name + " |", guide)
