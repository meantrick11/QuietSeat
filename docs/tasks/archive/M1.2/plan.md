# M1.2 · 独立空库初始化与 A02 实测

## 目标与排除项
在已授权的本机专用空库 quietseat_test 中按 database/README.md 执行 init.sql 与 check.sql，完成 A02：确认 9 张表、btree_gist 扩展与两条命名排斥约束，保存真实命令输出、对象清单、约束定义与版本信息。当前 quietseat_test 尚未创建，计划包含仅针对该专用库的建库步骤。排除项：不连接或修改课程库与其他既有数据库、不清库删表、不自动提权、不修改 DDL 语义（需变更先停下申请）、不进入 M1.3、不改 Harness、不把凭据写入计划、日志、证据或 Git、不自行验收提交合并。

## 基线与依赖
分支 feat/m1.2-db-init-a02，从已同步的 develop 提交 4e7ce76 经 task.py create 创建；依赖 G02、M0.1～M0.4 与 M1.1 均已归档。本机只读探测确认 psql 18.4、PostgreSQL 18.4、127.0.0.1:5432 可用 postgres 用户连接，quietseat_test 当前不存在。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
允许仅经 127.0.0.1:5432 以 postgres 用户操作专用库 quietseat_test：创建该空库、执行 database/init.sql（含 CREATE EXTENSION btree_gist）与只读 database/check.sql。凭据仅在命令环境中临时传入，不落盘、不打印。禁止连接其他数据库、禁止 DROP、TRUNCATE、DELETE 或修改全局配置；仅写 docs/tasks/active/M1.2/ 本项材料与 evidence/round-NN 证据，原始日志置于本轮缓存后导入脱敏副本；禁止修改源码、DDL、Harness、task.json，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对授权与目标：仅用临时环境变量连接 127.0.0.1:5432 的 postgres 库，确认 quietseat_test 不存在且不触碰其他库，记录 psql 与服务器版本。
2. 创建专用空库 quietseat_test 并确认无表，记录建库结果，输出与日志不得包含凭据。
3. 从仓库根目录以 ON_ERROR_STOP=1 在 quietseat_test 执行 database/init.sql，保存脱敏 stdout、stderr 与退出码。
4. 在 quietseat_test 执行只读 database/check.sql，核对 btree_gist 1 行、9 张表、两条命名排斥约束及缺失项 0 行，保存脱敏输出。
5. 运行 python scripts/check_project.py 与 git diff --check，核对变更仅限本项材料与必要文档，且仓库与证据无凭据残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 仅对 quietseat_test 建库且确认为空库，未连接或修改其他数据库，凭据未落盘 | db、人工复核 |
| AC02 | database/init.sql 在 quietseat_test 一次事务执行成功，退出码 0，含 9 张表与 btree_gist | db、人工复核 |
| AC03 | database/check.sql 输出扩展 1 行、9 张表、2 条命名排斥约束且缺失项 0 行，符合 A02 | db、人工复核 |
| AC04 | 工程检查、后端 pytest、前端类型检查与生产构建回归通过，变更仅限本项材料 | static、regression |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若连接失败、quietseat_test 非空、btree_gist 不可用、SQL 执行报错或需调整 DDL，立即保留现场并 block 或 fail，不删库、不联系其他数据库、不自动提权、不临时改脚本。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M1.3。
