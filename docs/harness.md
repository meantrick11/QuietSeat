# 单任务生命周期手册

G09 在第二版活动计划的计划审核与待验收摘要中按需显示[专项建议](risk-guidance.md)。不改变必测类别、状态或授权，历史归档沿用原协议。

G07 起创建的任务使用第二版计划，旧任务按原版本读取。按[计划校验规则](plan-validation.md)填写新计划。plan 通过后自动显示审批摘要，拒绝时按诊断修订。执行中用 summary 查看当前决策。

从 quietseat 根目录运行，Python 仅用标准库。任务说明见 [索引](tasks/INDEX.md)，分支与推送见 [Git 规范](git.md)。G01 是旧版已发布基线。新任务只使用 scripts/task.py。命令不安装依赖或写产品库。commit、push、integrate 是实际交付入口。create 会新建本地分支并写计划骨架。禁止批量串联命令代替人工审批。

先读 [自动证据与预检](delivery-checks.md) 和 [审核摘要约定](communication.md)。从 G03 起，测试命令由 Harness 执行，不能以手填结果代替。既有已归档任务继续使用其原始材料。

## 开始与停止点

| 当前状态 | 命令与进入条件 | 下一状态 |
|---|---|---|
| BACKLOG | ready 与 create 仅允许同步的 develop、干净工作区、无其他活动任务、前置项已归档 | PLANNING |
| PLANNING | 填写计划和必测范围后 plan，展示计划并停止 | PLAN_REVIEW |
| PLAN_REVIEW | 用户驳回用 revise，明确批准后用 start | PLANNING 或 IN_PROGRESS |
| IN_PROGRESS | 逐步记录 execution.md，执行 testing 开新证据轮次 | TESTING |
| TESTING | 固定项用 run，人工项补证，失败用 fail。预检通过后 verify | FAILED 或 PASS |
| FAILED / REWORK | retry 后修复、重测。范围有变用 revise 重新审批 | IN_PROGRESS 或 PLANNING |
| PASS | review 复核文件摘要并展示验收材料，停止。发现问题用 fail | ACCEPTANCE 或 FAILED |
| ACCEPTANCE | 用户驳回用 reject，明确通过后 accept | REWORK 或 ACCEPTED |
| ACCEPTED | 材料已封存，按 Git 规范逐路径暂存后用 commit 提交，核实 Task 尾注 | COMMITTED |
| COMMITTED | 推送同名分支，检查远端 SHA。失败保持已提交并报告阻塞 | PUSHED |
| PUSHED | 等待合入授权。integrate --check 预检，--apply 合并候选并回归 | LOCAL_MERGED |
| LOCAL_MERGED | 经发布授权后 integrate --publish 并核对远端 | PUBLISHED |
| PUBLISHED | archive 核验双亲、候选树、回归摘要与远端历史 | ARCHIVED，停止 |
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

后续任务统一从 develop 创建：先 git fetch origin，确认 develop 与 origin/develop 同步、工作区干净、前置项已归档且无活动任务。create 会创建分支和本项材料。--require 只能增加必测项。已存在的任务禁止重复创建。计划只写本项 plan.md，plan 后等待用户明确批准，再通过 start 记录原话。

## 测试与返工

G08 起，testing 在写入本轮材料前先检查交付范围、敏感内容、换行与 Git 空白。拒绝时仍在实施中，修正后重新申请开轮。此处不替代最终 preflight。regression 包含前端测试和真实后端回归，涉及测试库时先确认隔离目标及授权。

外部图片及日志先放在 .cache/harness/编号/round-NN/raw/，用 collect 编号 文件名 导入 manual/，例如 collect M7.1 smoke.png。人工 ui 的 evidence 写 manual/smoke.png。截图与自动项分开，禁止工具或人工覆盖根目录 manifest.json。旧归档仍按原轮次路径读取。

每个子命令前加 python scripts/task.py。实施期间仅允许勾选有验证依据的步骤。计划的顺序步骤按 1.、2. 连续编号。execution.md 按顺序逐行记录 `- [x] S01 动作和结果`、`- [x] S02 动作和结果`，保留原始失败、修复、复测。在 review.md 记录差异、风险及解决结果。testing <编号> 创建 evidence/round-01/，每次重测递增。固定类别用 run 采集。人工类别在 results.json 中记录 result、actual 和 evidence。详细说明写 report.md。

结果可记录 PASS、FAIL、BLOCKED、NOT_RUN。全部必测项都为 PASS 且本轮有真实非空原始文件才可 verify。不可将必测项删掉或改为 N/A。其余不适用项在计划与报告说明理由。ui 的 evidence 须为 PNG 或 JPEG，报告另附交互过程和脱敏请求。所有文本保存为 UTF-8 无 BOM、LF，日志使用 .txt，禁止引用其他轮次、临时缓存或被 Git 忽略的文件。

- 测试失败先留原始输出，再 fail <编号> --reason "真实失败原因"。retry 后修复并重新 testing。用户驳回用 reject 记录原话，再 retry。旧轮次保留摘要，不得回写。
- 缺资源时 block 和 resume 均带 --reason。审批后改计划必须先 revise 并重新 plan。实测后变更会使验收校验失败，不能跳过复测。
- 先 preflight，verify 通过再 review，发用户实际差异与复验步骤并停止。此时不再更改文件。验收后 accept 会记录用户原话、更新路线图并移动任务目录。禁止在未验收时运行。

## 交付和归档恢复

G05 起增加[共享 Git 策略和可选 Hooks](git-hooks.md)。create、commit、push、integrate 仍由 task.py 执行。安装状态与任务状态分别检查，禁止把存在 Hook 文件当成已启用。

按[Git 规范](git.md)交付。task.json 保持 ACCEPTED，目录名 archive 表示已封存。Git 与核验记录决定后续状态，状态查询不自动推送。路线图勾选只表示用户验收。

干净克隆先检出 develop 并同步 origin。使用 python scripts/task.py recover --dry-run 预览，再用 recover --apply 重建。可加任务编号只恢复单项。仅对干净且历史完整的仓库执行，先核验再写入 git-common-dir 下 quietseat/receipts。损坏回执先保留副本并调查，只有明确恢复时才替换。旧工作树私有回执不作为可信来源。G02、G03、M0.4 仅按固定交付提交和 d4cef9f 历史基线兼容，不补造新协议证据。并行开发的旧版 M0.1 仅匹配 deb8bcd，须核对重叠文档、复验并进入远端 develop 后才能恢复。其他提交不能使用旧版例外。

audit 复核本地历史和 origin/develop 跟踪引用。联网确认由 archive、recover、ready 和交付命令执行。共享缓存不改变各工作树的 HEAD。跨机只能复核 Git 中的声明和摘要，不能还原未上传的原始输出。缺缓存不得声称复查过原始日志。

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
3. 环境联调类任务（如 M0.4）仅验证 Vite → /api/health → FastAPI。真实打开 http://127.0.0.1:5173，核对 200 和页面已连接。只暂停本次启动的 API，点击重新检测，核对失败提示。恢复 API 后再次点击并核对成功。无需数据库。
4. 业务阶段按 A13 测桌面 1440×900、移动 390×844，记录加载、正常、空态、错误、重试、刷新、权限、键盘操作、控制台与网络异常。涉及预约时用两个隔离身份验证冲突、刷新及专用库结果。
5. 保存实际截图、请求方法和状态码、必要的脱敏响应、失败复测与清理结果。不得保存 Cookie、令牌、密码或无关个人浏览内容。关闭本次测试资源。
