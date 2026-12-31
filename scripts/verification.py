"""测试执行策略。独立于任务状态、证据目录和 Git。"""
import json
from pathlib import Path
import re
import subprocess
import sys


def frontend_files(root):
    # 与 package.json 的显式列表双向核对，不执行项目传入的 shell 字符串。
    entry = json.loads((root / "package.json").read_text("utf8"))["scripts"]["test"].split()
    if entry[:3] != ["node", "--experimental-strip-types", "--test"]:
        raise ValueError("前端测试入口已变化，请复核执行策略")
    files = entry[3:]
    discovered = {p.relative_to(root).as_posix() for p in (root / "tests").rglob("*")
                  if p.is_file() and re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", p.name)}
    if not discovered or len(files) != len(set(files)) or set(files) != discovered:
        raise ValueError(f"前端测试清单为空、重复或不匹配：{sorted(discovered ^ set(files))}")
    if any(not (root / f).resolve().is_relative_to(root.resolve()) for f in files):
        raise ValueError("测试文件指向工程外")
    return files


def frontend_count(raw):
    fields = re.findall(rb"(?m)^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\r?$", raw)
    counts = {k: int(v) for k, v in fields}
    if (len(fields) != 6 or set(counts) != set(b"tests pass fail cancelled skipped todo".split())
            or not counts[b"tests"] or counts[b"tests"] != counts[b"pass"]
            or any(counts[k] for k in b"fail cancelled skipped todo".split())):
        raise ValueError("前端测试数量、通过或跳过状态异常")
    # Node 可把空文件当作一个通过的子测试。
    if re.search(rb"(?m)^# Subtest: tests[/\\].*\.(?:test|spec)\.[cm]?[jt]sx?\r?$", raw):
        raise ValueError("存在未注册用例的前端测试文件")
    return counts[b"pass"]


def check_step(argv, raw):
    if "unittest" in argv and not re.search(rb"(?m)^Ran [1-9]\d* tests? in ", raw):
        raise ValueError("未运行有效的 unittest 用例")
    if "pytest" in argv and not re.search(rb"\b[1-9]\d* passed\b", raw):
        raise ValueError("pytest 缺少通过用例")
    if "../scripts/verification.py" in argv:
        frontend_count(raw)


if __name__ == "__main__":
    try:
        files = frontend_files(Path.cwd())
        result = subprocess.run(["node", "--experimental-strip-types", "--test",
                                 "--test-reporter=tap", *files],
                                stdout=subprocess.PIPE, timeout=480)
        sys.stdout.buffer.write(result.stdout)
        if result.returncode:
            sys.exit(result.returncode)
        frontend_count(result.stdout)
    except (KeyError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
