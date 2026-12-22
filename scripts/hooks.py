"""管理当前仓库共享 Hook。默认只读，安装内容来自同步 develop 的已提交版本。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from delivery import git, require
from git_adapter import CONFIG, HOOKS
from git_policy import parse

FILES = ("delivery.py", "git_policy.py", "git_adapter.py", "git_hooks.py")
NAMES = {*HOOKS, *FILES, "git-policy.json"}


def location(root):
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
    return common / "quietseat" / "hooks"


def configured(root, local=False):
    cmd = ["git", "config", *(["--local"] if local else ["--path"]), "--get-all", "core.hooksPath"]
    result = subprocess.run(cmd, cwd=root, capture_output=True)
    if result.returncode == 1:
        return None
    lines = result.stdout.decode().splitlines()
    require(result.returncode == 0 and lines and all(lines), "HOOK-01 · 非法 hooksPath")
    require(not local or len(lines) == 1, "HOOK-01 · 多个仓库配置须人工核对")
    return lines[-1]


def prior_path(root):
    configured_path = configured(root)
    prior = Path(configured_path) if configured_path else location(root).parents[1] / "hooks"
    require(prior.is_absolute() and prior.resolve() != location(root).resolve(),
            "HOOK-02 · 相对路径或循环转发，先核对原设置")
    return prior


def audit(root):
    folder = location(root)
    require(folder.is_dir() and not folder.is_symlink() and not folder.parent.is_symlink(),
            "HOOK-04 · 未安装或目录异常")
    state = json.loads((folder / "state.json").read_bytes())
    current = configured(root)
    require(current and Path(current).resolve() == folder.resolve()
            and configured(root, True) == folder.as_posix(), "HOOK-05 · Hook 路径失效")
    require(set(state["hashes"]) == NAMES and {p.name for p in folder.iterdir()} == NAMES | {"state.json"},
            "HOOK-06 · 目录内容变化")
    for name in NAMES:
        file = folder / name
        require(not file.is_symlink() and sha256(file.read_bytes()).hexdigest() == state["hashes"][name],
                "HOOK-07 · 安装副本异常 " + name)
    require(Path(state["prior"]).resolve() != folder.resolve(), "HOOK-02 · 检测到循环转发")
    require(Path(state["python"]).is_file(), "HOOK-08 · Python 解释器不可用")
    return state


def restore(root, old):
    if old is None:
        git(root, "config", "--local", "--unset", "core.hooksPath")
    else:
        git(root, "config", "--local", "core.hooksPath", old)


def install(root, preview=False):
    target = location(root)
    if target.exists():
        return "已安装 " + audit(root)["source"]
    old, prior = configured(root, True), prior_path(root)
    require(not target.parent.is_symlink(), "HOOK-02 · 共享目录异常")
    if prior.is_dir():
        extra = [p.name for p in prior.iterdir() if p.is_file() and p.name not in HOOKS
                 and not p.name.endswith(".sample")]
        require(not extra, "HOOK-09 · 存在其他 Hook，请先评估转发 " + str(extra))
    sha = git(root, "rev-parse", "refs/heads/develop").decode().strip()
    require(git(root, "rev-parse", "refs/remotes/origin/develop").decode().strip() == sha,
            "HOOK-10 · 先同步 develop")
    python = Path(sys.executable).as_posix()
    require(not any(c in python for c in '"$\x60\n'), "HOOK-08 · 非法解释器路径")
    summary = f"{prior} -> {target} | develop {sha} | 所有关联工作树 | {python}"
    if preview:
        available = git(root, "ls-tree", sha, "--", CONFIG)
        return summary if available else "尚无已集成策略，禁止实际安装 | " + summary
    sources = {"git-policy.json": CONFIG, **{n: "scripts/" + n for n in FILES},
               **{n: ".githooks/" + n for n in HOOKS}}
    blobs = {n: git(root, "show", sha + ":" + rel) for n, rel in sources.items()}
    parse(blobs["git-policy.json"])
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp)
        hashes = {}
        for name, raw in blobs.items():
            file = folder / name
            if name in HOOKS:
                require(b"@PYTHON@" in raw, "HOOK-11 · 入口模板不匹配")
                raw = raw.replace(b"@PYTHON@", python.encode())
            file.write_bytes(raw)
            if name in HOOKS:
                file.chmod(0o755)
            hashes[name] = sha256(raw).hexdigest()
        state = dict(source=sha, python=python, local=old, prior=str(prior), hashes=hashes)
        (folder / "state.json").write_text(json.dumps(state), encoding="utf8")
        folder.rename(target)
        changed = False
        try:
            git(root, "config", "--local", "core.hooksPath", target.as_posix())
            changed = True
            audit(root)
        except Exception:
            if changed:
                restore(root, old)
            target.rename(folder)
            raise
    return summary


def uninstall(root):
    target = location(root)
    if not target.exists():
        return "未安装"
    state = audit(root)
    restore(root, state["local"])
    for name in NAMES | {"state.json"}:
        (target / name).unlink()
    target.rmdir()
    return "原配置已恢复"


def main(root):
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["doctor", "status", "audit", "install", "uninstall"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run and args.command != "install":
        parser.error("仅安装支持预览")
    if args.command == "install":
        return install(root, args.dry_run)
    if args.command == "uninstall":
        return uninstall(root)
    if args.command == "audit" or location(root).exists():
        state = audit(root)
        return f"已安装 {state['source']} | 原路径 {state['prior']}"
    return f"未安装 | 当前路径 {prior_path(root)} | 共享目标 {location(root)}"


if __name__ == "__main__":
    try:
        print(main(Path(__file__).resolve().parents[1]))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f"BLOCKED · {exc}")
