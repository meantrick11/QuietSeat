"""旧入口只支持只读查询，防止旧命令意外推进状态。"""

import sys
from task import Flow, ROOT

if __name__ == "__main__":
    if sys.argv[1:] not in (["status"], ["list"], ["audit"]):
        sys.exit("旧版检查入口已停用，请阅读 docs/harness.md 并使用 scripts/task.py。")
    print(Flow(ROOT).run(sys.argv[1]))
