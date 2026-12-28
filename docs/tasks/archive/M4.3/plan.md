# M4.3 · 过期结算、违约限制与学习时长函数

## 建设背景
M4.1 与 M4.2 已实现预约创建、取消、签到、签退与接口幂等，但 R08 的到截止时间未签到记违约并释放、已签到到期按计划结束时间结算，R09 的滚动 30 天内第 3 次违约限制 7 天，以及 R08 的学习分钟计算仍只在服务层局部实现或缺失。A10 中 14:15 未签到的违约结果与 A12 的扫描限制尚无受控时钟验证，创建预约前也没有先处理目标范围过期记录；R05 已完成时长与未来统计函数尚未统一口径。

## 建设目标
实现学习分钟与过期结算数据库函数，提供按需与周期调用并验证违约限制。

## 预期成果
在 database/05_functions.sql 增加 calculate_study_minutes 与 process_expired_reservations 并应用于 quietseat_test；新增 app/repositories/expiry.py 与 app/services/expiry.py 提供服务层按需处理与异步周期循环，在创建预约前先处理过期记录；将 R05 已完成时长口径统一为调用 calculate_study_minutes；在入口 lifespan 以环境变量按需启用周期任务，默认关闭避免对演示与测试数据按真实时间自动改写；新增 tests/test_expiry.py 使用受控时钟验证 A10 与 A12 的扫描、结算与限制行为；同步数据库说明、设计与 README。A12 的管理员解除与原因审计由 M6 与 A15 覆盖。

## 实施方案
影响范围限于数据库函数、过期服务与数据访问、创建预约前的按需调用、R05 已完成分钟口径统一、可选周期任务与对应测试和文档；不修改既有表结构、排斥约束、认证、房间与预约接口响应、前端、依赖或 Harness。
- 学习分钟函数：calculate_study_minutes(p_check_in_time timestamptz, p_check_out_time timestamptz, p_start_time timestamptz, p_end_time timestamptz) 为 IMMUTABLE SQL 函数，任一参数为空返回 0，否则按 max(0, floor(extract(epoch from (least(签退,计划结束) - greatest(签到,计划开始))) / 60)) 返回整数分钟。R05 的 COMPLETED 分支改为调用该函数，保证每日额度与统计口径一致，M4.1 既有服务测试保持通过。
- 过期处理函数：process_expired_reservations(p_now timestamptz) 为 PL/pgSQL 函数，返回 no_show_count、completed_count、restricted_count。按开始时间与 id 顺序锁定并处理状态 BOOKED 且开始时间加 15 分钟不晚于 p_now 的预约：更新为 NO_SHOW 且 updated_at 为 p_now，写入唯一违约记录，created_at 取截止时刻开始时间加 15 分钟；对该违约时间统计用户滚动 30 天窗口 (违约时间减 30 天, 违约时间] 内违约数，达到 3 次且 RESTRICTED_UNTIL 为空或不晚于该违约时间时设置 restricted_until 为违约时间加 7 天；重复扫描不会重复写入违约或重复处罚。随后将 CHECKED_IN 且计划结束时间不晚于 p_now 的预约结算为 COMPLETED，check_out_time 取计划结束时间，updated_at 为 p_now；函数在调用方事务内执行，超时更新、违约写入与限制更新同事务。
- 服务与周期：app/repositories/expiry.py 执行函数调用与计数查询；app/services/expiry.py 提供 process_expired_reservations(now=None, profile=app) 校验带时区时钟、在 transaction() 内调用数据库函数并返回计数字典，提供 periodic_expiry(interval_seconds, stop_event, now_provider, process, profile) 周期循环，按停止事件退出并记录异常后继续而非静默吞错；提供环境变量解析函数，仅当 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 为正整数时启用周期任务。入口 lifespan 按该配置启动与停止后台任务，未配置或为零时不启动、不自动连接或改写数据库。
- 按需调用：在预约创建服务完成时间与规则校验后、进入创建事务前调用过期处理，先结算目标范围过期记录与可能产生的限制，再执行锁序、额度与写入；不改变列表、详情、取消、签到、签退的既有语义与 M4.1 结果。
- 测试分层：backend/tests/test_expiry.py 在 quietseat_test 使用本轮临时房间、座位、周计划、账号与预约数据，以固定受控时钟验证学习分钟边界、A10 的 14:14:59 与 14:15 及重复扫描、已签到到期按计划结束时间结算、A12 的 30 天内第 3 次违约限制 7 天与窗口外旧违约不计与重复扫描幂等、限制期内创建被拒及限制过期后可预约、创建前按需处理与周期循环按注入时钟调用并响应停止事件；结束清理临时行并核对 9 表基线与序列不重置。

