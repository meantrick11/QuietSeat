"""只发布已验收任务和已验证的 develop 候选。禁止隐式授权、重置和强推。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import archive_store as store
import delivery
from delivery import require


def authorize(name, mode, reason):
    verb = "合入" if mode == "apply" else "推送"
    require(reason == f"批准 {name} {verb} develop", f"需要明确授权：批准 {name} {verb} develop")


def safe_path(name):
    for part in Path(name.lower()).parts:
        require(part not in {".env", ".venv", ".cache", "node_modules", ".git"}
                and not (part.startswith(".env.") and part != ".env.example")
                and not part.endswith((".pem", ".key", ".p12", ".pfx")), "禁止交付凭据或依赖目录")


def staged(flow, folder, data, subject):
    git = flow.git
    name = data["id"]
    body = subject + "\n\nTask: " + name
    require("\n" not in subject and "\r" not in subject, "标题必须为单行")
    store.message(body, name)
    require(git("rev-parse", "HEAD") == data["base"], "提交基线不符")
    require(flow.remote("develop") == data["base"], "提交前 develop 已变化")
    require(not (Path(git("rev-parse", "--absolute-git-dir")) / "MERGE_HEAD").exists(), "禁止带入合并")
    require(not git("diff", "--name-only") and not git("ls-files", "--others", "--exclude-standard"),
            "存在未暂存改动")
    paths = git("diff", "--cached", "--no-renames", "--name-only", "-z").strip("\0").split("\0")
    require(f"docs/tasks/archive/{name}/task.json" in paths, "暂存缺少封存任务")
    git("diff", "--cached", "--check")
    for rel in paths:
        safe_path(rel)
        path = flow.root / rel
        require(not path.is_symlink() and path.resolve().is_relative_to(flow.root), "非法链接")
        if path.is_file() and path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".pdf", ".webp", ".docx"}:
            require(not delivery.SECRET.search(path.read_text(encoding="utf8")), "疑似敏感内容")
    require(flow.snapshot(folder) == data["snapshot"], "暂存与验收快照不同")
    seal = store.store(flow) / "seals" / (name + ".json")
    require(json.loads(seal.read_text(encoding="utf8")) == seal_value(folder), "验收后元数据变化")
    git("commit", "-m", body)
    return "COMMITTED " + git("rev-parse", "HEAD")


def seal_value(folder):
    return {file: sha256((folder / file).read_bytes()).hexdigest()
            for file in ("task.json", "acceptance.md")}


def publish_task(flow, folder, data):
    git = flow.git
    branch = data["branch"]
    sha = git("rev-parse", "HEAD")
    store.validate_task(flow, data, sha)
    seal = store.store(flow) / "seals" / (data["id"] + ".json")
    require(json.loads(seal.read_text(encoding="utf8")) == seal_value(folder), "验收后元数据变化")
    require(flow.snapshot(folder) == data["snapshot"], "提交与验收快照不同")
    require(flow.remote("develop") == data["base"], "基线已变化")
    ref = "refs/heads/" + branch
    existing = git("ls-remote", "--heads", "origin", ref)
    if existing:
        require(existing == sha + "\t" + ref, "同名远端分支不同，禁止覆盖")
    else:
        git("push", "--no-follow-tags", "-u", "origin", f"HEAD:{ref}")
    require(flow.remote(branch) == sha, "任务推送未核实")
    return "PUSHED " + sha


def regress(flow):
    """运行候选树中的工具。原始输出留在本机，摘要写入合并提交。"""
    root = flow.root
    folder = Path(tempfile.mkdtemp(dir=delivery.cache(root), prefix="integration-"))
    programs = delivery.commands("G03", "regression") + delivery.commands("M0.1", "regression")
    entries = []
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1", NO_COLOR="1")
    for key in ("PYTHONPATH", "PYTHONHOME", "NODE_PATH"):
        env.pop(key, None)
    for index, (cwd, argv) in enumerate(programs):
        cmd = list(argv)
        if cmd[0].startswith("../.venv/"):
            exe = (root / cwd / cmd[0]).resolve()
            require(exe.is_relative_to(root / ".venv"), "解释器不在当前项目")
            cmd[0] = str(exe)
        result = subprocess.run(cmd, cwd=root / cwd, env=env, timeout=600,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        raw = result.stdout
        (folder / str(index)).write_bytes(raw)
        entries.append([index, result.returncode, sha256(raw).hexdigest()])
        store.save(folder / "results.json", entries)
        require(result.returncode == 0, f"集成回归失败，检查 {folder.name}/{index}")
        if "unittest" in argv:
            delivery.checked_count("G03", "regression", raw)
        if "pytest" in argv:
            require(re.search(rb"\b[1-9]\d* passed\b", raw), "pytest 缺少通过用例")
    flow.inventory()
    return folder.name, sha256((folder / "results.json").read_bytes()).hexdigest()


def candidate(flow, tree, sha):
    git = flow.git
    require(git("rev-parse", "MERGE_HEAD") == sha and git("write-tree") == tree
            and not git("diff", "--name-only") and not git("ls-files", "--others", "--exclude-standard"),
            "合并现场或候选树变化")


def integrate(flow, folder, data, mode, reason):
    git = flow.git
    name, branch, base = data["id"], data["branch"], data["base"]
    require(mode in {"check", "apply", "publish"}, "需要 --check / --apply / --publish")
    if mode != "check":
        authorize(name, mode, reason)
    current = git("branch", "--show-current")
    require(current in {branch, "develop"}, "工作分支不符")
    sha, tip = flow.remote(branch), flow.remote("develop")
    store.validate_task(flow, data, sha)
    require(git("rev-parse", "refs/heads/" + branch) == sha, "本地任务分支与远端不同")
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", sha + "^{tree}")
    if mode == "publish":
        require(current == "develop" and not git("status", "--porcelain"), "仅发布干净 develop")
        store.proof(flow, data, sha, head)
        require(tip in {base, head}, "远端 develop 漂移")
        if tip != head:
            receipt = json.loads((store.store(flow) / "integrations" / (head + ".json")).read_text(encoding="utf8"))
            require(receipt["head"] == head and receipt["task"] == sha, "本地集成记录不匹配")
            require(re.fullmatch(r"integration-[a-z0-9_]+", receipt["run"]), "回归目录不符")
            log = delivery.cache(flow.root) / receipt["run"]
            entries = json.loads((log / "results.json").read_text(encoding="utf8"))
            require(entries and all(code == 0 and sha256((log / str(i)).read_bytes()).hexdigest() == digest
                                    for i, code, digest in entries), "回归输出变化")
            checksum = sha256((log / "results.json").read_bytes()).hexdigest()
            require(f"Regression: {tree} {checksum}" in git("show", "-s", "--format=%B", head).splitlines(),
                    "集成回归清单变化")
            git("push", "--no-follow-tags", "origin", head + ":refs/heads/develop")
        require(flow.remote("develop") == head, "发布未核实")
        return "PUBLISHED " + head + " · 请执行 archive"
    require(tip == base == git("rev-parse", "refs/heads/develop"), "develop 基线变化")
    directory = Path(git("rev-parse", "--absolute-git-dir"))
    for marker in ("REBASE_HEAD", "rebase-apply", "rebase-merge", "CHERRY_PICK_HEAD", "REVERT_HEAD", "sequencer"):
        require(not (directory / marker).exists(), "Git 操作未完成")
    if (directory / "MERGE_HEAD").exists():
        require(current == "develop" and mode == "apply", "存在未完成合并")
        candidate(flow, tree, sha)
    else:
        require(current == branch and head == sha and not git("status", "--porcelain"), "请在干净任务分支预检")
        require(flow.snapshot(folder) == data["snapshot"], "快照不符")
        seal = store.store(flow) / "seals" / (name + ".json")
        require(json.loads(seal.read_text(encoding="utf8")) == seal_value(folder), "任务封存记录不匹配")
        require("branch refs/heads/develop" not in git("worktree", "list", "--porcelain").splitlines(),
                "develop 已被占用")
        # 任务提交的唯一父提交就是 develop，不接受发生分叉的基线。
        if mode == "check":
            return "READY " + sha
        git("switch", "develop")
        require(git("rev-parse", "HEAD") == base, "切换后基线变化")
        git("merge", "--no-ff", "--no-commit", sha)
    candidate(flow, tree, sha)
    run, digest = regress(flow)
    candidate(flow, tree, sha)
    require(flow.remote("develop") == base and flow.remote(branch) == sha, "回归期间远端漂移")
    body = f"chore(repo): 合入 {name} 验收成果\n\nRegression: {tree} {digest}\nTask: {name}"
    git("commit", "-m", body)
    merge = git("rev-parse", "HEAD")
    store.proof(flow, data, sha, merge)
    store.save(store.store(flow) / "integrations" / (merge + ".json"), dict(head=merge, task=sha, run=run))
    return "LOCAL_MERGED " + merge


def dispatch(flow, folder, data, action, mode, reason, subject):
    branch = data["branch"]
    require(re.fullmatch(r"(feat|fix|build|docs|chore|test|refactor|perf|style|ci|revert)/"
                         + re.escape(data["id"].lower()) + r"-[a-z0-9][a-z0-9-]*", branch),
            "禁止向非任务分支交付")
    require(data.get("protocol") == 2, "不允许重发旧版交付")
    if action == "integrate":
        return integrate(flow, folder, data, mode, reason)
    require(flow.git("branch", "--show-current") == branch, "必须在任务分支")
    if action == "commit":
        return staged(flow, folder, data, subject)
    require(not flow.git("status", "--porcelain"), "工作区不干净")
    return publish_task(flow, folder, data)
