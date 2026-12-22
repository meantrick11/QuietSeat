# Qoder 接手 QuietSeat

在本地 quietseat 根目录打开，当前集成基线为 develop，整合提交 d4cef9f。先读 AGENTS.md、docs/harness.md、docs/delivery-checks.md、docs/communication.md、docs/git.md 和 docs/dependencies.md；不清理未跟踪文件，不改写其他工作树。

## 只读复核
每轮先运行 git status --short --branch、python scripts/check_project.py、python scripts/task.py status、python scripts/task.py audit 和 python scripts/task.py summary；按当前计划与证据记录核对状态与分支。测试仅在项目 .cache 的隔离环境中运行，不推送真实远端，不改状态，不安装或写库。

## 新任务与停止点
仅通过 python scripts/task.py create 从已同步的 develop 创建下一项任务分支。写 docs/tasks/active/编号/plan.md，运行 plan 后停在 PLAN_REVIEW 等用户批准。实施按批准步骤，测试由 task.py run 采集，preflight 后按 verify、review 保存分轮证据，停在 ACCEPTANCE 等用户验收；未获明确验收禁止提交、推送、归档或开始下一项。用户验收后按 docs/git.md 提交并仅推送同名任务分支，核对远端 SHA 后 archive，报告链接并停止。
