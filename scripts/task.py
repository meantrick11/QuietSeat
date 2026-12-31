"""QuietSeat 单任务流程。仅使用标准库和 Git，按授权执行交付。"""

import argparse
import delivery
import plan_adapter
import plan_summary
import git_adapter
import git_policy
import archive_store as store
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = "docs/superpowers/plans/2026-12-21-quietseat.md"
ORIGIN = "https://github.com/meantrick11/QuietSeat.git"
BASE = "chore/g01-project-harness"
FLOW = {
    "plan": ("PLANNING", "PLAN_REVIEW"),
    "revise": ("PLAN_REVIEW IN_PROGRESS FAILED REWORK", "PLANNING"),
    "start": ("PLAN_REVIEW", "IN_PROGRESS"),
    "testing": ("IN_PROGRESS", "TESTING"),
    "verify": ("TESTING", "PASS"),
    "fail": ("TESTING PASS", "FAILED"),
    "retry": ("FAILED REWORK", "IN_PROGRESS"),
    "review": ("PASS", "ACCEPTANCE"),
    "reject": ("ACCEPTANCE", "REWORK"),
    "accept": ("ACCEPTANCE", "ACCEPTED"),
    "block": ("PLANNING PLAN_REVIEW IN_PROGRESS TESTING FAILED REWORK", "BLOCKED"),
    "resume": ("BLOCKED", ""),
    "cancel": ("PLANNING PLAN_REVIEW IN_PROGRESS TESTING FAILED PASS ACCEPTANCE REWORK BLOCKED", "CANCELLED"),
}
REASON = {"start", "revise", "fail", "reject", "block", "resume", "cancel", "accept"}
KINDS = {"static", "unit", "integration", "api", "db", "build", "ui", "e2e", "regression"}


class Gate(ValueError):
    """违反任务约束。"""


def check(ok, message):
    if not ok:
        raise Gate(message)


def read(path):
    return path.read_text(encoding="utf8")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data.rstrip() + "\n", encoding="utf8", newline="\n")
    tmp.replace(path)


def save(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=2))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(path):
    raw = path.read_bytes()
    if b"\0" not in raw:
        check(b"\r\n" not in raw, f"请先将文本保存为 LF {path.name}")
    return sha256(raw).hexdigest()


def event(action, state, reason):
    return dict(time=now(), action=action, status=state, reason=reason)


def replay(data):
    state = "BACKLOG"
    previous = None
    rounds = 0
    for entry in data["history"]:
        action = entry["action"]
        if action == "create":
            check(state == "BACKLOG", "重复创建")
            state = "PLANNING"
        else:
            allowed, target = FLOW[action]
            check(state in allowed.split(), f"非法历史 {state} → {action}")
            if action in REASON:
                check(entry["reason"].strip(), "缺少审批或原因")
            if action == "block":
                previous = state
            state = previous if action == "resume" else target
            rounds += action == "testing"
        check(entry["status"] == state, "历史跳转异常")
    check(state == data["status"] and rounds == data["round"], "状态与历史不一致")


