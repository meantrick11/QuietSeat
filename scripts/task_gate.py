"""只读核对任务计划与证据结构，不批准任务，也不验证人类身份。"""

import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ROADMAP = DOCS / "superpowers/plans/2026-12-21-quietseat.md"
STATES = {"待批准", "执行中", "阻塞", "待用户验收", "已验收"}


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def field(body, name):
    matches = re.findall(rf"^{name}：(.+)$", body, re.M)
    require(len(matches) == 1 and matches[0].strip(), f"字段异常 {name}")
    return matches[0].strip()


def validate_sections(body, kind):
    template = (DOCS / kind / "TEMPLATE.md").read_text(encoding="utf-8")
    for title in re.findall(r"^## (.+)$", template, re.M):
        parts = body.split(f"## {title}\n")
        require(len(parts) == 2, f"缺少或重复章节 {title}")
        content = parts[1].split("\n## ")[0].strip()
        require(content and not re.search(r"<[^>\n]+>", content), f"章节未填写 {title}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "plan", "work", "review"])
    parser.add_argument("task", nargs="?")
    args = parser.parse_args()
    items = {task: mark for mark, task in re.findall(
        r"^- \[([ x])\] (M\d+\.\d+) ", ROADMAP.read_text(encoding="utf-8"), re.M
    )}
    active = {}
    closed = set()
    for path in sorted((DOCS / "tasks").glob("*.md")):
        if path.stem == "TEMPLATE":
            continue
        task = path.stem
        require(task in items or re.fullmatch(r"G\d+", task), f"未知任务 {task}")
        body = path.read_text(encoding="utf-8")
        require(body.startswith(f"# {task} "), f"标题编号不符 {task}")
        state = field(body, "状态")
        require(state in STATES, f"状态异常 {task}")
        if state == "已验收":
            require(field(body, "用户验收") != "无", f"缺少用户验收 {task}")
            require(items.get(task, "x") == "x", f"路线图未同步 {task}")
            closed.add(task)
        else:
            active[task] = (state, body)
    require(len(active) <= 1, f"多个活动任务 {list(active)}")
    for task, mark in items.items():
        require(mark != "x" or task in closed, f"缺少已验收的任务记录 {task}")
    if args.action == "status":
        print({task: data[0] for task, data in active.items()} or "无活动任务")
        return
    require(args.task in active, "请指定唯一活动任务编号")
    state, body = active[args.task]
    validate_sections(body, "tasks")
    expected = {"plan": "待批准", "work": "执行中", "review": "待用户验收"}
    require(state == expected[args.action], f"当前状态不符 {state}")
    require(field(body, "用户验收") == "无", "当前任务不应预填用户验收")
    approved = field(body, "计划批准") != "无"
    require(approved == (args.action != "plan"), "核对计划批准记录")
    if args.action == "review":
        folder = DOCS / "evidence" / args.task
        report = folder / "report.md"
        require(report.is_file(), "缺少 report.md")
        validate_sections(report.read_text(encoding="utf-8"), "evidence")
        require(any(p.is_file() and p != report and p.stat().st_size for p in folder.rglob("*")),
                "缺少原始验收材料")
    print("结构检查通过，仍须核对用户原话和实际证据。")


if __name__ == "__main__":
    main()
