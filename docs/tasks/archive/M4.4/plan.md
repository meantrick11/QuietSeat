# M4.4 · 预约状态机回退阻止与更新时间触发器

## 建设背景
M4.1～M4.3 已在服务与函数层实现预约创建、取消、签到、签退、到期结算与违约限制，但数据库仍只有字段一致性 CHECK 与排斥约束，没有阻止预约状态非法转换的数据库触发器：直接 SQL 可把 COMPLETED、CANCELLED、NO_SHOW 等终态改回 BOOKED，或把 BOOKED 直接改成 COMPLETED。requirements 的状态机要求终态不可回退，A11 的尝试回退终态也尚未在数据库层验证。同时 users 与 reservations 的 updated_at 依赖服务层显式写入，直接 SQL 更新不会自动维护，M6.2 的触发器也将复用 06_triggers.sql。

## 建设目标
以数据库触发器阻止预约非法状态转换与终态修改，并在更新未显式指定时维护 updated_at。

## 预期成果
新增 database/06_triggers.sql 并纳入初始化顺序：reservations 上的状态守卫触发器只允许 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW 与 CHECKED_IN→COMPLETED，拒绝其他状态转换与对终态行的任何更新；users 与 reservations 上的 updated_at 触发器在 UPDATE 未显式改变 updated_at 时将其设为当前时间并保留显式值；新增 backend/tests/test_triggers.py 以真实数据库直接 SQL 覆盖合法转换、非法回退与更新时间维护；同步数据库说明、设计与 README；既有预约服务、接口与过期处理在触发器下保持通过。

## 实施方案
影响范围限于触发器脚本与初始化顺序、触发器测试和相关文档；不修改既有表结构、CHECK 与排斥约束、05_functions.sql 业务逻辑、认证与房间与预约接口响应、前端、依赖或 Harness。
- 状态守卫：database/06_triggers.sql 定义 reservation_state_guard 函数并在 reservations 上创建 BEFORE UPDATE 行级触发器。OLD.status 为 COMPLETED、CANCELLED 或 NO_SHOW 时对任何 UPDATE 抛出 SQLSTATE check_violation 异常拒绝，保证终态不可变；非终态仅允许 NEW.status 与 OLD.status 相同或 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED，其他转换如 BOOKED→COMPLETED、CHECKED_IN→BOOKED 或 CHECKED_IN→CANCELLED 一律拒绝。
- 更新时间维护：定义通用 set_updated_at 函数，在 users 与 reservations 上创建 BEFORE UPDATE 行级触发器；当 NEW.updated_at 与 OLD.updated_at 无差异时视为未显式指定并赋值为 now()，当 UPDATE 显式改变 updated_at 时保留该值，以兼容服务层注入时钟、过期处理受控时钟与既有测试断言。
- 初始化与应用：database/init.sql 在 05_functions.sql 后引入 06_triggers.sql；已有 quietseat_test 单独应用 06_triggers.sql，使用 CREATE OR REPLACE FUNCTION 与 DROP TRIGGER IF EXISTS 加 CREATE TRIGGER 保持可重复执行，不重建表、不改演示数据。
- 测试分层：backend/tests/test_triggers.py 在 quietseat_test 使用本轮带唯一标记的临时用户、房间、座位与预约，直接 SQL 验证合法转换成功、非法转换与终态回退及终态字段修改被 check_violation 拒绝且原行不变、updated_at 在未显式指定时自动更新、显式值被保留；测试结束清理临时行并核对 9 表基线与序列不重置。完整 pytest 回归覆盖 M4.1～M4.3 服务、接口、过期与既有接口在触发器下保持通过。

## 验收标准
成功条件为数据库层拒绝 A11 的终态回退与所有非法状态转换、允许状态机规定的合法转换、终态行不可修改、updated_at 在未显式指定时自动维护且显式值保留、触发器纳入 06_triggers.sql 与初始化顺序并应用于 quietseat_test、既有服务与接口与过期处理回归全部通过、测试后基线与序列符合口径、文档同步。具体判据见 AC01 至 AC06。改动限于数据库触发器、初始化顺序、测试与文档；本项无前端或接口响应变化，不做真实浏览器业务流程联调，API 证据以回环服务经 Vite 代理复核既有预约接口主流程。

## 风险与应对措施
- 触发器阻断合法业务更新：守卫仅允许状态机规定的转换并对同状态更新放行非终态行，完整回归覆盖创建、取消、签到、签退、到期结算与违约限制路径。
- 受控时钟或注入时间被覆盖：updated_at 触发器仅在未显式改变该列时赋值 now()，显式值保留，测试核对 M4.1 与 M4.3 的受控时间断言继续通过。
- 终态行校验不足：终态任一字段更新均拒绝，测试覆盖三种终态回退、修改业务字段与终态行 updated_at 修改。
- 初始化顺序或重复应用问题：06_triggers.sql 使用可重复执行语法，init.sql 在 05_functions.sql 后引入，工程检查验证 SQL 引入存在，quietseat_test 实际应用后核对触发器清单。
- 临时数据残留污染演示库：临时用户、房间、座位与预约带唯一标记，finally 按依赖顺序清理，结束核对 9 表行数与 M2 基线一致，允许自增序列正常增长且禁止重置；禁止改演示数据或既有表结构。
- 环境缺失：真实数据库用例需要临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；不修改持久环境配置。

