# M2.2 · 历史预约与演示场景数据

## 目标与排除项
扩展 scripts/generate_demo_data.py，在 M2.1 已写入的 quietseat_test 基础数据之上增加 --stage reservations：以 --base-date 与 --base-time 为基准，向前 90 天窗口生成 10,000 条预约，覆盖五种状态并为每条 NO_SHOW 生成唯一违约记录；生成时满足 R05 每日 8 小时额度与 R09 滚动 30 天第 3 次违约限制一致性，并联动 R06 使历史预约创建时刻不落入违约限制期；准备基准时刻下可签到、待违约、空闲与维修座位样例；保证同座与同用户无历史重叠，并提供事务失败整批回滚验证方法。排除项：不重建或清空基础数据，不修改 DDL、源码、依赖或 Harness，不生成审计日志与闭馆数据，不实现 baseline.sql 或 A05（保留 M2.3 独立验收），不连接其他数据库，不改旧证据，不自行验收提交合并。

## 基线与依赖
分支 feat/m2.2-history-reservations，基线 develop b9bc4bd；依赖 G02、M0.1～M0.4、M1.1～M1.4、M2.1 均已归档。quietseat_test 已含 M2.1 基础数据：5 间房、35 条周计划、216 座、302 账号（M2.1 基准日期 2026-12-25），预约与违约表为空。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
仅允许修改 scripts/generate_demo_data.py、database/README.md 的生成器阶段说明及 docs/tasks/active/M2.2/ 本项材料与 evidence/round-NN 证据。写入仅限 127.0.0.1:5432 的 quietseat_test 单事务内预约、违约、受限用户 restricted_until 与 4 个座位 MAINTENANCE 状态；保留全部基础数据，禁止清库、删除数据或修改 DDL；凭据与演示口令仅临时通过环境变量传入且不落盘、不打印；禁止修改 Harness、task.json、其他 worktree，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 复核 M2.1 生成器与 quietseat_test 现有基础数据，确认 --stage reservations 方案：过去 90 天窗口、10,000 条预约、五种状态与 4 个维修座位，不重建或清空基础数据。
2. 扩展 scripts/generate_demo_data.py：新增 --base-time（默认 14:00，Asia/Shanghai）与 --stage（base 保留原行为，reservations 需基础数据完整且预约、违约为空），非法参数拒绝。
3. 固定种子生成 10,000 条预约（COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100），每条 NO_SHOW 生成唯一违约记录，violations.created_at 取预约开始后 15 分钟。
4. 生成时校验 R05：按用户与上海日期累计 BOOKED、CHECKED_IN 计划时长及 COMPLETED 实际学习时长 max(0, min(check_out,end)-max(check_in,start))，每日合计不超过 480 分钟。
5. 按违约时间升序实现 R09 滚动 30 天第 3 次违约限制：第 3 次且不早于当前限制期时设 restricted_until = 违约时间 + 7 天，重复扫描不重复处罚，固定种子保证至少出现受限用户。
6. R06 与 R09 联动：按违约时间与创建时间顺序模拟生成，限制区间 [违约时间, restricted_until) 内不为该用户创建新预约，created_at 始终早于 start_time 且不晚于基准时刻。
7. 生成算法维护座位与用户占用区间，时段对齐半小时、30 分钟至 4 小时、同日且不超开放时段，任意状态均无同座或同用户重叠；按状态填充时间戳通过 CHECK，单事务写入。
8. 准备基准日期与基准时刻样例：14:00–17:00 BOOKED 可签到（基准时刻位于 [13:50,14:15)）、08:00–09:00 BOOKED 待违约、13:55 签到 14:00–17:00 CHECKED_IN，保留空闲座位并固定 4 个 MAINTENANCE 座位且无基准日有效预约。
9. 实现整批回滚验证：事务末尾提供默认关闭的测试失败注入，先快照全部表计数、座位状态与 users.restricted_until，注入失败须非零退出且回滚后三类快照与写入前完全一致。
10. 更新 database/README.md 说明 --stage reservations、状态与 R05/R06/R09 口径、基准日期与时刻和签到窗口、样例、回滚验证及拒绝规则；不实现 baseline.sql 或 A05。
11. 局部验证并独立核对：预览确定性；越界阶段、目标或非空拒绝；在 quietseat_test 核对 10,000 条与五状态、violations=800、维修 4、R05 超限 0 行、R09 重算限制期与受限用户一致、预约 created_at 不落入限制期、无重叠与孤儿、样例时间窗口及回滚快照一致。
12. 运行 python scripts/check_project.py、git diff --check 与 git status，核对改动仅限生成器、README 与本项材料且日志无凭据残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 最近 90 天生成 10,000 条预约，五状态数量为 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100，每条 NO_SHOW 唯一违约且时间为开始后 15 分钟 | db、人工复核 |
| AC02 | 同座位或同用户任意状态均无历史重叠、无孤儿引用，固定种子与基准参数预览输出一致 | db、人工复核 |
| AC03 | R05 按上海日期重算每用户有效时长均不超 480 分钟，COMPLETED 按实际学习分钟计，取消与违约不占额度 | db、人工复核 |
| AC04 | R09 存在受限用户，重算滚动 30 天第 3 次违约的 restricted_until 与库内一致，重复扫描不重复处罚，未触发用户的 restricted_until 为空 | db、人工复核 |
| AC05 | R06 独立核验：按违约时间重算用户限制区间后，任意预约的 created_at 均不落在该用户限制期内，限制期内无新建预约 | db、人工复核 |
| AC06 | 基准日期与 14:00 基准时刻下可签到、待违约、CHECKED_IN、空闲与 4 个维修座位样例符合 R07，维修座位无基准日有效预约 | db、人工复核 |
| AC07 | 注入写入失败退出码非 0，回滚后全部表计数、座位状态与 users.restricted_until 快照与写入前完全一致；重复成功路径被拒；README 同步，工程检查与回归通过 | db、static、regression、人工复核 |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。M2.3 的 baseline.sql 与 A05 独立保留，不在本轮实现或验收。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若基础数据不完整、约束冲突、生成数量或 R05/R06/R09 口径无法满足、回滚无法证明或需清空数据，立即保留现场并 block 或 fail，不删库、不放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M2.3。
