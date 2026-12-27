"""纯计划校验。输入为文本、必检集合与策略，不读取 Git 或任务目录。"""
from dataclasses import dataclass, field
import re


@dataclass(frozen=True)
class Policy:
    steps: str
    matrix: str
    phases: tuple
    command: str
    manual: str = "人工复核"


@dataclass(frozen=True)
class Issue:
    code: str
    line: int
    step: str
    advice: str

    def __str__(self):
        return f"{self.code} L{self.line} {self.step} {self.advice}"


@dataclass
class Contract:
    steps: list = field(default_factory=list)
    criteria: dict = field(default_factory=dict)
    sections: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def sections(text):
    current = None
    for number, raw in enumerate(text.splitlines(), 1):
        if raw.startswith("## "):
            current = raw[3:].strip()
        elif raw.strip():
            yield current, number, raw.strip()


def phase_conflict(body, policy):
    phases = "(?:" + "|".join(map(re.escape, policy.phases)) + r")(?![a-z0-9_-])"
    command = re.escape(policy.command) + r"\s+" + phases
    action = r"(?:执行|运行|调用|进入|切换到|发起)\s*" + phases
    mentioned = False
    for clause in re.split(r"[，。；;！\n]", body.replace(chr(96), "")):
        for match in re.finditer(command + "|" + action, clause, re.I):
            prefix = clause[:match.start()]
            if not re.search(r"(?:禁止|不得|无需|不允许|不要|不|避免)(?:提前|直接|自行)?"
                             r"(?:运行|执行|调用)?\s*(?:python\s+)?(?:scripts/)?$", prefix):
                return "error"
        if re.search(r"(?<![a-z0-9_-])" + phases, clause, re.I):
            mentioned = True
    return "review" if mentioned else None


def inspect_plan(text, required, policy, legacy=False):
    result = Contract()
    covered = set()
    matrix_line = 1
    for section, line, row in sections(text):
        if section == policy.steps:
            step = f"S{len(result.steps)+1:02}"
            match = re.fullmatch(r"(\d+)\.\s+(.+)", row)
            if not match or int(match[1]) != len(result.steps)+1:
                result.errors.append(Issue("P101", line, step, "每行一项，编号须从 1 连续递增"))
                continue
            body = match[2]
            if body.startswith("[依赖"):
                dep = re.fullmatch(r"\[依赖[:：]([^\]]+)\]\s+(.+)", body)
                # 严格顺序执行，边只能指向已定义的前序步骤，天然排除环。
                if not dep or any(x.strip() not in result.steps for x in re.split("[,、]", dep[1])):
                    result.errors.append(Issue("P103", line, step, "依赖仅允许引用已定义前序步骤"))
                if dep:
                    body = dep[2]
            result.steps.append(step)
            conflict = phase_conflict(body, policy)
            if conflict == "error":
                result.errors.append(Issue("P102", line, step, "将生命周期操作移至停止条件"))
            elif conflict or len(body) > 180:
                result.warnings.append(Issue("W101", line, step, "复核阶段用语或精简步骤"))
        if section != policy.matrix or legacy:
            continue
        matrix_line = line
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        if cells == ["编号", "判据", "验证"] or all(re.fullmatch(":?-+:?", c) for c in cells):
            continue
        if len(cells) != 3 or not re.fullmatch(r"AC[0-9]+", cells[0]) or not cells[1]:
            result.errors.append(Issue("P201", line, "", "使用三列：AC编号、判据、验证"))
            continue
        key, criterion, sources = cells
        refs = {x.strip() for x in re.split("[、,，]", sources)}
        if key in result.criteria or refs - set(required) - {policy.manual}:
            result.errors.append(Issue("P202", line, key, "核对重复编号或未登记的验证类别"))
            continue
        result.criteria[key] = refs
        covered.update(refs)
        if criterion in {"通过", "正常", "无问题", "全部正常"}:
            result.warnings.append(Issue("W201", line, key, "请明确可观察判据"))
    if not result.steps:
        result.errors.append(Issue("P101", 1, "", "缺少实施步骤"))
    if not legacy:
        missing = set(required) - covered
        if missing or not result.criteria:
            result.errors.append(Issue("P203", matrix_line, "", "补齐必测映射 " + ",".join(sorted(missing))))
    return result
