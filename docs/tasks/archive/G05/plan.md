# G05 · 让原生 Git 与任务脚本执行同一套交付检查

## 目标与排除项
通过项目级 Hook 在提交和推送前执行 G04 已有规则，阻断未验收提交、错误分支、危险文件、无证明的集成和不合法引用更新。正常链路无需重复跑完整测试。仅实现安装能力并在隔离仓库验证。真实安装、修改全局配置、GitHub 默认分支和保护规则、CI、业务功能和模板回流均不在本项授权内。

## 基线与依赖
从已同步的 develop @ 631f08c14fa0dfaa40a88a3e5913a2845ecc23fe 创建 feat/g05-git-governance。先确认 G04、M0.1 及历史任务已归档，ready 通过。全局 core.hooksPath 已配置，现有 commit-msg 还会调用 common-dir 下的同名 Hook。保持调用次序并防重复。只用 Git、Python 标准库和 Git 自带 Shell。

## 文件与权限
- scripts/git_policy.py 仅接收策略和事实，返回规则编号、拒绝原因、修复建议。不读任务文件、不启动 Git、不修改仓库。独立单测不依赖 QuietSeat。
- scripts/git_hooks.py 解析调用参数和标准输入，采集索引、引用、任务与集成证据。通过适配器对接 task.py、archive_store.py、integration.py 与 delivery.py。CLI 和 Hook 复用检查函数，避免互相调用产生递归。
- config/git-policy.json 管理可变策略。仅为 G05 预检精确增加这一文件及 .githooks 下 pre-commit、commit-msg、pre-merge-commit、pre-push 四个入口，保留其他路径限制。scripts/hooks.py 管理诊断与安装恢复。
- scripts/test_git_policy.py、scripts/test_git_hooks.py 及关联回归，AGENTS.md、README.md、docs 下 Git、Harness、交付、接手和 Hook 手册。使用 writing-plans、test-driven-development、code-review。只操作项目 .cache 内的临时仓库和模拟全局配置，禁止覆盖用户 Hook、修改真实工作树配置或操作远端。

## 顺序步骤
1. 建立本地 bare 远端、独立克隆及关联 worktree，隔离全局配置。复现原生 Git 可提交未验收变更、错误尾注和未授权引用。记录误放、正常路径和失败前后的引用。
2. 提取纯策略检查。复用 G04 规则，分别验证分支名、标题总长、中文描述、scope、Task 尾注、破坏性说明、敏感路径、编码和冲突标记。用另一组项目策略证明无任务编号和路径硬编码。策略无效时阻断，不用本次暂存的宽松规则验证自身。
3. 构建适配器，校验真实暂存 blob 和文件模式、工作树与验收快照、历史证据及禁止路径。处理重命名、删除、部分暂存、中文路径和换行符。不得帮用户暂存或还原文件。补测策略与入口自身被改动、策略首次接入以及旧工作树缺文件的行为。
4. 接通四个 Hook，验证普通提交、自动合并及 G04 的 no-commit 后显式提交。G04 在 commit 前提供绑定双亲、候选树和回归摘要的临时证明，拒绝过期或伪造范围，完成后清理。pre-push 逐行校验实际远端和所有更新，拒绝越权分支、删除、非快进、混合引用和证明失效。避免 Hook 中启动全量回归。
5. 实现 doctor、status、install --dry-run、install、uninstall、audit。安装器先发现已有 Hook 与共享配置，在隔离仓库测试本地转发、标准输入复用、去重、失败回滚、重复安装、卸载恢复、缺失运行时和多工作树。不得写全局配置或依赖可随分支任意替换的未验收入口。
6. 在真实临时仓库用原生 Git 和 task.py 分别走通正反例。检查失败不产生提交或远端引用变更。复验 G04 正常封存、合入、发布及克隆恢复，确认现有用户 Hook 仍被调用且只调用一次。
7. 同步文档和诊断说明，区分本地可绕过的检查与远端强制保护。列出后续 develop 禁强推和删除、保留双亲历史、CI 前置条件。审查差异并运行正式分轮验证。

## 验收矩阵
| 类别 | 成功条件 |
| --- | --- |
| static | python scripts/check_project.py、git diff --check、task.py preflight G05 通过，新增路径以外仍拒绝 |
| unit | task.py run G05 unit 包含独立策略测试，错误输入有稳定规则编号，正常提交及双亲集成不误拦 |
| regression | task.py run G05 regression 保留既有 23 项覆盖，新增真实 Git 测试及后端 pytest、前端类型和构建，必要时扩展固定命令和数量断言 |
| 兼容与权限 | 临时仓库安装前后行为可对照，用户全局和仓库配置不变。旧 worktree、缺失文件与多引用推送不静默绕过。可核对命令退出码、提交及远端 SHA |
| 不适用 | 不改变 UI、接口、数据库或业务流程，不运行浏览器和写库测试。交付操作仅在隔离 Git 仓库演练 |

## 停止条件
plan 后停在 PLAN_REVIEW。关键资源缺失、需新增依赖、真实安装、规则冲突或范围变化时停止确认。实施后按 testing、run、preflight、verify、review 留证，停在 ACCEPTANCE。禁止代签验收或启动其他任务。
