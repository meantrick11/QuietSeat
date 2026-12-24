# M1.1 · 数据库结构与完整性设计核验

## 目标与排除项
核验并最小完善 database/ 下 9 张表的 DDL、两条 GiST 排斥约束、初始化顺序、只读核验脚本与说明，确保静态设计覆盖 R02、R04 与 A02～A04 的数据库假设：补充 reservations 的 check_out_time 不早于 start_time 约束，补齐 check.sql 对 btree_gist 扩展、9 张表、两条命名排斥约束及缺失对象的只读核验，更新 README 说明；将 quietseat-m0-review 的 M0 阶段验收文档同步到本分支。排除项：不连接数据库、不建库、不写库、不安装依赖、不启动服务或浏览器、不修改 Harness、不安装 Git Hooks、不改既有归档证据、不进入 M1.2/M1.3、不把静态核对当作 A02～A04 实测证据、不为制造改动重写已有合理设计。

## 基线与依赖
分支 feat/m1.1-schema-design，从已同步的 develop 提交 6217bc9 经 task.py create 创建；依赖 G02、M0.1、M0.2、M0.3、M0.4 均已归档，create 事件已记录用户对 M0 阶段的验收原话。已有 DDL、约束与文档作为基线复用；跨阶段以已验收的 M0 文档为准。按执行手册技能路由：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不赋予写库、安装或交付权限。

## 文件与权限
仅读取 database/、docs/、backend/、frontend/ 与 quietseat-m0-review 工作树；仅写入 database/01_schema.sql、02_constraints.sql、init.sql、check.sql、README.md，README.md、docs/evidence/README.md、docs/milestones/README.md、docs/milestones/M0.md、docs/superpowers/plans/2026-12-21-quietseat.md 中与 M0 验收同步相关的段落，以及 docs/tasks/active/M1.1/ 本项材料与 evidence/round-NN 证据。禁止修改 quietseat-m0-review 工作树、源码、依赖、Harness、task.json 与旧归档证据，禁止连接数据库、直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 只读核对 quietseat-m0-review 的 M0 验收单与 README、证据索引、里程碑说明、路线图改动，记录需同步文件与内容，不修改该工作树。
2. 逐表核对 9 张表的主键、唯一、外键、CHECK 与两条 GiST 排斥约束，对照 R02、R04 与 A02～A04，列出缺陷与最小修复项。
3. 修改 database/01_schema.sql 增加 check_out_time 不早于 start_time 的约束；完善 database/check.sql 对 btree_gist 扩展、9 张表与两条命名排斥约束的只读核验；复核 init.sql 与 02_constraints.sql 加载顺序。
4. 更新 database/README.md 的结构说明与待数据库验证假设，并将第 1 步核对的 M0 阶段验收文档原样同步到本分支对应文件。
5. 运行 python scripts/check_project.py 与 git diff --check，核对变更仅限计划范围、文档链接有效、未连接或写入数据库。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 9 张表的键、外键、CHECK 与两条命名排斥约束完整覆盖 R02、R04，无已知语义缺口 | 人工复核、static |
| AC02 | 新增 check_out_time 不早于 start_time 约束与 check.sql 扩展、表、约束核验，改动最小且保留已有合理设计 | 人工复核、static |
| AC03 | init.sql 与 02_constraints.sql 加载顺序正确，database/README.md 与待库验证假设同步更新 | static、人工复核 |
| AC04 | M0 阶段验收文档与 quietseat-m0-review 只读来源内容一致，文档链接无断链 | static、人工复核 |
| AC05 | 工程检查、后端 pytest、前端类型检查与生产构建回归通过，未连接或写入数据库 | regression |

## 停止条件
本任务不涉及界面、API 或浏览器交互，不做真实浏览器联调；M1.1 的必测范围为 static 与 regression，db 不在本轮（无写库授权，A02～A04 由 M1.2、M1.3 在专用库实测），全部必测项须为 PASS 且证据为本轮真实非空文件。实施步骤完成后按生命周期执行 testing、run、preflight、verify、review，这些属于测试与交付环节而非实施步骤。发现 DDL 约束语义争议、需超出上述最小修复范围、文档来源不一致或环境缺失时保留现场并 fail、block 或申请 revise，不跳过、不放宽断言、不手填结果、不临时扩大改动。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M1.2 或其他任务。
