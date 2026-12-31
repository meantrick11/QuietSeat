"""固定命令采集、可交付日志转换、隔离的 Git 预检。"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import monotonic

AUTO = {"static", "unit", "build", "regression"}
SECRET = re.compile(
    r"(?im)^\s*(?:authorization|set-cookie|cookie|password|access_token|api_key)\s*[:=]\s*\S"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:ghp_|github_pat_)[a-zA-Z0-9_]{20,}"
    r"|://[^\s/]+:[^\s/]+@"
)
HOME = re.compile(r"(?i)(?:[a-z]:[/\\]users[/\\]|/(?:home)/|(?<!/admin)/(?:users)/)[^/\\\s]+")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def normalize(raw, root):
    text = ANSI.sub("", raw.decode("utf-8-sig"))
    for prefix in (str(root), root.as_posix()):
        text = text.replace(prefix, "<repo>")
    text = HOME.sub("<user-home>", text)
    if os.environ.get("USERNAME"):
        text = re.sub(r"(?im)(?<=\s)" + re.escape(os.environ["USERNAME"]) + r"(?=\s+\d+\s+\d+\s)", "<user>", text)
    require(not SECRET.search(text), "疑似敏感信息，停止生成交付日志")
    return "\n".join(line.rstrip() for line in text.splitlines()).rstrip() + "\n"


def git(root, *args, env=None, stdin=None):
    p = subprocess.run(["git", *args], cwd=root, env=env, input=stdin,
                       capture_output=True, timeout=60)
    require(p.returncode == 0, (p.stdout + p.stderr).decode("utf8", "replace").strip())
    return p.stdout


def cache(root):
    path = root / ".cache/harness"
    require(path.resolve().is_relative_to(root.resolve()), "缓存指向项目外")
    path.mkdir(exist_ok=True, parents=True)
    return path


def preflight(root, name):
    """只向隔离的 Index 和临时对象库写入，不触碰真实暂存区。"""
    require(not git(root, "diff", "--cached", "--name-only"), "真实暂存区非空，请先核对")
    tracked = git(root, "diff", "--no-renames", "--name-only", "-z", "HEAD")
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    paths = sorted(set((tracked + untracked).decode().split("\0")) - {""})
    for rel in paths:
        path = root / rel
        require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()), f"外部路径 {rel}")
        require(not any(part in {".env", ".venv", "node_modules", ".cache"} for part in Path(rel).parts),
                f"禁止交付 {rel}")
        if rel.startswith("docs/tasks/active/"):
            require(rel.startswith(f"docs/tasks/active/{name}/"), f"混入其他任务 {rel}")
        if name == "M0.4":
            require(rel.startswith(f"docs/tasks/active/{name}/") or rel == "frontend/package-lock.json",
                    f"超出环境联调范围 {rel}")
        if name.startswith("G"):
            from git_adapter import ASSETS
            require((name == "G05" and rel in ASSETS) or rel.startswith(("docs/", "scripts/")) or rel in {"AGENTS.md", "README.md", ".gitignore"},
                    f"超出治理范围 {rel}")
        if path.is_file() and path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".docx"}:
            raw = path.read_bytes()
            require(not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw, f"要求 UTF-8 LF {rel}")
            text = raw.decode("utf8")
            require(not SECRET.search(text) and not HOME.search(text), f"疑似敏感信息 {rel}")
    objects = git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects").decode().strip()
    with tempfile.TemporaryDirectory(dir=cache(root)) as directory:
        tmp = Path(directory)
        (tmp / "objects").mkdir()
        env = dict(os.environ, GIT_INDEX_FILE=str(tmp / "index"), GIT_LITERAL_PATHSPECS="1",
                   GIT_OBJECT_DIRECTORY=str(tmp / "objects"), GIT_ALTERNATE_OBJECT_DIRECTORIES=objects)
        git(root, "read-tree", "HEAD", env=env)
        if paths:
            git(root, "add", "--pathspec-from-file=-", "--pathspec-file-nul", env=env,
                stdin=("\0".join(paths) + "\0").encode())
        git(root, "-c", "core.quotePath=false", "diff", "--cached", "--check", env=env)
    return len(paths)


# 固定命令白名单。只保留历史差异，后续治理任务默认执行完整套件。
PY = [sys.executable, "-B"]
STATIC = [(".", PY + ["scripts/check_project.py"])]
BACKEND = [("backend", ["../.venv/Scripts/python.exe", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"])]
FRONTEND = [("frontend", PY + ["../scripts/verification.py"])]
BUILD = [("frontend", ["node", "node_modules/vue-tsc/bin/vue-tsc.js", "--noEmit"]),
         ("frontend", ["node", "node_modules/vite/bin/vite.js", "build"])]
LEGACY_UNIT = {"G02": None, "G03": None, "G04": None, "G05": "test_git_policy.py",
               "G06": "test_plan.py", "G07": "test_plan*.py"}


def suite(pattern):
    return [(".", PY + ["-m", "unittest", "discover", "-s", "scripts", "-p", pattern, "-v"])]


def full_regression():
    return suite("test_*.py") + STATIC + FRONTEND + BACKEND + BUILD


def commands(name, kind):
    table = {"static": STATIC, "unit": BACKEND, "build": BUILD,
             "regression": STATIC + FRONTEND + BACKEND + BUILD}
    if name == "M0.4":
        table["api"] = [(".", PY + ["scripts/probe_health.py"])]
    if name.startswith("G"):
        extra = LEGACY_UNIT.get(name, "test_verification.py")
        table["unit"] = suite("test_delivery.py") + (suite(extra) if extra else [])
        table["regression"] = full_regression()
        if name in LEGACY_UNIT:
            table["regression"] = suite("test_*.py") + ([] if name in {"G02", "G03"} else BACKEND + BUILD)
    require(kind in table, "该测试需要专项授权或人工联调，不能自动运行")
    return table[kind]


def source_id(root):
    names = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z").decode()
    hashes = {}
    for name in names.split("\0"):
        if name and not name.startswith("docs/tasks/active/"):
            path = root / name
            hashes[name] = sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    tmp.replace(path)


def raw_path(root, folder):
    path = cache(root) / folder.parent.parent.name / folder.name / "raw"
    require(path.resolve().is_relative_to(cache(root).resolve()), "原始日志目录不安全")
    return path


def render(root, raw, code):
    body = normalize(raw, root)
    return (body + f"exit={code}\n").encode()


def capture(root, folder, kind):
    name = folder.parent.parent.name
    results = load(folder / "results.json")
    require((kind in AUTO or (kind == "api" and name == "M0.4")) and kind in results, "请选择本项计划中的自动测试")
    manifest_file = folder / "manifest.json"
    manifest = load(manifest_file) if manifest_file.exists() else {}
    require(kind not in manifest, "本轮已执行，请保留结果后按流程重测")
    raw_dir = raw_path(root, folder)
    raw_dir.mkdir(parents=True, exist_ok=True)
    import evidence_policy
    evidence_policy.check_receipts(raw_dir, manifest)
    source = source_id(root)
    stamp = datetime.now(timezone.utc).isoformat()
    start = monotonic()
    steps = []
    code = 0
    for cwd, argv in commands(name, kind):
        label = ["python" if x == sys.executable else x for x in argv]
        actual = list(argv)
        if argv[0].startswith("../.venv/"):
            interpreter = (root / cwd / argv[0]).resolve()
            require(interpreter.is_relative_to((root / ".venv").resolve())
                    and interpreter.is_relative_to(root.resolve()), "解释器必须在项目内")
            actual[0] = str(interpreter)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1", NO_COLOR="1")
        for key in ["PYTHONPATH", "PYTHONHOME", "NODE_PATH"]:
            env.pop(key, None)
        try:
            p = subprocess.run(actual, cwd=root / cwd, capture_output=True, timeout=600, env=env)
            out, err, code = p.stdout, p.stderr, p.returncode
        except subprocess.TimeoutExpired as exc:
            out, err, code = exc.stdout or b"", (exc.stderr or b"") + b"\nTIMEOUT", 124
        except OSError as exc:
            out, err, code = b"", str(exc).encode(), 127
        prefix = kind if not steps else f"{kind}-{len(steps)+1}"
        for suffix, stream in [("stdout", out), ("stderr", err)]:
            with (raw_dir / f"{prefix}.{suffix}").open("xb") as f:
                f.write(stream)
        steps.append(dict(cwd=cwd, argv=label, exit_code=code, prefix=prefix,
                          stdout_sha256=sha256(out).hexdigest(), stderr_sha256=sha256(err).hexdigest()))
        if code:
            break
    entry = dict(started_at=stamp, duration_ms=round((monotonic()-start)*1000),
                 exit_code=code, steps=steps, source_sha256=source,
                 transformations=["ANSI", "LF", "trim", "local-paths"])
    try:
        log = reproduce(root, folder, entry)
    except (ValueError, UnicodeError):
        results[kind] = dict(result="BLOCKED", actual="原始日志须人工排查", evidence="")
        save(folder / "results.json", results)
        raise
    target = folder / "logs" / f"{kind}.txt"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(log)
    entry["delivery_sha256"] = sha256(log).hexdigest()
    evidence_policy.store_receipt(raw_dir, kind, entry)
    manifest[kind] = entry
    save(manifest_file, manifest)
    if code == 0:
        try:
            checked_count(name, kind, log)
        except ValueError:
            results[kind] = dict(result="FAIL", actual="未运行有效测试", evidence=f"logs/{kind}.txt")
            save(folder / "results.json", results)
            raise
    results[kind] = dict(result="PASS" if code == 0 else "FAIL",
                         actual=f"exit={code}, {entry['duration_ms']}ms", evidence=f"logs/{kind}.txt")
    save(folder / "results.json", results)
    require(not code, f"{kind} 退出码 {code}，请检查本轮日志")
    return f"{kind} PASS · {entry['duration_ms']}ms"


def reproduce(root, folder, entry):
    chunks = []
    for step in entry["steps"]:
        prefix = step["prefix"]
        require(re.fullmatch(r"[a-z]+(-\d+)?", prefix), "原始证据标识无效")
        chunks.append(("$ " + " ".join(step["argv"]) + "\n").encode())
        for suffix in ("stdout", "stderr"):
            path = raw_path(root, folder) / f"{prefix}.{suffix}"
            raw = path.read_bytes()
            require(sha256(raw).hexdigest() == step[suffix + "_sha256"], "原始输出不匹配")
            if raw:
                chunks.append(f"[{suffix}]\n".encode() + raw + b"\n")
    return render(root, b"".join(chunks), entry["exit_code"])


def validate(root, folder, required):
    import evidence_policy
    validate_external(root, folder)
    kinds = AUTO.intersection(required)
    if folder.parent.parent.name == "M0.4" and "api" in required:
        kinds.add("api")
    manifest = folder / "manifest.json"
    require(manifest.is_file(), "缺少自动采集清单")
    entries = load(manifest)
    evidence_policy.check_receipts(raw_path(root, folder), entries)
    require(set(entries) == kinds, "自动采集类别与任务不符")
    results = load(folder / "results.json")
    source = source_id(root)
    for kind in sorted(kinds):
        require(kind in entries, f"缺少 {kind} 自动采集记录")
        entry = entries[kind]
        expected = [(cwd, ["python" if a == sys.executable else a for a in argv])
                    for cwd, argv in commands(folder.parent.parent.name, kind)]
        require([(s["cwd"], s["argv"]) for s in entry["steps"]] == expected, "非预设命令")
        require(all(step["prefix"] == (kind if i == 1 else f"{kind}-{i}")
                    for i, step in enumerate(entry["steps"], 1)), "输出来源不符")
        require(entry["exit_code"] == 0 and all(s["exit_code"] == 0 for s in entry["steps"]),
                f"{kind} 命令未通过")
        require(entry["source_sha256"] == source, f"{kind} 测试后源码已变化")
        rel = f"logs/{kind}.txt"
        log = (folder / rel).read_bytes()
        checked_count(folder.parent.parent.name, kind, log)
        require(results[kind]["evidence"] == rel and results[kind]["result"] == "PASS"
                and results[kind]["actual"] == f"exit=0, {entry['duration_ms']}ms"
                and log == reproduce(root, folder, entry)
                and sha256(log).hexdigest() == entry["delivery_sha256"], f"{kind} 证据不一致")


def checked_count(name, kind, log):
    import verification
    if kind == "regression" and name not in LEGACY_UNIT:
        verification.frontend_count(log)
    if name.startswith("G") and kind in {"unit", "regression"}:
        require(re.search(rb"(?m)^Ran [1-9]\d* tests? in ", log), "未运行有效的 unittest 用例")
        if LEGACY_UNIT.get(name, True) and kind == "unit":
            counts = re.findall(rb"(?m)^Ran (\d+) tests? in ", log)
            require(len(counts) == 2 and all(int(n) > 0 for n in counts), "专项测试组缺失或零用例")
        if name not in {"G02", "G03"} and kind == "regression":
            require(re.search(rb"\b[1-9]\d* passed\b", log), "缺少 pytest 成功摘要")
    elif kind in {"unit", "regression"}:
        require(re.search(rb"\b[1-9]\d* passed\b", log), "未运行有效的 pytest 用例")


def collect(root, folder, filename):
    """独立导入截图或日志，不代替操作者判断业务结果。"""
    import evidence_policy as policy
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]*\.(txt|png|jpg|jpeg)", filename)
            and Path(filename).stem not in AUTO | {"api"}, "请使用独立的证据文件名")
    raw_dir = raw_path(root, folder)
    src = raw_dir / filename
    require(not src.is_symlink() and src.is_file(), "缺少本轮原始文件")
    manual = folder / "manual"
    require(not manual.is_symlink(), "外部目录不安全")
    manual.mkdir(exist_ok=True)
    validate_external(root, folder)
    index = manual / "external.json"
    entries = load(index) if index.is_file() else {}
    target = manual / filename
    require(not target.exists() and filename not in entries, "禁止覆盖已有证据")
    raw = src.read_bytes()
    output = normalize(raw, root).encode() if filename.endswith(".txt") else raw
    entries[filename] = policy.manual_entry(filename, raw, output)
    with target.open("xb") as f:
        f.write(output)
    save(index, entries)
    return "已导入 manual/" + filename + "，仍需人工复核"


def validate_external(root, folder):
    import evidence_policy as policy
    manual = folder / "manual"
    index = manual / "external.json"
    require(not manual.is_symlink() and not index.is_symlink(), "外部目录不安全")
    entries = load(index) if index.is_file() else {}
    require(isinstance(entries, dict), "外部清单格式错误")
    require({p.name for p in manual.glob("*") if p != index} == set(entries), "外部证据清单不完整")
    policy.check_images(folder, entries)
    for name, hashes in entries.items():
        require(re.fullmatch(r"[a-z0-9][a-z0-9_-]*\.(txt|png|jpg|jpeg)", name), "外部文件名非法")
        source = raw_path(root, folder) / name
        target = manual / name
        require(not source.is_symlink() and not target.is_symlink(), "外部证据不允许链接")
        raw = source.read_bytes()
        output = normalize(raw, root).encode() if name.endswith(".txt") else raw
        require(policy.manual_entry(name, raw, output) == hashes and output == target.read_bytes(),
                "外部日志或截图已变化")
