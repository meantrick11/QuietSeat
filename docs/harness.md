# 单任务生命周期手册

从 quietseat 根目录运行，Python 仅用标准库。任务说明见 [索引](tasks/INDEX.md)，分支与推送见 [Git 规范](git.md)。G01 是旧版已发布基线。新任务只使用 scripts/task.py。命令不执行安装、产品写库、提交、推送或合并。create 会新建本地分支并写计划骨架。禁止批量串联命令代替人工审批。

## 开始与停止点

| 当前状态 | 命令与进入条件 | 下一状态 |
|---|---|---|
| BACKLOG | create 仅允许已发布基线、干净工作区、无其他活动任务、前置项已归档 | PLANNING |
| PLANNING | 填写计划和必测范围后 plan，展示计划并停止 | PLAN_REVIEW |
| PLAN_REVIEW | 用户驳回用 revise，明确批准后用 start | PLANNING 或 IN_PROGRESS |
| IN_PROGRESS | 逐步记录 execution.md，执行 testing 开新证据轮次 | TESTING |
| TESTING | 必测失败用 fail，全部通过后 verify | FAILED 或 PASS |
| FAILED / REWORK | retry 后修复、重测。范围有变用 revise 重新审批 | IN_PROGRESS 或 PLANNING |
| PASS | review 复核文件摘要并展示验收材料，停止。发现问题用 fail | ACCEPTANCE 或 FAILED |
| ACCEPTANCE | 用户驳回用 reject，明确通过后 accept | REWORK 或 ACCEPTED |
| ACCEPTED | 已准备归档，按 Git 规范逐路径提交，核实 Task 尾注 | COMMITTED |
| COMMITTED | 推送同名分支，检查远端 SHA。失败保持已提交并报告阻塞 | PUSHED |
| PUSHED | archive 实查 origin、基线、提交与证据，写本机回执 | ARCHIVED，停止 |
| 实施前或进行中 | block 记录阻塞，resume 提供恢复依据 | BLOCKED → 原状态 |
| 验收前 | 用户明确要求后 cancel，保留资料，禁止自动清理工作区 | CANCELLED |

验收和计划审批都须真实用户授权。--reason 记录原话和系统时间，批准、验收、取消须含精确任务编号。工具只验证格式、控制正常流程和检测差异，不能认证聊天身份、辨别伪造的截图或阻止直接编辑文件。不得擅自代填。验收时使用明确肯定语句。取消后先与用户确认未提交成果如何保留，禁止自动覆盖。

## 常用指令

每次接手运行 git status -sb、python scripts/check_project.py 和以下只读命令。audit 校验历史、目录、必测项、分支、归档及路线图一致性。list 列出业务积压与已建任务。出现待核验记录时先处理交付。

```powershell
python scripts/task.py status
python scripts/task.py list
python scripts/task.py audit
```

以下为 M0.4 示例，每条命令在对应时机单独执行。G02 发布并归档、用户明确指示后才开始。先 git fetch origin，在本地已同步的前置分支运行 create。不要提前手建分支。--require 用于追加必测类别，不允许删减默认项。

```powershell
python scripts/task.py create M0.4 --branch chore/m0.4-local-setup --require unit integration e2e
```

只写 docs/tasks/active/M0.4/plan.md，逐项补充目标、非目标、分支、基线、授权、步骤、用例、命令、预期、风险和拟用技能。运行 python scripts/task.py plan M0.4 后展示并停下。用户明确批准后方可执行 start M0.4 --reason "用户原话"。禁止把示例、路线图或旧任务的批准当成本次授权。

## 测试与返工

每个子命令前加 python scripts/task.py。实施期间仅允许勾选有验证依据的步骤。计划的顺序步骤按 1.、2. 连续编号。execution.md 按顺序逐行记录 `- [x] S01 动作和结果`、`- [x] S02 动作和结果`，保留原始失败、修复、复测。在 review.md 记录差异、风险及解决结果。testing M0.4 创建 evidence/round-01/，每次重测递增。填写 report.md 及 results.json。每项示例为：

```json
{"static":{"result":"PASS","actual":"类型检查退出码 0","evidence":"typecheck.txt"}}
```

结果可记录 PASS、FAIL、BLOCKED、NOT_RUN。全部必测项都为 PASS 且本轮有真实非空原始文件才可 verify。不可将必测项删掉或改为 N/A。其余不适用项在计划与报告说明理由。ui 的 evidence 须为 PNG 或 JPEG，报告另附交互过程和脱敏请求。所有文本保存为 UTF-8 无 BOM、LF，日志使用 .txt，禁止引用其他轮次、临时缓存或被 Git 忽略的文件。

