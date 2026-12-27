"""目标表达和只读摘要回归，使用实际创建模板。"""
from pathlib import Path
import json
import unittest

import plan_adapter as adapter
import plan_summary as summary
from plan_rules import inspect_plan, Policy

ROOT = Path(__file__).resolve().parents[1]
GOAL = "让负责人能从计划首屏看清当前缺口、建设目标、可观察的预期成果、验收依据以及需要本人决定的具体事项。"


def example():
    template = (ROOT / "docs/tasks/templates/plan.md").read_text(encoding="utf8")
    return adapter.seed(template, {"static"}).replace("待填写", "测试说明").replace(
        "## 建设目标\n测试说明", "## 建设目标\n" + GOAL)


class DecisionTests(unittest.TestCase):
    def test_business_example(self):
        text = adapter.seed((ROOT / "docs/tasks/templates/plan.md").read_text(encoding="utf8"), {"static"})
        values = [
            "房间与座位分散，核对需要手工统计。", "让演示人员在一张表中发现缺少座位的房间。",
            "每间房一行，空房显示零。", "只读聚合，影响范围限样例查询。", "空房和正常房计数与样本一致。",
            "内连接会漏空房，使用左连接。", "批准核验范围。", "使用固定样本。",
            "只读样本，不写库。", "核对分组与空房样例。", "查询脚本引用有效", "输出证据后等候审核。"]
        self.assertEqual(text.count("待填写"), len(values))
        for value in values:
            text = text.replace("待填写", value, 1)
        parsed = adapter.contract(text, {"static"}, 2)
        self.assertFalse(parsed.warnings)
        rows = summary.describe(text, parsed, ["static"], "", "")
        self.assertIn(values[1], rows[0])
        self.assertIn(values[6], rows[-1])
        self.assertLess(len("\n".join(rows)), 300)

    def test_new_structure(self):
        text = example()
        self.assertLess(text.index("## 建设目标"), text.index("## 文件与权限"))
        self.assertEqual(adapter.contract(text, {"static"}, 2).steps, ["S01"])

    def test_rejections(self):
        for old, new, code in [
            ("## 建设目标", "## 目的", "P401"),
            ("## 预期成果", "## 结果", "P402"),
            ("## 预期成果\n测试说明", "## 预期成果\n", "P402"),
            ("测试说明", "待填写", "P403"),
            ("## 建设背景", "## 建设背景\n正文\n## 建设背景", "P404"),
            ("## 实施方案", "## 如何实施？", "P404"),
            ("## 待决策事项\n测试说明", "## 待决策事项", "P404"),
            (GOAL, "……", "P405"),
            (GOAL, "暂无", "P405"),
            ("## 建设背景", "## 额外章节\n说明\n## 建设背景", "P404"),
        ]:
            with self.subTest(code=code, new=new):
                with self.assertRaisesRegex(ValueError, code):
                    adapter.contract(example().replace(old, new), {"static"}, 2)

    def test_warnings(self):
        text = example().replace(GOAL, "scripts/sample.py " + "说明" * 60)
        text = text.replace("## 实施方案\n测试说明", "## 实施方案\npython a\ngit status\nnpm test")
        codes = {w.code for w in adapter.contract(text, {"static"}, 2).warnings}
        self.assertTrue({"W401", "W402", "W403", "W404"} <= codes)

    def test_complete_decision(self):
        permission = "仅可写测试库" * 15 + "禁止外发"
        risk = "不可恢复" * 20
        text = example().replace("## 文件与权限\n测试说明", "## 文件与权限\n" + permission)
        text = text.replace("## 风险与应对措施\n测试说明", "## 风险与应对措施\n" + risk)
        parsed = adapter.contract(text, {"static"}, 2)
        rows = summary.describe(text, parsed, ["static"], "", "阻塞：外部依赖", "PLAN_REVIEW")
        self.assertIn(GOAL, rows[0])
        for s in [permission, risk, "阻塞：外部依赖", "预期成果", "待决策事项", "验收标准"]:
            self.assertIn(s, "\n".join(rows))
        self.assertNotIn("---", "\n".join(rows))
        active = summary.describe(text, parsed, ["static"], "- [x] S01 已核对", "", "IN_PROGRESS")
        self.assertIn("已核对", "\n".join(active))
        self.assertNotIn("待决策事项", "\n".join(active))

    def test_failures_not_accepted(self):
        raw = {"static": {"result": "FAIL"}, "unit": {"result": "NOT_RUN"}}
        rows = "\n".join(summary.evidence_rows(raw, list(raw), False, None))
        self.assertIn("static", rows)
        self.assertIn("unit", rows)
        self.assertNotIn("已通过", rows)

    def test_detailed_design_and_evidence_boundary(self):
        text = example().replace("## 实施方案\n测试说明", "## 实施方案\n影响仅限测试。\n\n详细命令")
        parsed = adapter.contract(text, {"static"}, 2)
        rows = " ".join(summary.describe(text, parsed, ["static"], "", "风险：需复查"))
        self.assertIn("影响仅限测试。", rows)
        self.assertNotIn("详细命令", rows)
        self.assertIn("风险：需复查", rows)
        raw = {"static": {"result": "FAIL"}}
        self.assertIn("未核验", summary.evidence_rows(raw, ["static"], True, parsed)[0])

    def test_old_plans(self):
        checked = 0
        for folder in (ROOT / "docs/tasks/archive").iterdir():
            if not (folder / "task.json").exists():
                continue
            data = json.loads((folder / "task.json").read_text(encoding="utf8"))
            text = (folder / "plan.md").read_text(encoding="utf8")
            if data.get("plan_schema") == 1:
                parsed = adapter.contract(text, data["required"], 1)
                self.assertEqual(parsed.steps, data["steps"])
                checked += 1
        self.assertGreater(checked, 0)

    def test_policy_without_project_sections(self):
        policy = Policy("Steps", "Checks", (), "workflow")
        parsed = inspect_plan("## Steps\n1. Build\n## Checks\n| AC01 | Output exists | smoke |", {"smoke"}, policy)
        self.assertFalse(parsed.errors)
