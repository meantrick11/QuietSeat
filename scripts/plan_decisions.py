"""无 I/O 的决策说明检查。章节与提示词由调用方提供。"""
from dataclasses import dataclass
import re

from plan_rules import Issue


@dataclass(frozen=True)
class DecisionPolicy:
    headings: tuple[str, ...]
    goal: str
    outcomes: str
    design: str
    impact_terms: tuple[str, ...]
    goal_limit: int = 80


def inspect_decisions(text, policy, result):
    numbers = {}
    blocks = {}
    current = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if re.search(r"待填写|\{checks\}|^- \[ \]|^(?:TODO|TBD|待补充)$", line, re.I):
            result.errors.append(Issue("P403", n, "", "替换未填写内容"))
        if raw.startswith("## "):
            current = line[3:].strip()
            if current in numbers or current not in policy.headings or current.endswith(("?", "？")):
                result.errors.append(Issue("P404", n, "", "使用唯一的陈述式章节标题"))
            numbers[current] = n
            blocks[current] = []
        elif current and line != "---":
            blocks[current].append(line)

    last = 0
    for name in policy.headings:
        n = numbers.get(name, 1)
        content = blocks.get(name, [])
        if not any(content):
            code = {policy.goal: "P401", policy.outcomes: "P402"}.get(name, "P404")
            result.errors.append(Issue(code, n, "", f"补齐{name}"))
        elif n < last:
            result.errors.append(Issue("P404", n, "", f"按模板顺序放置{name}"))
        last = max(last, n)

    def warn(code, name, advice):
        result.warnings.append(Issue(code, numbers.get(name, 1), "", advice))

    goal = " ".join(blocks.get(policy.goal, [])).strip()
    if goal and (not re.search(r"[^\W_]", goal) or goal in {"无", "暂无", "无目标"}):
        result.errors.append(Issue("P405", numbers[policy.goal], "", "写明有效的建设目标"))
    if len(goal) > policy.goal_limit:
        warn("W401", policy.goal, "精简目标，细节移入方案")
    command = re.compile(r"^[-* >\x60]*(?:python3?|git|npm|psql|node)\s", re.I)
    if command.match(goal) or re.match(r"^(?:[A-Za-z]:[\\/]|[\w.-]+/|/)", goal):
        warn("W402", policy.goal, "优先描述能力变化")
    front = policy.headings[:policy.headings.index(policy.design)+1]
    if sum(bool(command.match(row)) for key in front for row in blocks.get(key, [])) >= 3:
        warn("W403", policy.design, "命令细节移到执行记录")
    design = " ".join(blocks.get(policy.design, []))
    if not any(term in design for term in policy.impact_terms):
        warn("W404", policy.design, "复核方案是否说明影响范围")
    return {key: "\n".join(rows).strip() for key, rows in blocks.items()}
