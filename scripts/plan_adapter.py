"""QuietSeat 的计划策略边界。"""
import re
from plan_rules import Policy, inspect_plan

POLICY = Policy("顺序步骤", "验收矩阵",
                ("testing", "run", "collect", "preflight", "verify", "review", "accept",
                 "commit", "push", "integrate", "archive", "acceptance"), "task.py")


def contract(text, required):
    result = inspect_plan(text, required, POLICY)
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