## 验收标准
成功条件为学习分钟函数边界正确且 R05 口径一致，A10 未签到在截止时刻记违约且重复扫描无重复、已签到到期按计划结束时间结算，A12 第三次违约在滚动 30 天窗口内设置 7 天限制且旧事件不重复处罚、限制期内创建被拒而限制过期后恢复，创建预约前按需处理过期记录，周期循环按配置与停止事件运行且默认关闭不自动改写数据；测试后 quietseat_test 基线与序列符合口径，文档同步且静态、完整 pytest、前端构建与回环 API 证据通过。具体判据见 AC01 至 AC06。A12 的管理员解除与原因审计明确由 M6 与 A15 覆盖，本项不提前实现管理接口。本项无用户可见前端改动，不做真实浏览器业务流程联调。

## 风险与应对措施
- 违约时间或限制窗口口径偏差：违约记录时间取开始后 15 分钟截止时刻而非扫描时刻，滚动窗口按 (违约时间减 30 天, 违约时间] 统计，限制截止在已有期内不缩短并仅在不晚于新违约时间时更新，受控时钟用例逐项对账。
- 重复扫描重复处罚或重复违约：只处理仍为 BOOKED 的预约并结合唯一约束保证每预约至多一条违约，扫描后状态已变更与已有违约使重复调用计数为 0 且不改变限制。
- 周期任务误改演示数据：周期任务默认关闭，仅在显式配置正整数间隔时随应用生命周期启动，测试与回环证据不启用周期任务或使用受控时钟与临时数据；按需处理只在显式创建预约时执行。
- 事务原子性与部分提交：函数在服务层 transaction() 内执行，超时更新、违约写入与限制更新同事务，失败整体回滚，测试核对计数与行数。
- 既有服务与接口回归：R05 改用 calculate_study_minutes 后保留 M4.1 与 M4.2 全部测试，区间与截断分钟在各边界保持等价；创建前按需处理不改变无过期记录场景的结果。
- 临时数据残留污染演示库：临时房间、座位、计划、账号、预约、违约与会话带唯一标记，finally 按依赖顺序清理，结束核对 9 表行数与 M2 基线一致，允许自增序列正常增长且禁止重置；禁止改表结构、清库、改演示数据。
- 环境缺失：真实数据库用例需要临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；不修改持久环境配置。

## 待决策事项
确认过期处理与统计口径：calculate_study_minutes 按向下取整分钟并对空值返回 0；违约时间取预约开始后 15 分钟截止时刻，滚动 30 天内第 3 次违约设置 7 天限制且已处于限制期时不提前重置；周期任务默认关闭，仅在 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 为正整数时启用，按需处理在创建预约前执行；A12 管理员解除与审计留待 M6 与 A15。

---

