# Qoder 接手 QuietSeat

打开本地 finalwork/quietseat 根目录。G01 已推送。G02 验收前仅存在于本地 feat/g02-task-lifecycle。不要重新克隆、清理未跟踪文件或切换分支。以下提示词按当前状态逐条使用，禁止一次执行多段。

## 第一条 · 只读复核 G02

```text
接手 QuietSeat，仅复核 G02，禁止修改任务状态或开始其他任务。
先读根目录 AGENTS.md、README.md、docs/harness.md、docs/git.md、docs/tasks/INDEX.md 及 docs/tasks/active/G02/ 的计划、执行记录、审查、task.json 和各轮证据。
核对 git status -sb、git remote -v、git diff --check 及未跟踪文件。当前分支必须是 feat/g02-task-lifecycle，基线为 4615cbb，origin 为 meantrick11/QuietSeat。异常立即停止。
执行 python scripts/check_project.py、python scripts/task.py status、python scripts/task.py audit 和 python -m unittest discover -s scripts -p test_task.py -v。测试仅允许在项目 .cache 下使用隔离本地仓库，不得向真实远端推送。
独立审查审批、单任务、步骤、必测项、返工留证、变更失效、归档恢复与 Git 边界。逐项报告实测结果、风险和用户复验步骤。若与交接记录不符，说明差异。禁止代我验收、改代码、写库、安装、提交、推送或开始 M0.4。报告后停止。
```

## 第二条 · 用户确认 G02 后再发送

```text
我验收 G02。先确认 G02 处于 ACCEPTANCE 且审查版本未变。执行 python scripts/task.py accept G02 --reason "我验收 G02"。按照 docs/git.md 审核并逐路径暂存本项文件，运行 audit 和暂存差异检查，使用中文 Conventional Commit 和 Task: G02 尾注提交。仅推送 origin 同名 feat/g02-task-lifecycle 分支。核对远端 SHA 后运行 python scripts/task.py archive G02，确认归档回执、干净工作区和无活动任务。报告链接后停止。若检查失败保留现场，禁止强推、合并和开下一项。
```

## 第三条 · 归档后只准备 M0.4 计划

```text
只规划 M0.4。阅读 AGENTS.md、docs/harness.md、docs/dependencies.md 和路线图，检查 Git、远端、前置归档与活动任务。运行 git fetch origin。读取全局 writing-plans 和 ego-browser 指南。仅在已核验的 G02 分支上运行 python scripts/task.py create M0.4 --branch chore/m0.4-local-setup --require unit integration e2e。
填写 docs/tasks/active/M0.4/plan.md，按 1. 2. 连续列出项目内隔离安装、构建、pytest、真实浏览器连接成功、断开和恢复、回归与证据步骤。写明单独授权项，运行 python scripts/task.py plan M0.4，展示计划并停在 PLAN_REVIEW。禁止安装、写库、启动服务、改业务、提交或推送。
```

## 后续短指令

- 批准实施：“批准 M0.4 计划，允许在项目内按既有清单安装并启动回环测试服务。按手册逐步执行，真实联调后提交验收材料并停止。禁止写库。”
- 返工：“M0.4 验收不通过，请按本次反馈在原分支 reject、retry，保留原轮次再复测，等待重新验收。”
- 验收：“我验收 M0.4。按手册 accept，提交并推送同名分支，核实 archive 后停止。”