class Flow:
    def __init__(self, root):
        self.root = root
        self.tasks = root / "docs/tasks"
        self.templates = self.tasks / "templates"
        self.roadmap = root / ROADMAP

    def git(self, *args):
        p = subprocess.run(["git", *args], cwd=self.root, capture_output=True, timeout=45)
        check(p.returncode == 0, f"Git 检查失败 {args[0]} {p.stderr.decode('utf8', 'replace').strip()}")
        return p.stdout.decode("utf8").strip()

    def remote(self, branch):
        for flags in [[], ["--push"]]:
            check(self.git("remote", "get-url", *flags, "--all", "origin") == ORIGIN,
                  "origin 地址不符")
        ref = "refs/heads/" + branch
        line = self.git("ls-remote", "--exit-code", "origin", ref)
        check(line.endswith("\t" + ref), "远端分支不存在")
        return line.split()[0]

    def receipt(self, name):
        return store.store(self) / "receipts" / (name + ".json")

    def items(self):
        return {key: mark for mark, key in re.findall(
            r"^- \[([ x])\] (M\d+\.\d+) ", read(self.roadmap), re.M)}

    def required(self, name):
        if name.startswith("G"):
            return {"static", "unit", "regression"}
        stage = name.split(".")[0]
        kinds = {"static", "regression"}
        if name == "M0.4" or stage in {"M5", "M6", "M7", "M9"}:
            kinds.update(["ui", "build"])
        if stage in {"M1", "M2", "M3", "M4", "M6", "M7", "M8"} and name not in {"M1.1", "M1.4"}:
            kinds.add("db")
        if stage in {"M3", "M4", "M5", "M6", "M7", "M8"} or name == "M0.4":
            kinds.add("api")
        return kinds

    def validate_text(self, path, headings=None):
        text = read(path)
        check(text.strip() and "待填写" not in text and "- [ ]" not in text, f"未填写 {path.name}")
        for heading in (["## " + h for h in headings] if headings else
                        re.findall("^## .+$", read(self.templates / path.name), re.M)):
            parts = text.split(heading + "\n")
            check(len(parts) == 2 and parts[1].split("\n## ")[0].strip(), f"未填写 {heading}")

    def evidence(self, folder, data):
        path = folder / "evidence" / f"round-{data['round']:02}"
        results = json.loads(read(path / "results.json"))
        self.validate_text(path / "report.md")
        check(set(results) == set(data["required"]), "测试项与计划不一致")
        ignored = self.git("ls-files", "-z", "--others", "--ignored", "--exclude-standard",
                           "--", path.relative_to(self.root).as_posix())
        check(not ignored, "测试轮次中存在被 Git 忽略的证据，请使用 .txt 等可追踪格式")
        for kind, result in results.items():
            check(result["result"] == "PASS" and result["actual"].strip(), f"{kind} 未通过")
            file = (path / result["evidence"]).resolve()
            check(file.is_relative_to(path.resolve()) and file.is_file() and file.stat().st_size
                  and file.name not in {"results.json", "report.md"}, f"{kind} 缺少本轮原始证据")
            if kind == "ui":
                check(file.read_bytes().startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")),
                      "UI 需要真实 PNG/JPEG 截图")

    def round_hash(self, folder, number):
        path = folder / "evidence" / f"round-{number:02}"
        files = {p.relative_to(path).as_posix(): digest(p) for p in path.rglob("*") if p.is_file()}
        return sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()

    def snapshot(self, folder):
        # 相对任务目录取摘要，允许验收后将目录从 active 移到 archive。
        files = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        hashes = {}
        for name in files.split("\0"):
            path = self.root / name
            if not name or not path.is_file():
                continue
            check(not path.is_symlink(), "拒绝符号链接")
            if path.is_relative_to(folder):
                rel = path.relative_to(folder).as_posix()
                if rel not in {"task.json", "acceptance.md"}:
                    hashes["task/" + rel] = digest(path)
            elif name == ROADMAP:
                normalized = read(path).replace("- [x] M", "- [ ] M")
                hashes[name] = sha256(normalized.encode()).hexdigest()
            else:
                hashes[name] = digest(path)
        return sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()

    def inventory(self, recovering=False):
        records = {}
        active = []
        items = self.items()
        for group in ["active", "archive", "cancelled"]:
            for folder in (self.tasks / group).glob("*"):
                if not folder.is_dir():
                    continue
                name = folder.name
                check(name not in records and (name in items or re.fullmatch(r"G\d+", name)),
                      f"非法或重复编号 {name}")
                data = json.loads(read(folder / "task.json"))
                check(data["id"] == name, "目录编号不一致")
                replay(data)
                check(self.required(name) <= set(data["required"]) <= KINDS, "测试矩阵不符合要求")
                for entry in data["history"]:
                    if "sealed" in entry:
                        check(self.round_hash(folder, entry["number"]) == entry["sealed"],
                              "历史轮次已被改写")
                state = data["status"]
                expected = {"ACCEPTED": "archive", "CANCELLED": "cancelled"}.get(state, "active")
                check(expected == group, f"{name} 状态与目录不符")
                if group == "active":
                    active.append(name)
                if group == "archive":
                    self.evidence(folder, data)
                    receipt = self.receipt(name)
                    if receipt.exists() and not recovering:
                        store.cache_valid(self, data, receipt)
                        state = "ARCHIVED"
                    elif name in store.HISTORY and data.get("protocol") is None and name != "M0.1":
                        store.derive(self, data, "refs/remotes/origin/develop")
                        state = "ARCHIVED"
                    else:
                        active.append(name)
                        head = self.git("rev-parse", "HEAD")
                        if head != data["base"] and self.git("ls-tree", "HEAD", "--", folder.relative_to(self.root).as_posix()):
                            state = "COMMITTED"
                            refs = self.git("for-each-ref", "--format=%(objectname)",
                                            "refs/remotes/origin/" + data["branch"])
                            if head == refs:
                                state = "PUSHED"
                            elif self.git("branch", "--show-current") == "develop":
                                state = "待恢复"
                                if refs and self.git("show", "-s", "--format=%P", head) == data["base"] + " " + refs:
                                    store.proof(self, data, refs, head)
                                    state = ("PUBLISHED" if head == self.git("rev-parse", "origin/develop")
                                             else "LOCAL_MERGED")
                records[name] = (folder, data, state)
        check(len([n for n in active if records[n][0].parent.name == "active"]) <= 1,
              "存在多个活动任务")
        for name, mark in items.items():
            accepted = name in records and records[name][1]["status"] == "ACCEPTED"
            check((mark == "x") == accepted, f"路线图不一致 {name}")
        for key, (_, item, _) in records.items():
            for dep in item["dependencies"]:
                check(dep == "G01" or (dep in records and records[dep][1]["status"] == "ACCEPTED"),
                      f"{key} 缺少前置验收 {dep}")
        return records, active

    def create(self, name, branch, kinds, records, reason):
        items = list(self.items())
        check(name not in records and (name in items or re.fullmatch(r"G(?!01$)\d+", name)),
              "编号不在路线图或已存在")
        git_policy.branch(git_adapter.baseline(self.root, "HEAD"), branch, name)
        check(set(kinds) <= KINDS, "未知测试类型")
        deps = []
        if name in items:
            check("G02" in records and records["G02"][2] == "ARCHIVED", "G02 尚未归档")
            deps = items[:items.index(name)]
            if name == "M0.4":  # 初始化骨架已有产物，允许先做联调。
                deps = []
            deps.insert(0, "G02")
            check(all(i in records and records[i][2] == "ARCHIVED" for i in deps), "前置任务未归档")
            if name.endswith(".1") and name != "M0.1":
                previous_stage = "M" + str(int(name[1:].split(".")[0]) - 1)
                check(previous_stage in reason and "验收" in reason, "跨阶段须记录上一阶段用户验收原话")
        check(not self.git("status", "--porcelain"), "工作区不干净")
        head = self.git("rev-parse", "HEAD")
        previous = self.git("branch", "--show-current")
        check(previous and self.remote(previous) == head, "前置分支未同步")
        check(not self.git("ls-remote", "--heads", "origin", "refs/heads/" + branch), "远端分支重名")
        self.git("switch", "--no-track", "-c", branch, head)
        self.initialize(name, branch, head, deps, kinds, reason)
        return "PLANNING"

    def initialize(self, name, branch, head, deps, kinds, reason):
        folder = self.tasks / "active" / name
        for file in ["plan.md", "execution.md", "review.md", "acceptance.md", "archive.md"]:
            if not (folder / file).exists():
                text = read(self.templates / file)
                if file == "plan.md":
                    text = plan_adapter.seed(text, self.required(name) | set(kinds))
                write(folder / file, text)
        save(folder / "task.json", dict(id=name, protocol=2, plan_schema=plan_adapter.SCHEMA, status="PLANNING", branch=branch, base=head,
             dependencies=deps, required=sorted(self.required(name) | set(kinds)), round=0,
             history=[event("create", "PLANNING", reason)]))

    def summary(self, records, active, name):
        completed = sum(1 for key in self.items() if key in records and records[key][2] == "ARCHIVED")
        overview = f"业务任务已归档 {completed}/{len(self.items())}"
        if not name and not active:
            return overview + " · 无活动任务"
        name = name or active[0]
        check(name in records, "任务不存在")
        folder, data, state = records[name]
        text = read(folder / "plan.md")
        title = text.splitlines()[0].lstrip("# ")
        rows = [overview, f"{name} · {state} · {title.removeprefix(name + ' · ')}"]
        parsed = None
        current_task = folder.parent.name == "active"
        if current_task and state != "PLANNING" and data.get("plan_hash"):
            check(data["plan_hash"] == digest(folder / "plan.md"), "计划已变化，须重新审批")
            if data.get("plan_schema") or plan_adapter.has_matrix(text):
                parsed = plan_adapter.contract(text, data["required"], data.get("plan_schema", 1))
                rows += plan_summary.describe(text, parsed, data["required"],
                                              read(folder / "execution.md"), read(folder / "review.md"), state)
        if not current_task:
            goal = plan_summary.section(text, "建设目标") or plan_summary.section(text, "目标与排除项").split("。")[0]
            if goal:
                rows.append("历史目标  " + goal)
        if data["round"]:
            current = folder / "evidence" / f"round-{data['round']:02}"
            results = delivery.load(current / "results.json")
            verified = current_task and state in {"PASS", "ACCEPTANCE"}
            if verified:
                delivery.validate(self.root, current, data["required"])
                report = read(current / "report.md")
                actual = plan_summary.section(report, "实测结果")
                if actual:
                    rows.append("实测记录  " + actual)
                limits = plan_summary.section(report, "回归与风险")
                if limits:
                    rows.append("回归与风险  " + limits)
            if current_task:
                rows.append(f"本轮材料  {current.relative_to(self.root).as_posix()}/report.md")
                rows += plan_summary.evidence_rows(results, data["required"], verified, parsed)
            else:
                rows.append("历史记录 · 不推定本机已复核原始输出")
        if state in {"FAILED", "BLOCKED", "REWORK"}:
            rows.append("原因：" + data["history"][-1]["reason"])
        rows.append({"PLAN_REVIEW": "请用户审阅计划", "ACCEPTANCE": "请用户验收，尚未提交",
                     "IN_PROGRESS": "逐步实施，完成后再进入测试", "TESTING": "采集并预检本轮证据",
                     "ACCEPTED": "已封存，待提交", "BLOCKED": "解除阻塞后再恢复",
                     "PASS": "待提交验收材料", "ARCHIVED": "已归档，停止",
                     "COMMITTED": "待核实推送", "PUSHED": "待集成授权",
                     "LOCAL_MERGED": "待发布授权", "PUBLISHED": "待归档"}.get(state, data["branch"]))
        return "\n".join(rows)

    def run(self, action, name="", branch="", reason="", kinds=(), kind="", mode="", subject=""):
        check(not mode or (action == "integrate" and mode in {"apply", "check", "publish"})
              or (action == "recover" and mode in {"apply", "dry-run"}), "操作模式不符")
        if action in {"create", "commit", "push", "archive", "recover", "integrate"} and mode not in {"check", "dry-run"}:
            with store.lock(self):
                return self.execute(action, name, branch, reason, kinds, kind, mode, subject)
        return self.execute(action, name, branch, reason, kinds, kind, mode, subject)

    def execute(self, action, name, branch, reason, kinds, kind, mode, subject):
        records, active = self.inventory(recovering=action == "recover")
        if action == "recover":
            check(mode in {"dry-run", "apply"}, "请选择恢复模式")
            names = [name] if name else [k for k, (_, d, _) in records.items() if d["status"] == "ACCEPTED"]
            return store.recover(self, records, names, mode == "apply")
        if action in {"status", "list", "audit", "summary"}:
            for key, (folder, data, state) in records.items():
                if state in {"PASS", "ACCEPTANCE", "ACCEPTED", "COMMITTED", "PUSHED"} and (
                    folder.parent.name == "active" or self.git("branch", "--show-current") == data["branch"]
                ):
                    self.evidence(folder, data)
                    check(data["snapshot"] == self.snapshot(folder), "验证后工作区发生变化")
                if folder.parent.name == "active":
                    check(self.git("branch", "--show-current") == data["branch"], "任务分支不符")
            if action == "summary":
                return self.summary(records, active, name)
            rows = [f"{key} {v[2]} {v[1]['branch']}" for key, v in records.items()
                    if action == "list" or key in active]
            if action == "list":
                rows += [f"{k} BACKLOG" for k in self.items() if k not in records]
            return "\n".join(rows) or "无活动任务"
        if action in {"ready", "create"}:
            check(not active, "先处理活动任务或核实待归档提交")
            ready = store.ready(self)
            return ready if action == "ready" else self.create(name, branch, kinds, records, reason)
        check(name in records, "任务不存在")
        folder, data, state = records[name]
        if action == "archive":
            return store.recover(self, records, [name], True)
        if action in {"commit", "push", "integrate"}:
            import integration
            check(data["status"] == "ACCEPTED", "尚未验收")
            return integration.dispatch(self, folder, data, action, mode, reason, subject)
        check(active == [name] and folder.parent.name == "active", "任务不可修改")
        check(self.git("branch", "--show-current") == data["branch"], "任务分支不符")
        check(self.git("rev-parse", "HEAD") == data["base"], "验收前 HEAD 发生变化")
        if name == "M0.1" and data.get("protocol") is None:
            raise Gate("旧版在途任务请先协调迁移")
        if action in {"run", "collect", "preflight"}:
            check(state == "TESTING", "仅在 TESTING 运行采集或预检")
            check(data["plan_hash"] == digest(folder / "plan.md"), "批准后计划已变化")
            current = folder / "evidence" / f"round-{data['round']:02}"
            if action == "collect":
                return delivery.collect(self.root, current, kind)
            if action == "run":
                check(kind in data["required"], "项目未要求此测试")
                return delivery.capture(self.root, current, kind)
            self.evidence(folder, data)
            delivery.validate(self.root, current, data["required"])
            self.validate_text(folder / "review.md")
            return f"预检通过 · {delivery.preflight(self.root, name)} 个变更文件"
        allowed, target = FLOW[action]
        check(state in allowed.split(), f"禁止从 {state} 执行 {action}")
        if action in REASON:
            check(reason.strip(), "需要真实审批原话或原因")
        if action in {"start", "accept", "cancel"}:
            check(re.search(r"(?<![A-Za-z0-9.])" + re.escape(name) + r"(?![A-Za-z0-9.])", reason),
                  "用户原话须包含本项编号")
            if action == "accept":
                check("验收" in reason and not re.search("未通过|不通过|暂不|拒绝|驳回|不验收|未验收", reason),
                      "缺少明确验收")
        if action == "revise":
            write(folder / f"plan-v{len(data['history']):02}.md", read(folder / "plan.md"))
        if action == "plan":
            # 已有计划仍按创建时的契约检查，避免新模板追溯改变旧任务。
            if data.get("plan_schema", 1) == 1:
                self.validate_text(folder / "plan.md", plan_adapter.LEGACY_HEADINGS)
            contract = plan_adapter.contract(read(folder / "plan.md"), data["required"], data.get("plan_schema", 1))
            data["steps"] = contract.steps
            data.setdefault("plan_schema", 1)
            data["plan_hash"] = digest(folder / "plan.md")
        if action in {"start", "testing", "verify", "review", "accept"}:
            check(data["plan_hash"] == digest(folder / "plan.md"), "计划已变更，须重新审批")
            # 已批准的历史文本计划不补写矩阵；G06 自身已使用新表格。
            if data.get("plan_schema") or plan_adapter.has_matrix(read(folder / "plan.md")):
                parsed = plan_adapter.contract(read(folder / "plan.md"), data["required"], data.get("plan_schema", 1))
                check(parsed.steps == data["steps"], "计划步骤不一致")
                if action in {"verify", "review", "accept"}:
                    plan_adapter.review_refs(parsed, read(folder / "review.md"))
        if action in {"testing", "verify", "review", "accept"}:
            self.validate_text(folder / "execution.md")
            done = re.findall(r"^- \[x\] (S\d+) \S", read(folder / "execution.md"), re.M)
            check(done == data["steps"], "步骤未逐项确认或顺序有误")
        if action == "testing":
            # 开轮前检查与最终交付使用同一份规则。失败不写轮次或生成证据。
            delivery.preflight(self.root, name)
            data["round"] += 1
            path = folder / "evidence" / f"round-{data['round']:02}"
            check(not path.exists(), "不得覆盖历史轮次")
            write(path / "report.md", read(self.templates / "report.md"))
            save(path / "results.json", {k: dict(result="NOT_RUN", actual="", evidence="")
                                         for k in data["required"]})
        if action in {"verify", "review", "accept"}:
            if action == "accept":
                check(reason.strip() == reason and "\n" not in reason and "\r" not in reason
                      and not delivery.SECRET.search(reason), "验收原话包含多行、首尾空白或敏感信息")
            self.validate_text(folder / "review.md")
            self.evidence(folder, data)
            current = folder / "evidence" / f"round-{data['round']:02}"
            delivery.validate(self.root, current, data["required"])
            delivery.preflight(self.root, name)
            if action == "verify":
                data["snapshot"] = self.snapshot(folder)
            else:
                check(data["snapshot"] == self.snapshot(folder), "验证后有变更，必须重新测试")
        if action == "resume":
            target = data["history"][-2]["status"]
        entry = event(action, target, reason)
        if action in {"fail", "reject"}:
            delivery.preflight(self.root, name)
        if action in {"fail", "reject", "accept"}:
            entry.update(number=data["round"], sealed=self.round_hash(folder, data["round"]))
        if action == "accept":
            data["protocol"] = 2
        data["history"].append(entry)
        data["status"] = target
        replay(data)
        if reason:
            log = folder / "acceptance.md"
            write(log, read(log) + f"\n- {entry['time']} {action} · {reason}")
        save(folder / "task.json", data)
        if action in {"accept", "cancel"}:
            dest = self.tasks / ("archive" if action == "accept" else "cancelled") / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            folder.rename(dest)
            if action == "accept":
                from integration import seal_value
                store.save(store.store(self) / "seals" / (name + ".json"), seal_value(dest))
            if action == "accept" and name.startswith("M"):
                write(self.roadmap, read(self.roadmap).replace(f"- [ ] {name} ", f"- [x] {name} "))
        return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ready", "integrate", "commit", "push", "recover", "status", "audit", "list", "create", *FLOW, "archive", "run", "collect", "preflight", "summary"])
    parser.add_argument("task", nargs="?", default="")
    parser.add_argument("kind", nargs="?", default="")
    parser.add_argument("--branch", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--require", nargs="+", choices=sorted(KINDS), default=[])
    parser.add_argument("--subject", default="")
    modes = parser.add_mutually_exclusive_group()
    for mode in ("check", "dry-run", "apply", "publish"):
        modes.add_argument("--" + mode, dest="mode", action="store_const", const=mode)
    args = parser.parse_args()
    if args.mode and args.action not in {"recover", "integrate"}:
        parser.error("该命令不支持模式参数")
    try:
        flow = Flow(ROOT)
        result = flow.run(args.action, args.task, args.branch, args.reason, args.require, args.kind, args.mode, args.subject)
        print(flow.run("summary", args.task) if args.action == "plan" else result)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f"拒绝操作：{exc}")
