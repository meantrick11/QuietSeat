"""预览或经授权后准备 Windows 本地依赖，默认不下载、不写文件。"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend"
VENV = ROOT / ".venv"
PYTHON = VENV / "Scripts/python.exe"
CACHE = ROOT / ".cache"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="仅在获得安装授权后使用")
    args = parser.parse_args()
    locations = {
        "PIP_CACHE_DIR": CACHE / "pip",
        "npm_config_cache": CACHE / "npm",
        "TEMP": CACHE / "tmp",
        "TMP": CACHE / "tmp",
        "TMPDIR": CACHE / "tmp",
        "PLAYWRIGHT_BROWSERS_PATH": CACHE / "browsers",
    }
    for path in [VENV, PYTHON, WEB, WEB / "node_modules", *locations.values()]:
        if not path.resolve().is_relative_to(ROOT):
            raise SystemExit(f"拒绝外部目录 {path}")
    env = os.environ.copy()
    for key in list(env):
        if key.upper().startswith(("PIP_", "NPM_CONFIG_")) or key.upper() in {
            "PYTHONHOME", "PYTHONPATH", "NODE_PATH", "VIRTUAL_ENV",
        }:
            del env[key]
    env.update({key: str(path) for key, path in locations.items()})
    env.update(PYTHONNOUSERSITE="1", PIP_CONFIG_FILE=os.devnull, npm_config_global="false")
    if args.install:
        for path in set(locations.values()):
            path.mkdir(parents=True, exist_ok=True)

    def run(*cmd):
        print(subprocess.list2cmdline(cmd), flush=True)
        if args.install:
            subprocess.run(cmd, cwd=ROOT, env=env, check=True)

    if not PYTHON.exists():
        if VENV.exists():
            raise SystemExit("已有不完整的 .venv，请先核查，禁止覆盖")
        run(sys.executable, "-I", "-m", "venv", VENV)
    run(PYTHON, "-I", "-c",
        "import sys,pathlib; p=pathlib.Path(sys.prefix).resolve(); "
        "sys.exit(0 if p==pathlib.Path('.venv').resolve() and sys.prefix!=sys.base_prefix "
        "and not any('site-packages' in i and not pathlib.Path(i).resolve().is_relative_to(p) "
        "for i in sys.path) else 'Invalid venv')")
    run(PYTHON, "-m", "pip", "--require-virtualenv", "--cache-dir", CACHE / "pip",
        "install", "-r", "backend/requirements-dev.txt")
    run(PYTHON, "-m", "pip", "check")
    mode = "ci" if (WEB / "package-lock.json").exists() else "install"
    run("npm.cmd", "--prefix", WEB, "--cache", CACHE / "npm", mode, "--no-audit", "--no-fund")


if __name__ == "__main__":
    main()
