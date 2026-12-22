# M0.1 · 项目基线核验与文档缺口补齐

## 目标与排除项
对 develop 基线 d4cef9f 上已有 G01/G02/G03/M0.4 成果做只读盘点，复用已有实现，仅补齐与当前工程、运行方式或新版 Harness 不一致的文档缺口。不重复初始化项目，不修改业务代码、依赖清单、Harness 实现、数据库脚本或已封存证据，不安装或升级依赖，不启动服务，不提交或推送，不开始 M0.2。

## 基线与依赖
任务分支 chore/m0.1-project-baseline，从 develop d4cef9f2d73bd7d18515af825e3d1125632fb358 创建，远端目标为 origin/chore/m0.1-project-baseline；G02/G03/M0.4 已归档且无活动任务。使用项目已有 Python 3.13.5、Node v24.22.1、.venv、frontend/node_modules 与项目内 .cache；无新增依赖。计划前使用 writing-plans，交付前使用 code-review；本任务为文档与规则核对，不需要 UI 浏览器或数据库技能。

## 已有成果与缺口盘点
已满足、不重复建设也不修改：
- README 的本地启动与验证命令、目录说明和实际工程一致：bootstrap.py 预览命令使用项目内 .venv、.cache/pip、.cache/npm；API 入口与健康响应符合描述；前端 dev/build/typecheck 脚本与 Vite 代理配置一致。
- AGENTS.md 与新版 docs/harness.md、docs/delivery-checks.md、docs/communication.md 在单任务流程、run 自动采集、preflight/verify/review、验收后推送归档、权限边界上无矛盾。
- .env.example 仅含空白的 DATABASE_URL 与 TEST_DATABASE_URL，无真实凭据，已被 Git 跟踪且格式正确。
- .gitignore 实际忽略 .env、.env.*（保留 .env.example）、.venv、.cache、node_modules、dist；.gitattributes 统一文本 LF 并标记二进制；.editorconfig 与 UTF-8/LF 及 2/4 空格约定一致。
- docs/dependencies.md 的隔离目录约定与 bootstrap.py 一致；现有 .venv、node_modules、package-lock.json、.cache 在 develop 上完好。
- docs/git.md 已具备 Conventional Commits、scope、Task 尾注、逐路径暂存、远端 SHA 核对、禁止强推、禁止推送 main/master 等主干规范。

存在缺口、计划最小修改：
- docs/qoder.md 仍指向 quietseat-g03 旧工作树与 G03 复核提示，与 develop 基线不符。
- docs/evidence/README.md 仍记录旧 chore/bootstrap 状态、30 个文件、依赖未安装与 M0 待联调，和当前 develop 基线及 M0.4 已归档事实冲突，导致 README 的验证状态链接失真。
- README.md 未标明 develop 为当前集成基线及新任务经 task.py create 从 develop 衔接；当前进度仍笼统写为 M0 初始化中。
- docs/git.md 缺少 develop 集成基线与任务分支衔接说明，且仍要求新任务位于已验收归档的前置任务分支；示例仍固定使用已归档 M0.4。
- docs/harness.md 通用流程仍以 M0.4 作为固定示例，未明确 develop 作为干净已同步前置基线的 create 条件。
- docs/tasks/INDEX.md 仍写 G02 起的治理任务，未涵盖业务任务入口。

需要验证、实施期实测记录：
- 用 git check-ignore 抽样确认 .env/.env.local 被忽略、.env.example 与 package-lock.json 被跟踪，.venv/.cache/node_modules/dist 被忽略。
- 用项目 .venv 运行后端 pytest、用项目 node_modules 运行类型检查与构建，证明现有依赖环境仍可用；不安装或升级。
- 用 python scripts/check_project.py 验证文档链接、编码、路线图与 SQL 引用。
- 用新版 task.py 的 run/preflight/verify 验证自动证据采集与归档状态识别，不手工填写机器检查 PASS。

