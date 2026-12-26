# M2.3 · 演示数据查询基线与 A05 验证

## 目标与排除项
新增 database/examples/baseline.sql，在 quietseat_test 上以只读查询汇总演示数据（按房间的座位数与预约计数、9 张表行数、五种状态分布）、检查孤儿引用及按用户和座位的有效重叠自连接，验证重复执行安全跳过且无清库语句，完成 A05；同步 database/README.md 的 baseline.sql 用法、A05 口径、M2.1/M2.2 生成参数与演示身份说明（student001、student002 与 admin01，不公开真实凭据）。排除项：不重新生成或清空数据，不修改基础与预约数据、DDL、生成器、后端、前端、依赖或 Harness，不改旧证据，不实现 M3 认证与接口，不自行验收提交合并。

## 基线与依赖
分支 feat/m2.3-baseline-sql，基线 develop 6fa4580；依赖 G02、M0.1～M0.4、M1.1～M1.4、M2.1、M2.2 均已归档。quietseat_test 已含 M2.1 与 M2.2 演示数据：5 房、35 条周计划、216 座（4 个 MAINTENANCE）、302 账号（300 学生、2 管理员）、10000 条预约（COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100）、800 条违约、60 名受限用户；生成参数为种子 20261225、基准日期 2026-12-25、基准时刻 14:00。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大只读或交付权限。

## 文件与权限
仅允许新增 database/examples/baseline.sql、更新 database/README.md 的 baseline.sql/A05 与演示身份说明及 docs/tasks/active/M2.3/ 本项材料与 evidence/round-NN 证据。baseline.sql 仅含只读 SELECT 与 psql 展示命令，禁止 INSERT、UPDATE、DELETE、TRUNCATE、DROP、清库与任何写库操作；凭据仅临时通过环境变量传入且不落盘、不打印；禁止修改 Harness、task.json、其他 worktree 或旧证据，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 A05 要求与 quietseat_test 现有演示数据：5 房、216 座、302 账号、五状态分布、孤儿与有效重叠口径，确认 baseline.sql 仅只读汇总与检查，不改动数据。
2. 新增 database/examples/baseline.sql：输出按房间的座位数与预约计数、9 张表行数、账号与座位状态计数、五状态分布及预约和违约总数。
3. 在 baseline.sql 中加入孤儿引用检查：reservations 引用 users/seats、violations 引用 reservations、seats 与 room_schedules 引用 study_rooms 的缺失计数均须为 0。
4. 在 baseline.sql 中加入有效重叠自连接检查：按 user_id 与 seat_id 对 BOOKED、CHECKED_IN 预约以左闭右开区间自连接统计重叠数，均须返回 0；确认脚本无写库或清库语句。
5. 更新 database/README.md：说明 baseline.sql 只读用法、A05 预期结果、重复执行安全跳过且禁止清库，记录 M2.1/M2.2 生成参数、基线计数与 student001、student002、admin01 演示身份（口令仅环境变量，不写真实凭据）。
6. 局部核对：连续两次执行 psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/examples/baseline.sql 退出码 0 且输出完全一致，执行前后 9 张表行数、座位状态与受限用户数不变；重复生成器 --apply 仍退出码 2 拒绝且数据不变。
7. 运行 python scripts/check_project.py、git diff --check 与 git status，核对改动仅 baseline.sql、README 与本项材料且日志无凭据残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | baseline.sql 按房间输出 5 间房的座位数与预约计数（座位合计 216、预约合计 10000），并输出 9 张表行数、五状态分布 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100 及 302 账号、4 个 MAINTENANCE 座位 | db、人工复核 |
| AC02 | 孤儿引用检查（reservations 引用 users/seats、violations 引用 reservations、seats 与 room_schedules 引用 study_rooms）全部为 0；按 user_id 与 seat_id 对 BOOKED、CHECKED_IN 预约左闭右开区间自连接的重叠数均为 0 | db、人工复核 |
| AC03 | baseline.sql 仅含只读查询，无写库或清库语句；连续两次执行退出码 0 且输出完全一致，执行前后各表行数、座位状态与受限用户数不变；重复生成器 --apply 被拒绝且数据不变 | db、人工复核 |
| AC04 | database/README.md 补充 baseline.sql 用法、A05 口径、生成参数与 student001/student002/admin01 演示身份说明且无真实凭据；工程检查与回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。本任务只读，不运行生成器写入；重复导入仅验证只读脚本重复执行与会被拒绝的 --apply，不改动数据、不清库。M3 认证与接口不在本轮范围。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若汇总数量、孤儿或重叠检查不一致、脚本含写库语句或需要修改/清空数据，立即保留现场并 block 或 fail，不放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M3。
