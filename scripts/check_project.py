"""检查项目文件、文档引用及初始化入口。只读，不连接数据库。"""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", ".cache", "node_modules", "dist", "__pycache__", ".pytest_cache"}
PLAN = "docs/superpowers/plans/2026-12-21-quietseat.md"
required = [
    "README.md", "AGENTS.md", ".env.example", "backend/app/main.py",
    "backend/tests/test_health.py", "frontend/src/App.vue", "frontend/package.json",
    "database/init.sql", "database/check.sql", PLAN, "docs/acceptance.md",
    "docs/evidence/README.md", "docs/tasks/INDEX.md", "docs/tasks/templates/plan.md",
    "scripts/task.py", "scripts/test_task.py", "docs/harness.md", "docs/qoder.md",
]
errors = []


def check(condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


for name in required:
    check((ROOT / name).is_file(), f"缺少 {name}")

count = 0
for directory, folders, files in ROOT.walk():
    folders[:] = [name for name in folders if name not in SKIP]
    for name in files:
        path = directory / name
        if path.suffix not in {".md", ".sql", ".py", ".vue", ".ts", ".json", ".html"} and name not in {
            ".env.example", ".gitignore", ".editorconfig", ".gitattributes",
            "requirements.txt", "requirements-dev.txt",
        }:
            continue
        count += 1
        data = path.read_bytes()
        check(not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data, f"编码或换行 {path}")
        body = data.decode("utf-8")
        if path.suffix == ".json":
            json.loads(body)
        if path.suffix == ".md":
            for ref in re.findall(r"\]\(([^)]+)\)", body):
                if "://" not in ref:
                    check((directory / ref.split("#")[0]).exists(), f"断链 {path.name} -> {ref}")

if not errors:
    plan = (ROOT / PLAN).read_text(encoding="utf-8")
    cases = (ROOT / "docs/acceptance.md").read_text(encoding="utf-8")
    for stage in range(10):
        check(f"## M{stage}　" in plan and f"M{stage}.1 " in plan, f"缺少阶段 M{stage}")
    for index in range(1, 21):
        check(cases.count(f"| A{index:02} |") == 1, f"用例编号异常 A{index:02}")
    sql = (ROOT / "database/init.sql").read_text(encoding="utf-8")
    includes = re.findall(r"^\\ir\s+(\S+)", sql, re.MULTILINE)
    check(includes[:2] == ["01_schema.sql", "02_constraints.sql"], "SQL 顺序错误")
    for name in includes:
        check((ROOT / "database" / name).is_file(), f"缺少 SQL {name}")

if errors:
    sys.exit("\n".join(errors))
print(f"OK: {count} files, 10 stages, 20 cases, local links and SQL includes")
