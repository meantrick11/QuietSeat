# 代码审查

- 差异范围：仅修改 README.md、docs/evidence/README.md、docs/git.md、docs/harness.md、docs/qoder.md、docs/tasks/INDEX.md 六个文档，补齐 develop 基线、归档状态与 Harness 规则表述；未改动 AGENTS.md、.env.example、.gitignore、.gitattributes、.editorconfig、docs/dependencies.md、scripts/、backend/、frontend/、database/、路线图或任何已归档证据。
- 已满足项核对：README 的 bootstrap、API 与 Vite 启动及验证命令与实际工程一致；AGENTS 与新版 Harness 的 run/preflight/verify/review 和验收后推送归档流程无矛盾；.env.example 仅含空白 DATABASE_URL 与 TEST_DATABASE_URL 且无敏感信息；忽略规则、属性、编辑器配置及依赖缓存隔离约定有效。
- 验证结果：python scripts/check_project.py 通过（含文档链接与 SQL 引用）；git diff --check 退出码 0；Harness 17 项 unittest 全部通过；依赖环境 pip check 与 npm ls 正常，未安装、升级或修改依赖。
- 风险等级：低。风险仅限文档表述与实际流程偏差，通过 check_project、逐文件差异核对与人工复验控制。
- 返工处置：首轮 review 后复跑 check_project 发现 round-01 report.md 两处证据链接缺少 logs/ 前缀。经用户驳回并在 reject 封存前仅修正该两处链接（修改前后 SHA-256 记录于 execution.md），check_project 恢复通过；round-01 已封存，按 reject → retry 生成 round-02 全量复测 static/regression，计划范围与文档内容未变。round-02 自动采集 static/regression 均 PASS，check_project 通过，未发现新问题。
- 未覆盖情形与边界：本任务不改业务代码、数据库或运行服务，未连接数据库、未启动浏览器或服务、未提交推送；M0.1 归档交付在用户验收后按手册执行。M0.2～M0.3 与其他阶段仍待逐项验收。
