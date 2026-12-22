"""Git 入口。安装副本从公共 Git 目录运行，不导入候选工作树脚本。"""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import git_adapter
import git_policy as policy
from delivery import git, require


def previous(path, args, raw):
    if path.is_file():
        # 保留原始参数和 pre-push 标准输入。由 Git 所用的 Shell 解析原入口。
        p = subprocess.run(["sh", "-c", 'exec "$@"', "hook", str(path), *args], input=raw)
        require(p.returncode == 0, "HOOK-03 · 原 Hook 拒绝操作")


def check(root, event, args, raw, rules):
    def read(*argv):
        return git(root, *argv).decode().strip()

    path = git_adapter.ticket_path(root)
    require(path.is_file(), "STATE-01 · 缺少交付许可，请按任务状态使用 task.py commit、push 或 integrate")
    ticket = json.loads(path.read_bytes())
    branch = read("branch", "--show-current")
    head = read("rev-parse", "HEAD")
    require(time.time() <= ticket["expires"] and branch == ticket["branch"]
            and head == ticket["head"], "STATE-02 · 许可过期或基线变化")
    task, merge = ticket["task"], ticket["merge"]
    if branch == "develop":
        require(merge, "BRANCH-03 · develop 仅允许已验证集成")
    else:
        require(not merge, "BRANCH-04 · 错误集成目标")
        policy.branch(rules, branch, task)
    if event == "pre-push":
        require(ticket["action"] == "push" and args == ["origin", ticket["url"]],
                "PUSH-03 · 核对远端及任务推送许可")
        policy.updates(raw.decode().splitlines(), branch, head, ticket["old"])
        if merge:
            require(read("show", "-s", "--format=%P", head) == ticket["old"] + " " + merge,
                    "PUSH-04 · 集成父提交不匹配")
        return
    require(ticket["action"] == "commit" and event in ("pre-commit", "commit-msg"),
            "STATE-03 · 禁止直接合并，请使用 integrate")
    tree = read("write-tree")
    require(tree == ticket["tree"], "INDEX-02 · 暂存树已经改变")
    if merge:
        require(read("rev-parse", "MERGE_HEAD") == merge and read("rev-parse", merge+"^{tree}") == tree,
                "MERGE-01 · 候选与验收提交不一致")
    elif event == "pre-commit":
        git_adapter.inspect_index(root, rules, task)
    if event == "commit-msg":
        body = Path(args[0]).read_text(encoding="utf8").rstrip("\n")
        policy.message(rules, body, task)
        require(sha256(body.encode()).hexdigest() == ticket["body"], "MSG-04 · 消息与交付许可不同")


def main():
    event, *args = sys.argv[1:]
    settings = json.loads((HERE / "state.json").read_bytes())
    raw = sys.stdin.buffer.read() if event == "pre-push" else b""
    previous(Path(settings["prior"]) / event, args, raw)
    rules = policy.parse((HERE / "git-policy.json").read_bytes())
    check(Path.cwd(), event, args, raw, rules)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        sys.exit(f"BLOCKED · {exc}")
