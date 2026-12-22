"""仓库事实采集与交付许可。规则计算由 git_policy 负责。"""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import time

from delivery import git, require, SECRET, HOME
import git_policy as policy

CONFIG = "config/git-policy.json"
BOOTSTRAP = "631f08c14fa0dfaa40a88a3e5913a2845ecc23fe"
HOOKS = ("pre-commit", "commit-msg", "pre-merge-commit", "pre-push")
ASSETS = {CONFIG, *(".githooks/" + h for h in HOOKS)}


def default_policy():
    return policy.parse((Path(__file__).resolve().parents[1] / CONFIG).read_bytes())


def baseline(root, sha):
    # 唯一无配置的首次接入基线。后续缺文件一律失败。
    if sha == BOOTSTRAP:
        # 首次提交前只有审核过的工作树副本。交付后始终读取固定 Git 对象。
        try:
            raw = git(root, "cat-file", "blob", "e95b453768e1b512c384d68159150fd250c3424b")
        except ValueError:
            raw = (root / CONFIG).read_bytes()
        require(sha256(raw).hexdigest() == "736185febe0fcdc26c1c887562d59fcbda3a344b325d06996a054f8c8fc3623f",
                "CONFIG-03 · 首次接入策略与审核版本不同")
        return policy.parse(raw)
    return policy.parse(git(root, "show", f"{sha}:{CONFIG}"))


def inspect_index(root, rules, task):
    fields = git(root, "diff", "--cached", "--raw", "--no-renames", "--no-abbrev", "-z").split(b"\0")
    for i in range(0, len(fields)-1, 2):
        old, mode, _, oid, status = fields[i].decode().lstrip(":").split()
        name = fields[i+1].decode("utf8")
        policy.path(rules, name)
        if name.startswith(("docs/tasks/archive/", "docs/tasks/active/")):
            require(name.startswith(f"docs/tasks/archive/{task}/") and status == "A",
                    "SCOPE-01 · 不能修改历史封存或混入其他任务")
        if status == "D":
            require(name not in ASSETS, "SCOPE-02 · 不能删除策略或入口")
            continue
        require(old == "000000" or old == mode, "FILE-05 · 拒绝意外模式变化")
        require(mode in ("100644", "100755"), "FILE-02 · 拒绝链接和子模块")
        raw = git(root, "cat-file", "blob", oid)
        policy.blob(rules, name, mode, raw)
        if name == CONFIG:
            policy.parse(raw)
        if not name.lower().endswith(tuple(rules["binary"])):
            text = raw.decode("utf8")
            require(not SECRET.search(text) and not HOME.search(text), "FILE-06 · 敏感内容或私有路径")
        file = root / name
        require(not file.is_symlink() and file.resolve().is_relative_to(root.resolve())
                and raw == file.read_bytes(), "INDEX-01 · 暂存字节与工作树不同")
    git(root, "diff", "--cached", "--check")


def ticket_path(root):
    return Path(git(root, "rev-parse", "--absolute-git-dir").decode().strip()) / "quietseat-hook.json"


@contextmanager
def permission(flow, data, *, body=None, merge=None, old=None):
    """只在 G04 已检查的单次 Git 调用期间有效，绝不作为用户身份认证。"""
    target = "develop" if merge else data["branch"]
    git_cmd = flow.git
    ref = git_cmd("branch", "--show-current")
    head = git_cmd("rev-parse", "HEAD")
    require(ref == target, "BRANCH-02 · 当前分支与交付目标不符")
    ticket = dict(task=data["id"], branch=ref, head=head, merge=merge,
                  action="commit" if body else "push", expires=time.time()+90)
    if body:
        rules = baseline(flow.root, head)
        policy.message(rules, body, data["id"])
        if not merge:
            policy.branch(rules, ref, data["id"])
            inspect_index(flow.root, rules, data["id"])
        ticket.update(tree=git_cmd("write-tree"), body=sha256(body.encode()).hexdigest())
    else:
        ticket.update(url=git_cmd("remote", "get-url", "--push", "origin"), old=old or "0"*40)
    path = ticket_path(flow.root)
    with path.open("x", encoding="utf8") as stream:
        json.dump(ticket, stream)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
