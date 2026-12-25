# M1.3 · 完整性约束测试

## 目标与排除项
新建 database/tests/integrity.sql，在已初始化的专用库 quietseat_test 的单个可回滚事务内构造两用户、两座位与测试房间，使用独立保存点或异常块验证 A03 与 A04 的正反用例，并确保任一意外成功或异常类型不符都使脚本失败、测试数据全部回滚。同步 database/README.md 的执行说明。排除项：不连接或修改其他数据库、不清库删表、不修改 DDL 约束定义（需变更先停下申请）、不改既有证据与 Harness、不进入 M1.4、不自行验收提交合并。

## 基线与依赖
分支 feat/m1.3-integrity-tests，从已同步的 develop 提交 34548aa 经 task.py create 创建；依赖 G02、M0.1～M0.4、M1.1、M1.2 均已归档；M1.2 已在 quietseat_test 完成 9 表、btree_gist 与两条排斥约束的 A02 初始化。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
仅允许读取现有脚本与文档，写入 database/tests/integrity.sql、database/README.md 的测试说明段落及 docs/tasks/active/M1.3/ 本项材料与 evidence/round-NN 证据。允许在 127.0.0.1:5432 的 quietseat_test 内执行仅限事务回滚的读写测试，凭据仅临时传入且不落盘；禁止连接其他数据库、禁止 DROP、TRUNCATE、DELETE、持久化写入、修改 DDL 或全局配置，禁止修改 Harness、task.json，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 对照 R02、R04 与 A03、A04 明确正反用例、预期 SQLSTATE 与约束名，固定测试日期与时段并确认仅操作 quietseat_test。
2. 新建 database/tests/integrity.sql：单事务构造两用户两座位，用保存点或异常块验证 A03 唯一、外键、CHECK 与合法对照，以及 A04 座位冲突、用户冲突、相邻成功、取消后重订，异常类型不符或意外成功即报错。
3. 脚本末尾回滚事务并只读核对测试数据残留为 0，任何意外保留数据使脚本失败，确保重复执行不残留。
4. 更新 database/README.md 的 integrity.sql 执行命令、期望结果、回滚语义与失败判定，不改变既有建库说明含义。
5. 在 quietseat_test 以 ON_ERROR_STOP=1 试运行 integrity.sql，确认退出码 0 且测试记录已回滚；运行 python scripts/check_project.py、git diff --check 与 git status 核对改动范围。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | A03 的重复学号、同房重复座号、无效外键、结束早于开始与 08:15 起始分别触发唯一、唯一、外键、CHECK、CHECK 错误，合法对照成功 | db、人工复核 |
| AC02 | A04 依次座位冲突、用户冲突、相邻时段成功，取消首条后可重订原段，两名冲突分别对应 exclude_seat_time_overlap 与 exclude_user_time_overlap | db、人工复核 |
| AC03 | integrity.sql 在 ON_ERROR_STOP=1 下退出码 0，事务回滚后测试数据残留为 0，异常类型不符或意外成功时非零退出 | db、人工复核 |
| AC04 | database/README.md 说明与脚本一致，工程检查、后端 pytest、前端类型检查与生产构建回归通过，变更仅限本项范围 | static、regression |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若连接失败、脚本报错、约束行为与需求不符、需要调整 DDL 或专用库被其他数据占用，立即保留现场并 block 或 fail，不删库、不改共享库、不手改断言凑通过。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M1.4。
