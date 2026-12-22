"""本地共享缓存可以丢失。重建以任务历史和已发布的集成提交为依据。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from delivery import require

BASELINE = "d4cef9f2d73bd7d18515af825e3d1125632fb358"
HISTORY = {
    "M0.1": "deb8bcd33ecc5f7869b7a08acb9021401a1c1b89",
    "G02": "b712d8fac308fef9ee6f9e650916ebf8d3ce0496",
    "G03": "c1681276519cd4b643ca3dd1aa551202d1536c73",
    "M0.4": "3148cc929ef809539e873a25833240fe8b805ec7",
}


def legacy_anchor(name, sha):
    if HISTORY.get(name) != sha:
        return None
    # M0.1 在另一工作树按旧协议交付，必须先在远端 develop 可达。
    return sha if name == "M0.1" else BASELINE


def store(flow):
    return Path(flow.git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "quietseat"


@contextmanager
def lock(flow):
    path = store(flow) / "delivery.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("x", encoding="utf8") as stream:
        stream.write(str(flow.root))
    try:
        yield
    finally:
        path.unlink()


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")
    tmp.replace(path)


def ready(flow):
    require(flow.git("branch", "--show-current") == "develop", "须从 develop 创建")
    require(not flow.git("status", "--porcelain"), "工作区不干净")
    head = flow.git("rev-parse", "HEAD")
    require(flow.remote("develop") == head, "develop 未同步")
    for field in flow.git("worktree", "list", "--porcelain", "-z").split("\0"):
        if field.startswith("worktree "):
            root = Path(field[9:])
            require(root.is_dir(), "关联工作树不可用")
            require(not any((root / "docs/tasks/active").glob("*/task.json")), "关联工作树仍有任务")
            if root != flow.root:
                pending = flow.git("-C", str(root), "status", "--porcelain", "--", "docs/tasks/archive")
                require(not pending, "关联工作树存在未提交的封存材料")
    merged = set(flow.git("rev-list", head).splitlines())
    for row in flow.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads/").splitlines():
        sha, ref = row.split()
        if re.match(r"refs/heads/[a-z]+/(?:g\d+|m\d+\.\d+)-", ref):
            require(sha in merged, f"本地任务尚未集成 {ref}")
    for line in flow.git("ls-remote", "--heads", "origin").splitlines():
        sha, ref = line.split()
        if re.match(r"refs/heads/[a-z]+/(?:g\d+|m\d+\.\d+)-", ref):
            require(sha in merged, f"远端任务尚未集成 {ref}")
    return "READY develop " + head


def message(text, name):
    lines = text.splitlines()
    m = re.fullmatch(r"(feat|fix|docs|test|refactor|perf|style|build|ci|chore|revert)"
                     r"\((web|api|db|auth|reservation|admin|stats|docs|tooling|repo)\)(!)?: (\S.{0,71})",
                     lines[0] if lines else "")
    require(m and re.search("[一-鿿]", m[4]) and not m[4].endswith(("。", ".")), "提交标题不符合 Git 规范")
    require([s for s in lines if s.startswith("Task:")] == ["Task: " + name]
            and lines[-1] == "Task: " + name, "任务尾注不符")
    if m[3]:
        require(re.search(r"(?m)^BREAKING CHANGE: .*?[一-鿿]", text), "缺少破坏性变更说明")


def validate_task(flow, data, sha):
    name = data["id"]
    require(re.fullmatch("[0-9a-f]{40}", sha), "提交标识非法")
    require(flow.git("show", "-s", "--format=%P", sha) == data["base"], "任务父提交不符")
    message(flow.git("show", "-s", "--format=%B", sha), name)
    require(data["history"][-1]["action"] == "accept", "缺少验收事件")
    rel = "docs/tasks/archive/" + name
    require(not flow.git("diff", "--name-only", sha, "--", rel)
            and not flow.git("diff", "--cached", "--name-only", sha, "--", rel)
            and not flow.git("ls-files", "--others", "--exclude-standard", "--", rel), "归档材料发生变化")
    if sha != HISTORY.get(name):
        require(data.get("protocol") == 2, "未知历史版本，禁止降级")
        event = data["history"][-1]
        require(name in event["reason"] and "验收" in event["reason"] and event.get("sealed")
                and f"{event['time']} accept · {event['reason']}" in
                (flow.root / rel / "acceptance.md").read_text(encoding="utf8"), "验收记录不匹配")


def proof(flow, data, sha, merge):
    parents = flow.git("show", "-s", "--format=%P", merge)
    require(parents == data["base"] + " " + sha, "集成双亲不一致")
    tree = flow.git("rev-parse", sha + "^{tree}")
    require(flow.git("rev-parse", merge + "^{tree}") == tree, "集成树不符")
    body = flow.git("show", "-s", "--format=%B", merge)
    message(body, data["id"])
    require(re.search(r"(?m)^Regression: " + tree + r" [a-f0-9]{64}$", body), "缺少候选树回归摘要")


def derive(flow, data, tip):
    """查找唯一定稿，不能因旧版目录存在而直接认定通过。"""
    name = data["id"]
    rel = f"docs/tasks/archive/{name}/task.json"
    found = flow.git("log", "--full-history", "--no-merges", "--format=%H",
                     "--diff-filter=A", "HEAD", "--", rel).splitlines()
    require(len(found) == 1, f"{name} 无唯一交付提交")
    sha = found[0]
    validate_task(flow, data, sha)
    if HISTORY.get(name) == sha:
        merge = legacy_anchor(name, sha)
        flow.git("merge-base", "--is-ancestor", sha, merge)
    else:
        merges = [line.split()[0] for line in flow.git(
            "log", "--first-parent", "--merges", "--format=%H %P", tip).splitlines()
            if line.endswith(" " + sha)]
        require(len(merges) == 1, f"{name} 远端尚无唯一集成提交")
        merge = merges[0]
        proof(flow, data, sha, merge)
    flow.git("merge-base", "--is-ancestor", merge, tip)
    flow.git("merge-base", "--is-ancestor", merge, "HEAD")
    return dict(sha=sha, branch=data["branch"], integration=merge)


def cache_valid(flow, data, receipt):
    value = json.loads(receipt.read_text(encoding="utf8"))
    require(isinstance(value, dict) and all(isinstance(value.get(k), str)
            for k in ("sha", "integration", "branch")), "回执字段缺失")
    require(value["branch"] == data["branch"], "回执分支不符")
    sha, merge = value["sha"], value["integration"]
    require(re.fullmatch("[a-f0-9]{40}", merge), "无效集成回执")
    validate_task(flow, data, sha)
    if HISTORY.get(data["id"]) == sha:
        require(merge == legacy_anchor(data["id"], sha), "历史基线不符")
    else:
        proof(flow, data, sha, merge)
    flow.git("merge-base", "--is-ancestor", sha, "HEAD")
    flow.git("merge-base", "--is-ancestor", merge, "refs/remotes/origin/develop")


def recover(flow, records, names, apply):
    require(not flow.git("status", "--porcelain"), "恢复前工作区必须干净")
    require(flow.git("rev-parse", "--is-shallow-repository") == "false", "需要完整历史")
    tip = flow.remote("develop")
    require(flow.git("rev-parse", "refs/remotes/origin/develop") == tip, "先 fetch origin")
    values = {}
    for name in names:
        data = records[name][1]
        require(data["status"] == "ACCEPTED", "尚未验收")
        values[name] = derive(flow, data, tip)
    if apply:
        for name, value in values.items():
            save(flow.receipt(name), dict(value, verified_at=datetime.now(timezone.utc).isoformat()))
    return ("ARCHIVED " if apply else "可恢复 ") + " ".join(values)