## 文件与权限
仅计划修改以下文档，实施前须获用户批准：
- README.md：更新当前进展与 develop 基线衔接表述，保持启动和验证命令不变。
- docs/evidence/README.md：更新当前状态为 develop 基线及 G02/G03/M0.4 已归档，保留 G01 历史链接。
- docs/git.md：补充 develop 集成基线与后续任务分支规则，将推送与归档示例改为通用任务占位，保留既有主干规范。
- docs/harness.md：明确从 develop 创建任务的前置条件，通用化流程中的 M0.4 固定示例。
- docs/qoder.md：改为 develop 基线接手与只读检查提示，不保存机器绝对路径。
- docs/tasks/INDEX.md：修正任务索引中过窄的治理任务表述。

不改动 AGENTS.md、.env.example、.gitignore、.gitattributes、.editorconfig、docs/dependencies.md、scripts/、backend/、frontend/、database/、路线图及任何已归档证据。本任务只允许在批准后编辑上述文档、运行只读检查及 task.py 的证据命令；禁止安装/升级依赖、写库、启动服务、提交、推送、合并和改动其他工作树。回退方法：仅按已修改文档逐路径 git diff 核对并由 develop 基线恢复，不重写历史。

## 顺序步骤
1. 复核 develop 基线与既有成果：运行 task.py status/audit/list、git status、依赖版本与 bootstrap 预览、git check-ignore 抽样，记录盘点结论和已满足项到 execution.md。
2. 复现文档缺口：只读检索 README、docs/evidence/README.md、docs/git.md、docs/harness.md、docs/qoder.md、docs/tasks/INDEX.md 中的陈旧基线、旧工作树、M0.4 固定示例和不一致状态，再逐个文件做最小文档修改。
3. 验证文档变更：运行 python scripts/check_project.py 与 git diff --check，检查修改仅限计划清单、未触碰业务代码/依赖/Harness/已归档证据，并运行 Harness 全量 unittest 作为补充回归，填写 execution.md 与 review.md。

## 验收矩阵
实施完成后进入 Harness 证据阶段：运行 python scripts/task.py testing M0.1 创建 round-01，依次运行 python scripts/task.py run M0.1 static 与 python scripts/task.py run M0.1 regression，由固定命令自动生成 results.json、manifest.json、logs/ 与项目缓存原始输出；填写 report.md，不手填自动项 PASS；运行 preflight M0.1，按 verify → review 顺序保存分轮证据并停在 ACCEPTANCE 等待用户验收。以上流程属任务工具阶段，不计入 execution.md 的 S01～S03 实施步骤。
- static（必测，自动）：入口为 python scripts/task.py run M0.1 static，固定执行工程检查；预期退出码 0、文档链接/编码/SQL 引用检查通过；证据为工具写入的 results.json、manifest.json、logs/static.txt 及对应原始缓存。
- regression（必测，自动）：入口为 python scripts/task.py run M0.1 regression，固定依次执行工程检查、项目 .venv 后端 pytest、项目内 vue-tsc 类型检查与 Vite 构建；预期退出码 0、pytest 至少 1 passed、类型检查与构建成功；证据为工具写入的 results.json、manifest.json、logs/regression.txt 及对应原始缓存。
- unit 与 build：由 regression 固定链路覆盖，不另设必测项；若用户追加必测类别再按新版 Harness 规则调整。
- integration、api、db、ui、e2e：本任务只修改文档，不改后端路由、前端页面、代理、依赖、数据库脚本或运行服务，无对应行为变更，不适用；按手册在报告说明理由，不改写必测项。
- 人工复核：检查 git diff --check、逐文件阅读修改差异、确认未修改禁改路径与封存证据；人工结论不替代自动项工具采集结果。

## 停止条件
盘点发现超出上述文档范围、依赖环境缺失、自动采集失败、源码或计划变化、证据或预检异常时立即停止并保留现场，不跳过或放宽断言；计划需变更先 revise 重新审批。技术验证 PASS 后只报告待用户验收并停止，未获用户明确验收禁止 commit、push、archive 或开始 M0.2；验收后按 docs/git.md 提交并推送同名分支，核对远端 SHA 后归档。
