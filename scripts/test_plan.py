"""真实反例只读，业务策略通过参数传入。"""
from pathlib import Path
import unittest

import plan_rules as rules
from plan_adapter import POLICY

ROOT = Path(__file__).resolve().parents[1]


def sample(steps, matrix="| AC01 | 返回 200 | smoke |"):
    return f"## 顺序步骤\n{steps}\n## 验收矩阵\n{matrix}\n## 停止条件\n执行 task.py testing"


def analyze(steps, matrix=None):
    text = sample(steps) if matrix is None else sample(steps, matrix)
    return rules.inspect_plan(text, {"smoke"}, POLICY)


class Contracts(unittest.TestCase):
    def test_summary_risk_and_evidence(self):
        from plan_summary import describe, evidence_rows
        text = sample("1. 核对")
        parsed = analyze("1. 核对")
        risk = "风险：" + "待核对" * 110
        self.assertIn(risk, describe(text, parsed, ["smoke"], "", risk))
        records = {"smoke": {"result": "PASS"}}
        self.assertIn("未核验", evidence_rows(records, ["smoke"], False, parsed)[0])
        self.assertIn("判据关联 1", evidence_rows(records, ["smoke"], True, parsed)[1])

    def test_specialist_count(self):
        from delivery import checked_count
        group = b"Ran 1 test in 0.1s\n"
        checked_count("G06", "unit", group * 2)
        for bad in (group, group + b"Ran 0 tests in 0s\n"):
            with self.assertRaises(ValueError):
                checked_count("G06", "unit", bad)

    def test_manual_reference(self):
        from plan_adapter import review_refs
        parsed = analyze("1. 核验", "| AC01 | 状态码 | smoke、人工复核 |")
        with self.assertRaises(ValueError):
            review_refs(parsed, "- AC010：另一个判据")
        with self.assertRaises(ValueError):
            review_refs(parsed, "- AC01：\n- AC02：另一个判据")
        review_refs(parsed, "- AC01：已核对状态码断言")
    def test_history(self):
        folder = ROOT / "docs/tasks/archive/M0.2"
        for file, expected in [("plan-v02.md", ["S04", "S05"]), ("plan.md", [])]:
            result = rules.inspect_plan((folder / file).read_text(encoding="utf8"), set(), POLICY,
                                        legacy=True)
            self.assertEqual([d.step for d in result.errors], expected)
            self.assertTrue(all(d.line > 0 and d.code == "P102" for d in result.errors))

    def test_phase(self):
        for text in ("执行 task.py accept G06", "进入 TESTING", "运行 python scripts/task.py verify G06"):
            self.assertTrue(analyze("1. " + text).errors)
        for text in ("禁止执行 task.py testing", "局部执行 pytest", "修改 testing 模块", "审阅计划"):
            self.assertFalse(analyze("1. " + text).errors)
        self.assertTrue(analyze("1. 检查 testing 是否可用").warnings)

    def test_dependencies(self):
        for deps in ("S01", "S02", "S99", "bad"):
            self.assertTrue(analyze(f"1. [依赖:{deps}] 检查\n2. [依赖:S01] 复核").errors)
        self.assertFalse(analyze("1. 检查\n2. [依赖:S01] 复核").errors)

    def test_coverage(self):
        for bad in ("", "| AC01 | 看 | unknown |", "| AC01 | 看 | 人工复核 |",
                    "| AC01 | 看 | smoke |\n| AC01 | 看 | smoke |"):
            self.assertTrue(analyze("1. 核对", bad).errors)
        self.assertFalse(analyze("1. 核对").errors)

    def test_policy(self):
        other = rules.Policy("执行", "验证", ("publish",), "engine")
        text = sample("1. engine publish").replace("顺序步骤", "执行").replace("验收矩阵", "验证")
        self.assertTrue(rules.inspect_plan(text, {"smoke"}, other).errors)
        self.assertFalse(rules.inspect_plan(text.replace("publish", "test"), {"smoke"}, other).errors)
