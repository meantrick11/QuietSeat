"""QuietSeat 的计划策略边界。"""
import re
from plan_rules import Policy, inspect_plan
from plan_decisions import DecisionPolicy, inspect_decisions

POLICY = Policy("顺序步骤", "验收矩阵",
                ("testing", "run", "collect", "preflight", "verify", "review", "accept",
                 "commit", "push", "integrate", "archive", "acceptance"), "task.py")


SCHEMA = 2
LEGACY_HEADINGS = ("目标与排除项", "基线与依赖", "文件与权限", POLICY.steps, POLICY.matrix, "停止条件")
DECISIONS = DecisionPolicy(
    ("建设背景", "建设目标", "预期成果", "实施方案", "验收标准", "风险与应对措施", "待决策事项",
     "基线与依赖", "文件与权限", POLICY.steps, POLICY.matrix, "停止条件"),
    "建设目标", "预期成果", "实施方案", ("影响", "兼容", "涉及", "范围"),
)


def contract(text, required, schema=1):
    if type(schema) is not int or schema not in (1, SCHEMA):
        raise ValueError("不支持的计划版本")
    result = inspect_plan(text, required, POLICY)
    if schema == SCHEMA:
        result.sections = inspect_decisions(text, DECISIONS, result)
    if result.errors:
        raise ValueError(" / ".join(map(str, result.errors)))
    return result


def seed(text, required):
    rows = [f"| AC{i:02} | 待填写 | {kind} |" for i, kind in enumerate(sorted(required), 1)]
    return text.replace("{checks}", "\n".join(rows))


def has_matrix(text):
    return "| 编号 | 判据 | 验证 |" in text


def review_refs(parsed, review):
    for key, refs in parsed.criteria.items():
        if POLICY.manual in refs and not re.search(rf"(?m)^- {key}[：:][ \t]*\S", review):
            raise ValueError(f"review.md 缺少人工复核依据 - {key}：说明")
