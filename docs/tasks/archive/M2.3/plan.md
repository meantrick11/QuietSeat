# M2.3 · 演示数据查询基线与 A05 验证

## 目标与排除项
在 database/examples/baseline.sql 中以只读查询汇总演示数据（按房间的座位数与预约计数、9 张表行数、五种状态分布）、检查 8 类孤儿引用及按用户和座位的有效重叠自连接；将违约记录一致性（NO_SHOW 与 violations 数量一致、每条 NO_SHOW 恰好一条违约、无关联非 NO_SHOW、类型正确、无遗漏或重复）与 8 类孤儿统计纳入最终 A05 PASS 判定；以只读 CTE 构造模拟数据验证正常 PASS 与违约关联错误、孤儿引用、有效时间冲突均 FAIL；验证重复执行安全跳过且无清库语句，完成 A05；同步 database/README.md 的 baseline.sql 用法、最终判定口径、模拟验证、M2.1/M2.2 生成参数与演示身份说明（student001、student002 与 admin01，不公开真实凭据）。排除项：不重新生成或清空数据，不修改基础与预约数据、DDL、生成器、后端、前端、依赖或 Harness，不关闭约束，不为构造异常修改真实数据库，不改旧证据，不实现 M3 认证与接口，不自行验收提交合并。

## 基线与依赖
分支 feat/m2.3-baseline-sql，基线 develop 6fa4580；依赖 G02、M0.1～M0.4、M1.1～M1.4、M2.1、M2.2 均已归档。quietseat_test 已含 M2.1 与 M2.2 演示数据：5 房、35 条周计划、216 座（4 个 MAINTENANCE）、302 账号（300 学生、2 管理员）、10000 条预约（COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100）、800 条违约、60 名受限用户；生成参数为种子 20261225、基准日期 2026-12-25、基准时刻 14:00。第一轮证据已保留，本轮为返工后的第二轮；技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大只读或交付权限。

## 文件与权限
仅允许修改 database/examples/baseline.sql、database/README.md 的 baseline.sql/A05 与演示身份说明及 docs/tasks/active/M2.3/ 本项材料与 evidence/round-NN 证据。baseline.sql 仅含只读 SELECT、只读 CTE 模拟与 psql 展示命令，禁止 INSERT、UPDATE、DELETE、TRUNCATE、DROP、清库与任何写库操作，禁止关闭或绕过约束；凭据仅临时通过环境变量传入且不落盘、不打印；禁止修改 Harness、task.json、其他 worktree 或旧证据，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 A05 要求与 quietseat_test 现有演示数据：5 房、216 座、302 账号、五状态分布、孤儿与有效重叠口径，确认 baseline.sql 仅只读汇总与检查，不改动数据。
2. 维护 database/examples/baseline.sql 输出：按房间的座位数与预约计数、9 张表行数、账号与座位状态计数、五状态分布及预约和违约总数。
3. 补齐孤儿引用检查：reservations 引用 users/seats、violations 引用 reservations、seats 与 room_schedules 引用 study_rooms、sessions 引用 users、audit_logs.operator_id 非空时引用 users 共 8 类，最终 orphans CTE 与第 6 节一致并正确处理可空外键。
4. 保持有效重叠自连接检查（BOOKED 与 CHECKED_IN 左闭右开均须 0），并确认脚本无写库或清库语句。
5. 将违约记录一致性纳入最终 PASS 判定：NO_SHOW 与 violations 数量一致、每条 NO_SHOW 恰好一条违约、无关联非 NO_SHOW 预约、类型正确、无遗漏或重复关联，第 5 节与第 8 节口径一致。
6. 新增第 9 节只读 CTE 模拟验证：构造模拟数据使正常数据 PASS、违约数量不一致 FAIL、违约关联错误 FAIL、孤儿引用 FAIL、有效时间冲突 FAIL，输出各场景期望、实际与匹配结果，不访问或修改真实数据。
7. 更新 database/README.md：baseline.sql 只读用法、A05 最终判定口径（含违约一致性与 8 类孤儿）、第 9 节模拟异常验证预期、重复执行安全跳过且禁止清库，记录生成参数、基线计数与 student001、student002、admin01 演示身份。
8. 连续两次执行 baseline.sql，核对退出码 0、输出完全一致、a05=PASS 与第 9 节各场景 matches_expected=true，执行前后 9 张表行数、座位状态与受限用户数不变。
9. 运行重复生成器 --apply 核对退出码 2 拒绝且快照不变；运行 python scripts/check_project.py、git diff --check 与 git status，确认改动仅 baseline.sql、README 与本项材料且日志无凭据残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | baseline.sql 按房间输出 5 间房的座位数与预约计数（座位合计 216、预约合计 10000），并输出 9 张表行数、五状态分布 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100 及 302 账号、4 个 MAINTENANCE 座位 | db、人工复核 |
| AC02 | 8 类孤儿引用检查（reservations 引用 users/seats、violations 引用 reservations、seats 与 room_schedules 引用 study_rooms、sessions 引用 users、audit_logs.operator_id 非空时引用 users）全部为 0，最终 orphan_total 与第 6 节一致；按 user_id 与 seat_id 对 BOOKED、CHECKED_IN 预约左闭右开区间自连接的重叠数均为 0 | db、人工复核 |
| AC03 | 违约记录一致性纳入最终 PASS 判定：NO_SHOW 与 violations 数量均为 800 且相等，unique_refs=800，missing、duplicate、non_no_show、wrong_type、orphan_violations 均为 0，第 5 节与第 8 节口径一致 | db、人工复核 |
| AC04 | 第 9 节只读 CTE 模拟验证：normal 为 PASS，violation_count_mismatch、violation_link_error、orphan_reference、effective_overlap 均为 FAIL，全部 matches_expected=true；不修改真实数据或关闭约束 | db、人工复核 |
| AC05 | baseline.sql 仅含只读查询，无写库或清库语句；连续两次执行退出码 0 且输出完全一致，执行前后各表行数、座位状态与受限用户数不变；重复生成器 --apply 被拒绝且数据不变 | db、人工复核 |
| AC06 | database/README.md 补充 baseline.sql 用法、A05 最终判定口径、第 9 节模拟验证、生成参数与 student001/student002/admin01 演示身份说明且无真实凭据；工程检查与回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。第一轮证据已由 reject 封存保留，本轮为返工后的第二轮；本任务只读，不运行生成器写入，不关闭约束，重复导入仅验证只读脚本重复执行与会被拒绝的 --apply，不改动数据、不清库。M3 认证与接口不在本轮范围。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若汇总数量、孤儿或重叠检查不一致、模拟异常判定不匹配、脚本含写库语句或需要修改/清空数据，立即保留现场并 block 或 fail，不放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M3。
