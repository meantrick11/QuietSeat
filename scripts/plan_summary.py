"""只读摘要。调用方负责验证证据；未验证的记录不能解释为覆盖。"""
import re

import plan_guidance


def section(text, name):
    match = re.search(r"(?ms)^## " + re.escape(name) + r"\n(.*?)(?=^## |\Z)", text)
    return " ".join(match[1].split()) if match else ""


def describe(plan, parsed, required, execution, review, state="PLAN_REVIEW"):
    fields = parsed.sections
    done = re.findall(r"(?m)^- \[x\] (S\d+) (\S.*)", execution)
    goal = fields.get("建设目标") or section(plan, "目标与排除项").split("。")[0]
    rows = ["建设目标  " + (goal or "待核对原计划")]
    if state == "PLAN_REVIEW":
        for key in ("建设背景", "预期成果", "实施方案", "验收标准"):
            if key in fields:
                # 首段短述用于审核，详细设计和附图仍保存在原计划。
                lead = section_lead(fields[key])
                rows.append(f"{key}  {lead}")
    elif fields:
        rows.append("预期成果  " + section_lead(fields["预期成果"]))
    if state == "IN_PROGRESS" and done:
        rows.append("最近记录  " + " ".join(done[-1]))
    if state in {"PASS", "ACCEPTANCE"}:
        rows.append("实际成果与证据见本轮 report.md，目标达成情况需人工核对")
    rows.append(f"步骤记录 {len(done)}/{len(parsed.steps)} · 验收 {len(parsed.criteria)} · 必测 "
                + "/".join(sorted(required)))
    if [step for step, _ in done] != parsed.steps[:len(done)]:
        rows.append("步骤记录顺序异常")
    permission = fields.get("文件与权限") or section(plan, "文件与权限")
    rows.append("文件与权限  " + permission if permission else "权限待核实")
    if fields:
        rows.append("风险与应对措施  " + fields["风险与应对措施"])
    for line in (plan + "\n" + review).splitlines():
        if line.strip().startswith(("风险：", "阻塞：")):
            rows.append(line.strip())
    rows.extend(map(str, parsed.warnings))
    rows.extend(plan_guidance.hints(fields, state))
    if state == "PLAN_REVIEW" and fields:
        rows.append("待决策事项  " + fields["待决策事项"])
    return rows


def section_lead(body):
    first, *more = re.split(r"\n\s*\n", body, maxsplit=1)
    return " ".join(first.split()) + ("（详见计划）" if more else "")


def evidence_rows(results, required, verified, parsed):
    pending = [k for k in required if results[k]["result"] != "PASS"]
    total = len(required)
    if not verified or pending:
        rows = [f"本轮未核验 · 记录 {total-len(pending)}/{total}，不计覆盖"]
        if pending:
            rows.append("未通过或待测 " + ", ".join(pending))
        return rows
    rows = [f"本轮证据复核 {total}/{total}"]
    if parsed:
        rows.append(f"判据关联 {len(parsed.criteria)} 项，语义需审查")
    return rows