## 基线与依赖
分支 feat/m4.3-expiry-functions，由已同步的 develop 提交 d928244 经 task.py create 创建；M4.1 与 M4.2 已验收、合入、发布并归档，M4.4 尚未开始。quietseat_test 含 9 张表、两条排斥约束、get_available_seats 函数、5 间房、35 条周计划、216 座、302 账号、10000 条预约与 800 条违约，sessions 为空；后端已有预约服务与接口、认证与房间接口（backend pytest 65 项）。项目 .venv 已有 psycopg、fastapi、httpx、pytest、python-dotenv，无需新依赖。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
本计划阶段未连接数据库、未写入数据、未修改环境配置。实施阶段仅允许修改 database/05_functions.sql、database/README.md、backend/app/services/expiry.py（新增）、backend/app/repositories/expiry.py（新增）、backend/app/services/reservations.py 创建前按需调用、backend/app/repositories/reservations.py 的 R05 已完成分钟口径、backend/app/main.py 生命周期按配置接入周期任务、backend/tests/test_expiry.py（新增）、docs/design.md 与 README.md，以及写入 docs/tasks/active/M4.3/ 本项材料与 evidence/round-NN 证据。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：执行更新后的 05_functions.sql 创建或替换 calculate_study_minutes 与 process_expired_reservations 函数；创建并清理本轮带唯一标记的临时房间、座位、周计划、账号、预约、违约与会话测试行，结束时核对业务数据与 9 表行数同基线一致，允许自增序列正常增长且不重置；禁止修改既有表结构、排斥约束、清库、修改或删除演示数据、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不安装或升级依赖，不修改 Harness、scripts、前端、旧证据与其他脚本。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止；周期任务在复核中保持默认关闭或使用受控时钟。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 R05、R07～R09、设计与 A10、A12，确定学习分钟向下取整口径、违约时间取截止时刻与滚动 30 天限制规则。
2. 先编写 backend/tests/test_expiry.py 的时长函数与过期结算失败用例，确认未实现前失败。
3. 在 database/05_functions.sql 增加 calculate_study_minutes 与 process_expired_reservations，并在 quietseat_test 应用函数定义。
4. 实现 app/repositories/expiry.py 与 app/services/expiry.py 的按需处理、受控时钟参数、周期循环与环境变量解析。
5. 将 R05 已完成分钟口径改为调用 calculate_study_minutes，并在创建预约前按需调用过期处理。
6. 在入口 lifespan 接入按环境变量启用的周期任务，未启用时不自动连接或改写数据。
7. 使用受控时钟在 quietseat_test 运行 A10 与 A12 正反用例：签到截止前后、到期结算、第三次违约限制、窗口外旧事件与重复扫描。
8. 核对测试前后 9 表行数与演示快照一致、临时数据清理且序列未重置。
9. 更新 database/README、docs/design 与 README 的函数、过期处理与周期启用说明。
10. 以回环服务复核既有 API 与受控时钟下按需过期处理，复查改动范围与敏感信息残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | calculate_study_minutes 对提前签到、计划开始后签到、提前签退、超过计划结束、空值与负区间返回正确整数分钟（含 13:55 签到 15:00 签退得 60），R05 已完成分钟改用该函数后 M4.1 额度用例保持通过 | db、regression、人工复核 |
| AC02 | A10 过期结算通过：14:14:59 预约仍 BOOKED，14:15:00 及之后置 NO_SHOW 且 updated_at 为当前时间，违约 created_at 为开始后 15 分钟截止时刻且每预约唯一，重复扫描无新增；CHECKED_IN 到期前不变，计划结束时间到达后结算 COMPLETED 且 check_out_time 为计划结束时间，重复扫描无新增 | db、regression、人工复核 |
| AC03 | A12 扫描与限制通过：滚动 30 天内第 3 次违约按违约时间设置 restricted_until 为违约时间加 7 天，窗口外旧违约不计，重复扫描不重复处罚且不提前重置限制；限制期内创建预约被拒，过期后可正常预约；管理员解除与原因审计由 M6 与 A15 覆盖并明确记录 | db、regression、人工复核 |
| AC04 | 按需与周期调用通过：创建预约前按需处理过期记录并影响额度与限制判断；periodic_expiry 按注入时钟与停止事件调用并退出，异常记录后不静默吞错；QUIETSEAT_EXPIRY_INTERVAL_SECONDS 未配置或非正整数时不启用周期任务 | db、regression、人工复核 |
| AC05 | 函数纳入 05_functions.sql 并应用于 quietseat_test，数据库说明、设计与 README 同步且无真实凭据；回环服务经 Vite 代理复核既有健康与预约接口无回归，并在受控时钟下通过创建接口触发按需过期处理且响应正确 | api、static、人工复核 |
| AC06 | 真实数据库用例仅创建并清理本轮临时行，执行前后 9 表行数与演示快照一致且无残留，自增序列正常增长且未重置；工程检查、完整 pytest 与前端构建回归通过，改动限于计划允许文件 | static、regression、db、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实际数据库操作仅在 quietseat_test 进行，若出现违约时间或限制窗口错误、重复扫描重复处罚、到期结算时间不符、部分提交、创建前未处理过期记录、周期任务默认自动改写数据、既有接口回归、临时数据残留或需要修改表结构，立即保留现场并 block 或 fail，不放宽断言。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；本项无用户可见前端交互，不做真实浏览器业务流程联调，API 层以回环服务复核。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M4.4 或启动 Harness 改造。
