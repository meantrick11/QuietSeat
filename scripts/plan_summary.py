"""只读摘要。调用方负责验证证据；未验证的记录不能解释为覆盖。"""
import re


def section(text, name):
    match = re.search(r"(?ms)^## " + re.escape(name) + r"\n(.*?)(?=^## |\Z)", text)
    return " ".join(match[1].split()) if match else ""


def describe(plan, parsed, required, execution, review):
    goal = section(plan, "目标与排除项").split("。")[0]
    permission = section(plan, "文件与权限")
    done = re.findall(r"(?m)^- \[x\] (S\d+) \S", execution)
    rows = [goal[:42] + ("…见计划" if len(goal) > 42 else ""),
            f"步骤记录 {len(done)}/{len(parsed.steps)} · 验收 {len(parsed.criteria)} · 必测 "
            + "/".join(sorted(required))]
    if done != parsed.steps[:len(done)]:
        rows.append("步骤记录顺序异常")
    if not permission:
        rows.append("权限待核实")
    elif len(permission) > 65:
        rows.append("声明：" + permission[:46] + "…须核对完整权限")
    else:
        rows.append("声明：" + permission)
    for line in (plan + "\n" + review).splitlines():
        if line.strip().startswith(("风险：", "阻塞：")):
            rows.append(line.strip())
    if parsed.warnings:
        rows.extend(map(str, parsed.warnings))
    return rows


def evidence_rows(results, required, verified, parsed):
    pending = [k for k in required if results[k]["result"] != "PASS"]
    total = len(required)
    if not verified:
        rows = [f"本轮未核验 · 记录 {total-len(pending)}/{total}，不计覆盖"]
        if pending:
            rows.append("未通过或待测 " + ", ".join(pending))
        return rows
    rows = [f"本轮证据复核 {total}/{total}"]
    if parsed:
        rows.append(f"判据关联 {len(parsed.criteria)} 项，语义需审查")
    return rows