- 测试失败先留原始输出，再 fail M0.4 --reason "真实失败原因"。retry 后修复并重新 testing。用户驳回用 reject 记录原话，再 retry。旧轮次保留摘要，不得回写。
- 缺资源时 block 和 resume 均带 --reason。审批后改计划必须先 revise 并重新 plan。实测后变更会使验收校验失败，不能跳过复测。
- verify 通过再 review，发用户实际差异与复验步骤并停止。此时不再更改文件。验收后 accept 会记录用户原话、更新路线图并移动任务目录。禁止在未验收时运行。

## 交付和归档恢复

使用 [Git 规范](git.md) 将验收后的归档目录、路线图和业务改动放入同一个直接基于任务起点的提交。提交前后分别运行 audit。推送同名开发分支，运行 python scripts/task.py archive M0.4。失败时保留原提交并定位网络、分支、SHA、工作区或证据问题，不得补造空提交。成功后提供提交链接并停止。

版本库内 task.json 截止在 ACCEPTED。COMMITTED 从 Git 提交推导，PUSHED 使用本地远端跟踪引用作为提示，archive 必须联网核对真实远端 SHA 才会写入 .git/quietseat/编号.json。归档后该目录的后续改动会被 audit 拒绝。干净克隆不会携带回执，需在干净工作区对已有归档逐项重跑 archive，保留任务分支以供核验。禁止凭目录名或历史口头确认跳过核对。

## 全局技能选择

先检查当前 Agent 可用的全局技能目录或注册表，打开匹配技能的 SKILL.md，记录名称、用途及限制，不保存机器绝对路径。全局技能不属于项目依赖，不复制、不自动安装。缺少必需技能时报告阻塞，替代方案须说明差异并获确认。技能不得自行授权安装、提交、分派或越过停止点。

| 时机 | 优先技能 | 应留下的结果 |
|---|---|---|
| 计划前 | writing-plans，需求不清时 brainstorming | 单项计划和明确排除项 |
| 业务代码 | tdd 或 test-driven-development | 可复现失败、最小实现、通过和回归 |
| 故障 | systematic-debugging | 根因、最小复现、修复验证 |
| 真实浏览器交互 | ego-browser | 实际点击路径、请求与页面结果、截图 |
| 交付前 | code-review，适用时 project-process-record | 按风险排序的审查记录和证据索引 |

## 测试矩阵

计划阶段逐类写明适用性。未运行、失败、环境阻塞、不适用、通过必须区分。必测项不能改为不适用。所有代码变更都需差异复核和相关回归。

- 文档或规则变更执行 python scripts/check_project.py，核对链接、相互引用、正反例与 Git 忽略结果。
- 后端先运行失败用例，再用项目 .venv 运行目标测试和完整 pytest。核对权限、输入边界、异常响应和事务回滚。
- 数据库在授权专用库中复测 DDL、合法与非法写入、排斥约束及并发，记录 SQL、行数和错误类型。SQLite 和模拟数据访问不能替代 PostgreSQL 实测。
- 前端执行项目内类型检查和构建。凡影响用户可见流程的前端、API、代理、权限或跨层改动，须在可用界面上做真实浏览器联调。页面尚未实现时仅报告已验证的层次，不能宣称端到端通过。
- 复查 git status --short --branch、git diff --check、git diff。未跟踪文件逐个阅读，不能把空 diff 当无变更。记录风险、未覆盖范围、实际回退方法。禁止删除失败输出掩盖历史。

## ego-browser 实测

1. 读取全局 ego-browser/SKILL.md，先运行 ego-browser skill，完整读到末尾标识，再按本机实际指南操作。工具不可用时不伪造结果、不自动安装。
2. 只使用项目测试账号和独立标签页。前后端仅监听回环地址，记录本次启动的进程与端口。不得清空全局浏览器数据或停止其他人的服务。
3. M0.4 仅验证 Vite → /api/health → FastAPI。真实打开 http://127.0.0.1:5173，核对 200 和页面已连接。只暂停本次启动的 API，点击重新检测，核对失败提示。恢复 API 后再次点击并核对成功。无需数据库。
4. 业务阶段按 A13 测桌面 1440×900、移动 390×844，记录加载、正常、空态、错误、重试、刷新、权限、键盘操作、控制台与网络异常。涉及预约时用两个隔离身份验证冲突、刷新及专用库结果。
5. 保存实际截图、请求方法和状态码、必要的脱敏响应、失败复测与清理结果。不得保存 Cookie、令牌、密码或无关个人浏览内容。关闭本次测试资源。