## 待决策事项
确认状态守卫与更新时间口径：终态 COMPLETED、CANCELLED、NO_SHOW 行拒绝任何 UPDATE；非终态仅允许状态机规定的转换并允许同状态更新；updated_at 触发器仅在 NEW.updated_at 与 OLD.updated_at 无差异时设为 now()，显式指定值原样保留以兼容注入时钟与受控测试。

---

## 基线与依赖
分支 feat/m4.4-state-triggers，由已同步的 develop 提交 299a6d0 经 task.py create 创建；M4.1～M4.3 已验收、合入、发布并归档。quietseat_test 含 9 张表、两条排斥约束、get_available_seats、calculate_study_minutes 与 process_expired_reservations 函数、5 间房、35 条周计划、216 座、302 账号、10000 条预约（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、800 条违约与受限 60 用户，sessions 为空；尚无 06_triggers.sql，后端 pytest 72 项。项目 .venv 已有 psycopg、fastapi、httpx、pytest、python-dotenv，无需新依赖。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
本计划阶段未连接数据库、未写入数据、未修改环境配置。实施阶段仅允许新增 database/06_triggers.sql 与 backend/tests/test_triggers.py，修改 database/init.sql 引入初始化顺序、database/README.md、docs/design.md 与 README.md 的触发器与更新时间说明，以及写入 docs/tasks/active/M4.4/ 本项材料与 evidence/round-NN 证据；不修改业务服务、接口、05_functions.sql、既有表结构与约束。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：执行 06_triggers.sql 创建或替换触发器函数与触发器；创建并清理本轮带唯一标记的临时用户、房间、座位与预约测试行，结束时核对业务数据与 9 表行数同基线一致，允许自增序列正常增长且不重置；禁止修改既有表结构、排斥约束、清库、修改或删除演示数据、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不安装或升级依赖，不修改 Harness、scripts、前端、旧证据与其他脚本。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对需求状态机、现有 CHECK 与 updated_at 使用方式，确定允许转换、终态不可变与显式及默认 updated_at 口径。
2. 先编写 backend/tests/test_triggers.py 的合法转换、非法回退与 updated_at 失败用例，确认未实现前失败。
3. 新建 database/06_triggers.sql 定义状态守卫与 updated_at 维护函数及 reservations、users 触发器，更新 init.sql 顺序。
4. 在 quietseat_test 应用 06_triggers.sql 并确认触发器存在，不改既有表结构与数据。
5. 在 test_triggers.py 补充直接 SQL 修改终态与非法转换反向用例、合法转换与显式时间保留用例并运行通过。
6. 运行完整 pytest，确认 M4.1～M4.3 服务、接口、过期与既有接口在触发器下保持通过。
7. 核对测试前后 9 表行数与演示快照一致、临时数据清理且序列未重置。
8. 更新 database/README、docs/design 与 README 的触发器与初始化说明。
9. 以回环服务复核既有健康与预约接口主流程在触发器启用后行为不变，并记录直接 SQL 终态回退被拒证据。
10. 复查改动范围、差异与敏感信息残留，确认仅涉及计划允许文件。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 合法转换 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED 成功；BOOKED→COMPLETED、CHECKED_IN→BOOKED 或 CANCELLED 或 NO_SHOW 及终态任一字段修改被 check_violation 拒绝且原行保持不变 | db、regression、人工复核 |
| AC02 | users 与 reservations 在 UPDATE 未显式改变 updated_at 时自动设为当前时间，UPDATE 显式指定 updated_at 时保留该值（含受控时钟与注入时间），不改变合法业务更新结果 | db、regression、人工复核 |
| AC03 | database/06_triggers.sql 定义并应用状态守卫与 updated_at 触发器，init.sql 在 05_functions.sql 后引入 06_triggers.sql，数据库说明、设计与 README 同步且无真实凭据，工程检查通过 | static、db、人工复核 |
| AC04 | M4.1～M4.3 的预约服务、接口、过期结算与违约限制测试以及完整 pytest 在触发器启用后全部通过，创建、取消、签到、签退与到期结算仍正常 | db、regression、人工复核 |
| AC05 | 回环服务经 Vite 代理复核健康与预约接口主流程（登录、创建 201、列表详情、取消与重复取消 200、签到 200、签退 200 与冲突 409）在触发器启用后符合契约，进程与临时数据清理 | api、人工复核 |
| AC06 | 真实数据库用例仅在 quietseat_test 临时数据上验证并清理，执行前后 9 表行数与演示快照一致且无残留，自增序列正常增长未重置；静态检查、完整 pytest 与前端构建回归通过，改动限于计划允许文件 | static、regression、db、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实际数据库操作仅在 quietseat_test 进行，若出现合法转换被误拒、终态回退未被拒、updated_at 自动维护覆盖显式值、既有服务或接口回归、临时数据残留、演示数据或序列异常或需要修改表结构与约束，立即保留现场并 block 或 fail，不放宽断言。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；本项无用户可见前端交互，不做真实浏览器业务流程联调，API 层以回环服务复核。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M5 或启动 Harness 改造。
