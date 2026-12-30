# M6.2 · 数据库审计触发器与审计查询

## 建设背景
M6.1 已完成管理员鉴权、空间/座位维护、周计划、临时闭馆、学生限制、预约查询与管理取消后端，并通过验收归档于 develop `0412d01048b5586f8903e5f219eae58a485a180f`；现有后端 108 项测试（M5 基线 76 项加 M6.1 管理 API 11 项与并发 21 项）和前端 20 套件 101 项测试通过，`audit_logs` 仍为空，`sessions` 为空。当前数据库 `06_triggers.sql` 只有 `reservations_state_guard`、`reservations_updated_at` 与 `users_updated_at`，没有审计写入机制；M6.1 管理写仅通过 `repositories/admin.py::set_write_context` 在同一连接同一事务内设置 `quietseat.operator_id` 与 `quietseat.audit_reason`，学生创建、取消、签到、提前结束与过期结算尚未设置操作者上下文，`GET /api/admin/audit-logs` 与只读 `GET /api/admin/violations` 尚未实现。A15 要求管理员取消、解除限制及查看审计时记录身份、时间、原因和脱敏前后值且无会话凭据，学生越权返回 403；M6 交接 Acceptance 的 08～10 进一步要求真实管理员维护、变更计划、管理取消与解除限制可按表、主键、操作者、时间、原因和允许字段对账，验证事务回滚、复用连接身份切换、系统结算与缺失操作人拒绝，并用敏感哨兵检查响应、审计 JSON、截图与证据。本项在 M6.1 实际实现与数据库现有表结构基础上设计并随后实施审计触发器、事务上下文、审计/违约只读查询与真实数据库测试；不改前端、不改表结构，不进入 M6.3 管理界面或 M7 统计。

## 建设目标
以数据库触发器与管理查询保证业务变更与审计记录原子一致、身份可追溯且不泄露敏感信息。

## 预期成果
`database/06_triggers.sql` 增加 `write_audit_log()` 与幂等触发器，在管理员维护座位、房间、周计划、闭馆、学生限制、管理取消以及学生创建/取消/签到/结束和系统过期结算时，于同一事务、同一连接写入 `audit_logs`；触发器按表显式白名单构造 `old_data`/`new_data`，仅记录实际变化的允许字段，不记录 `password_hash`、会话、令牌或整行用户信息，对所有 `sessions` 与 `audit_logs` 写入不设审计触发器，审计插入失败或业务后抛错时业务与日志同时回滚。统一事务上下文明确区分 ADMIN、STUDENT、SYSTEM：复用连接切换管理员、学生或系统结算时，日志操作者和原因不串用、不继承上一事务；缺失或非法上下文使写语句失败，不冒用旧身份。新增管理员只读 `GET /api/admin/audit-logs`（按操作者、表、记录键、操作、日期分页筛选并返回脱敏白名单前后值）与只读 `GET /api/admin/violations`（学生、预约、日期筛选）；匿名/过期/停用 401、学生 403，响应和证据不含密码散列、会话、令牌或 SQL。新增真实 PostgreSQL 正反测试覆盖触发器白名单、无变化更新、重复操作、多行操作、回滚、连接复用、并发管理员身份隔离与审计查询权限，保留现有 108 项后端与 101 项前端基线并补充文档说明 DDL 安装、重复执行与失败恢复方式；M6.2 不建设管理界面，管理端页面与 A14/A15 浏览器端到端留待 M6.3，统计留待 M7。

## 实施方案
影响范围限于数据库触发器脚本与服务安装说明、后端事务上下文与预约/过期/管理服务、审计与违约只读管理 API、真实数据库测试及相关设计文档；兼容现有学生与管理员 API 响应契约、M6.1 管理写锁序、预约状态守卫与更新时间触发器、108 项后端与 101 项前端基线；涉及 `database/06_triggers.sql`、`backend/app/services/audit.py`（上下文与查询服务）、`backend/app/repositories/audit.py`（只读 SQL）、管理/预约/过期服务与 `backend/app/api/admin.py` 的有限修改、`backend/tests/test_audit.py` 及既有测试夹具上下文与清理适配；不修改表结构、列类型、索引或 01/02/05 号 SQL，不新增数据库字段，不修改前端、`scripts/`、Harness、Hooks、依赖或历史封存材料。本轮只编写计划，不执行 DDL、安装触发器或开始源码实施。

### 审计覆盖、记录键与字段白名单
采用单个通用触发器函数 `write_audit_log()`，按 `TG_TABLE_NAME`/`TG_OP` 分派到显式白名单，触发器统一为 `AFTER INSERT OR UPDATE OR DELETE FOR EACH ROW`；不使用 `to_jsonb(NEW)`、`row_to_json` 或黑名单扣减整行，避免未来新增敏感列被意外转存。UPDATE 先构造显式白名单的旧值与新值，仅保留 `IS DISTINCT FROM` 的字段；若白名单字段全部未变化（包括仅 `updated_at` 被触发器更新或重复写入相同值）则直接返回、不写审计行；INSERT 记录完整白名单 `new_data` 与空 `old_data`，DELETE 记录完整白名单 `old_data` 与空 `new_data`。多行语句由行级触发器逐实际变更行写日志，无法通过服务层汇总替代。

| 被审计表 | 触发事件 | record_id | old_data/new_data 允许字段 |
|---|---|---|---|
| users | UPDATE | id::text | restricted_until（仅该字段变化时记录；不记录 username、real_name、password_hash、role、status、created_at、updated_at） |
| study_rooms | INSERT、UPDATE、DELETE | id::text | name、building、floor、description、status（不记录 layout_config、image_url） |
| seats | INSERT、UPDATE、DELETE | id::text | room_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet、status |
| room_schedules | INSERT、UPDATE、DELETE | room_id::text 冒号 weekday 组合文本 | room_id、weekday、open_time、close_time |
| room_closures | INSERT、UPDATE、DELETE | id::text | room_id、start_time、end_time（操作原因在 audit_logs.reason） |
| reservations | INSERT、UPDATE、DELETE | id::text | user_id、seat_id、start_time、end_time、status、check_in_time、check_out_time、cancelled_at、cancel_reason（不记录 created_at、updated_at） |
| violations | INSERT、UPDATE、DELETE | id::text | reservation_id、type、created_at |

`sessions` 与 `audit_logs` 不挂审计触发器，登录/登出与权限校验不写审计；房态布局 JSON、图片地址、用户档案与认证字段不进入任何审计 JSON。`audit_logs` 既有列 `operator_id`（系统结算为 NULL）、`operation`（INSERT/UPDATE/DELETE）、`table_name`、`record_id`、`old_data`、`new_data`、`reason`、`created_at` 已满足需求，不新增表、列或索引；周计划以 `room_id` 与 `weekday` 组合文本定位，其他单主键表以 id 字符串定位；一次事务影响多行时按表名、record_id、operation 与实际变更字段逐行对账。拒绝的业务操作（如触发器守卫、约束冲突、权限拒绝）不产生审计行；审计触发器不捕获和吞掉异常，审计插入失败向调用方抛出并使整个业务语句与事务回滚。

### 事务上下文、操作者分类与身份隔离
在 `backend/app/services/audit.py` 建立唯一上下文契约与绑定助手，沿用 M6.1 的 `quietseat.operator_id`、`quietseat.audit_reason`，新增 `quietseat.actor_role`（仅允许 `ADMIN`、`STUDENT`、`SYSTEM`）。所有绑定均通过 `set_config(..., true)` 在当前事务内设置，提交或回滚后自动失效，不写入会话级配置、不修改连接默认值；每个被审计的写服务必须在自己的 `database.transaction` 内绑定一次，不允许依赖上一请求或上一事务上下文。`repositories/admin.py::set_write_context` 保持既有调用签名并委托共享助手设置 `ADMIN`，使 M6.1 七个管理写入口与既有测试兼容；`services/reservations.py` 的创建、取消、签到、提前结束分别在写事务内绑定 `STUDENT`、当前学生 id 与明确动作原因（如学生创建预约、学生取消预约、学生签到、学生提前结束）；`services/expiry.py` 的按需与周期过期结算在自身事务内绑定 `SYSTEM`、operator_id 为空与固定系统原因，确保创建预约前按用户过期与周期任务不会被记到上一管理员或学生名下；管理取消等管理写继续使用管理员会话 id 与用户填写原因。查询等只读事务不设置上下文也不产生审计。

`write_audit_log()` 在写入前校验上下文：`actor_role` 缺失、空白或不在三类内时抛出 `check_violation`；`ADMIN`/`STUDENT` 必须提供非空数字 operator_id、对应用户存在且其 `users.role` 与 actor_role 一致，并要求非空白 reason；`SYSTEM` 必须使 operator_id 为空（即使连接此前保存过管理员 id 也不得沿用），reason 使用系统固定说明且非空；校验失败时业务 DML 因语句异常回滚且不写审计。`audit_logs.operator_id` 写入真实用户 id；SYSTEM 写 NULL。审计查询通过左连接 `users` 推导 `operator_role`（ADMIN/STUDENT，NULL 视为 SYSTEM），不新增审计角色列；管理端接口与测试须覆盖同物理连接依次以管理员甲、管理员乙、系统结算、管理员甲（回滚）切换时每条审计的 operator_id/reason 隔离，不允许缺失操作人或前事务身份泄漏。既有学生接口响应与认证 Cookie 不新增任何操作者/审计字段。

### 审计与违约只读查询及权限
新增 `GET /api/admin/audit-logs` 与只读 `GET /api/admin/violations`（M6.1 未实现，A15 与 M6.2 Acceptance 10 要求日志与违约管理端点对匿名/学生拒绝）。全部路由复用 `require_admin`，鉴权先于参数与对象检查：匿名、过期、停用 401，学生与受限学生 403，管理员只读成功；不提供审计新增、修改、删除或违约写入入口，不执行数据库写操作。列表统一 `page`（从 1）与 `page_size`（默认 20，最大 100），返回 `{items,total,page,page_size}`，items 与 total 在同一只读 REPEATABLE READ 快照读取，稳定排序最终以 id 结尾。

- `GET /api/admin/audit-logs`：筛选 `operator_id`、`table_name`（限定被审计表白名单）、`record_id`、`operation`（INSERT/UPDATE/DELETE）、`from`、`to`（上海日期，闭区间，复用安全日区间助手；非法、from>to、最大日期无法构造上界返回 422 `VALIDATION_ERROR` 而不是 500）；默认按 `created_at DESC, id DESC`。每项返回 id、operator_id、operator_role、operation、table_name、record_id、old_data、new_data、reason、created_at；响应与日志不返回密码摘要、会话、令牌、SQL 或堆栈。
- `GET /api/admin/violations`：筛选 `user_id`、`reservation_id`、`from`、`to`（上海日期，同样安全边界与 422），分页返回 id、reservation_id、user_id、username、real_name、type、created_at；只返回最小学生标识与违约事实，不返回密码摘要或会话信息。
- 两个查询均用参数化 SQL，非法筛选值、未知表名/操作、非法页码返回 422 `VALIDATION_ERROR`；不依赖当前页推算全局统计；空结果 `items=[]`、`total=0`；错误体沿用 `{code,message}`。M6.2 不新增管理页面，查询走 API 与真实数据库测试；M6.3 再接入 Vue 列表、详情、脱敏展示与 A15 端到端。

### DDL 安装、重复执行与失败恢复
`database/06_triggers.sql` 在保留既有状态守卫与更新时间函数/触发器的基础上追加 `CREATE OR REPLACE FUNCTION write_audit_log()` 及每个被审计表的 `DROP TRIGGER IF EXISTS`、`CREATE TRIGGER`，文件保持 UTF-8 无 BOM、LF，所有对象可重复执行；`database/init.sql` 已经包含 06 号脚本，初始化顺序保持 01/02/05/06 不变，不改 01/02/05。未来实施时仅在已授权的 `127.0.0.1:5432/quietseat_test` 通过独立事务应用（例如 `psql -X -v ON_ERROR_STOP=1 -1 -f database/06_triggers.sql`），任一语句失败整体回滚；若历史上已有部分对象，重新执行该幂等脚本可安全替换函数与触发器，不触碰业务数据行、不重置序列。验证触发器与函数清单、测试重复执行两次输出稳定且 `audit_logs` 行数不变、异常事务中创建的触发器/函数回滚不残留；`database/README.md` 记录安装、重跑、失败恢复与直接 SQL 调用函数需先绑定系统上下文的说明。失败恢复坚持保留现场、检查既有函数/触发器与约束，必要时由用户授权后按脚本重试，不使用清库或 DDL 删除业务数据。

## 验收标准
成功条件为：审计触发器在真实 PostgreSQL 上覆盖管理员维护座位/房间/计划/闭馆/限制/管理取消、学生预约动作与系统结算，字段白名单与敏感排除通过哨兵测试；事务内上下文区分 ADMIN/STUDENT/SYSTEM，复用连接、多管理员并发与缺失上下文拒绝均正确；业务与审计同事务原子回滚，无变化与重复操作不产生重复审计，多行操作逐行准确对账；审计与违约只读查询按权限、脱敏、筛选、稳定分页与日期边界通过；DDL 可重复执行并具备失败恢复说明；既有 108 项后端与 101 项前端基线保留并通过，新增测试数、跳过数与真实/模拟边界写入证据。具体判据见 AC01 至 AC10，所有回滚、触发器、权限与查询用例使用临时隔离夹具并清理核对基线。

## 风险与应对措施
- 触发器阻断既有测试或服务路径：新增审计触发器会让所有直接 SQL 变更被审计表要求上下文；逐项梳理 `test_admin.py`、`test_admin_concurrency.py`、`test_reservations*.py`、`test_expiry.py`、`test_triggers.py` 的直接 SQL 夹具并绑定对应测试上下文或改用真实服务，保留 108 项断言不删除不弱化；M6.1 中“仅三个触发器”的断言更新为 M6.2 预期审计触发器集合，同时保留无 sessions/audit_logs 触发器的负向断言。
- 审计行污染测试基线：触发器生效后每次测试写操作都会新增 `audit_logs`，现有夹具清理未删除审计行会导致计数失败；所有夹具按临时 operator_id/record_id/标记逆依赖清理审计行，删除用户前先清理引用日志，恢复 `audit_logs=0` 与九表基线，禁止修改演示数据或重置序列。
- 身份串用或伪造：使用会话级设置或连接复用可能把上一管理员身份带入系统结算；统一事务局部绑定、每次写事务显式设置、触发器校验角色/用户匹配、SYSTEM 必须清空 operator_id、事后验证上下文失效，测试覆盖同连接管理员甲→管理员乙→系统→管理员甲回滚与缺失上下文拒绝。
- 敏感数据泄漏：禁止整行转存，使用显式白名单 `jsonb_build_object` 与 changed-only UPDATE；不审计 sessions/audit_logs，不收录 password_hash、用户名/真名、layout_config、image_url、时间戳元数据；用虚构敏感哨兵扫描审计 JSON、查询响应、日志与截图；所有查询仅管理员可读。
- 审计失败或异常被吞：触发器不捕获异常、不使用 autonomous 事务或后台写入；业务后强制抛错、无效上下文与触发器错误均须回滚业务与日志，独立连接核对；禁止全局 `Exception` 捕获掩盖审计失败。
- 无变化/重复操作噪声：UPDATE 仅白名单字段有 `IS DISTINCT FROM` 差异才写日志，重复取消/签到/解除不更新业务行时不产生新增日志；多行操作按实际变更行记录，测试核对旧值/新值键与数量。
- 既有数据与时间边界：`from/to` 日期查询遇到第 9999-12-31 日等无法构造上界返回 422 而非 500；不执行全库过期扫描、不触碰演示数据，临时系统结算仅针对临时用户范围。
- 范围与阶段蔓延：不修改表结构、列、索引、前端、依赖、Harness、Hooks 或历史证据；不提前建设 M6.3 管理界面或 M7 统计；未来 DDL 安装与测试夹具权限在批准后单独执行，本轮仅停在计划审批。

## 待决策事项
1. 是否确认审计表与字段白名单按上表执行：users 仅 UPDATE restricted_until；study_rooms/seats/room_schedules/room_closures/reservations/violations 按列出字段与 INSERT/UPDATE/DELETE；sessions、audit_logs 不设审计触发器；reservations 包含 user_id/seat_id 等业务字段但不含 created_at/updated_at，closures 不将业务原因重复写入 old/new 而由 audit_logs.reason 记录；UPDATE 仅保存发生变化的允许字段键，INSERT/DELETE 保存完整白名单。若要求 UPDATE 保存全部白名单字段或调整某表字段，请在批准时指定。
2. 是否确认操作者上下文采用 `quietseat.actor_role`（ADMIN、STUDENT、SYSTEM）加既有 `quietseat.operator_id`、`quietseat.audit_reason` 的事务局部约定；管理员/学生必须有真实匹配用户，系统必须 operator_id 为空并使用固定系统原因；触发器对缺失、空白、角色不匹配或未知角色抛出 `check_violation` 并回滚业务；不新增角色列，审计查询通过关联 users 推导 operator_role。
3. 是否确认周计划 record_id 采用 `room_id:weekday` 组合文本，其他表采用主键 id 字符串；审计查询返回字段包含 operator_role，不返回用户名/真名；审计与违约查询的 from/to 采用上海日期闭区间，非法与 9999-12-31 等不可构造上界返回 422 `VALIDATION_ERROR`；`GET /api/admin/violations` 作为只读接口纳入 M6.2 以满足 A15 与 Acceptance 10 的 403 检查。
4. 是否确认 M6.2 不改数据库表、列、索引与初始化顺序，只在 `database/06_triggers.sql` 追加幂等函数/触发器；不建设管理界面，但因任务处于 M6 阶段 Harness 必测 `ui` 仅执行既有页面真实浏览器只读回归烟测并保留真实 PNG/视口。
5. 是否批准后续实施阶段的限定授权：仅在 `127.0.0.1:5432/quietseat_test` 应用/重复执行 `06_triggers.sql`（仅函数与触发器，无表/列/索引变更）、使用带唯一标记的临时管理员/学生/房间/座位/计划/闭馆/预约/违约/审计/会话夹具执行真实触发器、回滚、连接复用、并发与查询测试并清理恢复九表基线与 `audit_logs=0`；允许临时回环测试档案 uvicorn/Vite 与真实浏览器既有页面烟测；禁止修改演示数据、全库过期扫描、清库、TRUNCATE、重置序列、修改系统时间、访问其他数据库、修改前端/Harness/Hooks/历史证据或新增依赖。

---

## 基线与依赖
分支 `feat/m6.2-audit-triggers` 由已同步的 develop `0412d01048b5586f8903e5f219eae58a485a180f` 经 `task.py create` 创建；M6.1 已验收、合入、发布并归档，任务提交 `fd56572`，无其他活动任务。后端基线为 108 项真实数据库/接口测试（M5 76 项 + M6.1 管理 API 11 项 + 并发 21 项），前端基线为 Vue 3.5.43、vue-router 4.6.5、Vite 7.3.6、TypeScript 5.9.3，20 套件 101 项；`package-lock.json` 不变。`quietseat_test` 基线为 9 表：`users=302`（学生 300、管理员 2、受限 60）、`study_rooms=5`、`seats=216`（维修 4）、`room_schedules=35`、`room_closures=0`、`reservations=10000`（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、`violations=800`、`audit_logs=0`、`sessions=0`；既有触发器为 `reservations_state_guard`、`reservations_updated_at`、`users_updated_at`，`audit_logs` 已存在但无触发器。实现依据为 `docs/requirements.md` R06/R09/R10、`docs/acceptance.md` A15、M6 交接 README/Contract/Acceptance 的 M6.2 条目 08～10、路线图 `docs/superpowers/plans/2026-12-21-quietseat.md`、`docs/design.md`、`database/01_schema.sql`、`database/06_triggers.sql` 与 M6.1 实际 `set_write_context`/服务代码及归档证据。实施技能按执行手册路由：计划 writing-plans，业务代码 tdd/test-driven-development，故障 systematic-debugging，真实数据库与浏览器烟测按 harness，交付前 code-review；不新增依赖。

## 文件与权限
本计划阶段仅创建任务材料 `docs/tasks/active/M6.2/` 与计划文件；不执行 DDL、不安装触发器、不启动服务、不连接或写入数据库、不变更环境配置、不安装依赖、不修改业务源码、frontend、scripts、Harness、Git Hooks 或历史证据，不提交推送。实施阶段允许追加/修改 `database/06_triggers.sql`、`database/README.md`、`backend/app/services/audit.py`（新增）、`backend/app/repositories/audit.py`（新增）、`backend/app/repositories/admin.py`（上下文委托与只读查询）、`backend/app/services/admin.py`、`backend/app/services/reservations.py`、`backend/app/services/expiry.py`、`backend/app/api/admin.py`、`backend/tests/test_audit.py`（新增）及既有相关测试的上下文绑定、审计行清理与触发器清单断言更新、`docs/design.md`、`README.md` 与本任务材料/证据；不修改 `database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`init.sql`、`session`/认证契约、前端、`scripts/`、`AGENTS.md`、`docs/harness.md`、`docs/tasks/archive/`、`docs/evidence/`、`config/`、`package-lock.json`、Git 配置或项目 Hooks；不改写 M6.1 封存材料。后续实施需单独批准的数据库与测试权限严格限定 `127.0.0.1:5432/quietseat_test`：仅允许在事务中应用或重复执行 `06_triggers.sql` 的函数/触发器（不修改表、列、索引或演示数据）、创建并清理带唯一标记的临时管理员/学生/会话/房间/座位/计划/闭馆/预约/违约/审计夹具、按临时用户范围执行系统过期结算、真实数据库触发器/回滚/连接复用/并发/查询验证、完整回归与临时回环 uvicorn/Vite/真实浏览器既有页面烟测；允许在测试专用代码中使用受控时钟、独立连接与同步屏障，结束后停止进程、清理临时脚本与全部临时数据并核对九表基线与 `audit_logs=0`。禁止修改演示账号/数据、全库扫描过期、启用周期任务、清库、TRUNCATE、重置序列、修改表结构/列/索引、修改系统时间、访问其他数据库、修改前端/Harness/Hooks/历史证据或新增依赖，禁止将凭据/会话/令牌写入日志或证据。

## 顺序步骤
1. 核对 M6 交接 Acceptance 08～10、M6.1 上下文/锁/查询实现与现有 108 后端、101 前端基线，冻结被审计表、白名单、记录键和三类主体规则。
2. 先编写触发器失败反例：缺失/空白/未知角色、operator_id 与角色不匹配、系统携带旧 operator_id、敏感哨兵、无变化与重复更新、守卫拒绝与审计失败回滚。
3. 先编写真实数据库正反用例：管理员维护座位/房间/计划/闭馆/限制/管理取消、学生创建/取消/签到/结束、系统结算、多行操作与复合键定位。
4. 在 `database/06_triggers.sql` 追加 `write_audit_log()` 与幂等触发器，使用显式白名单 JSON、UPDATE 变化比较与统一记录键，不修改表结构。
5. 新增共享上下文助手并接入 M6.1 管理写、学生预约写与系统过期结算，落实 `quietseat.actor_role`/operator_id/reason 的事务局部绑定与角色校验。
6. 适配既有测试夹具的上下文绑定、审计行逆依赖清理与触发器清单断言，保留全部 108 项后端断言并新增审计测试，不改学生与既有管理接口契约。
7. 实现管理员只读 `GET /api/admin/audit-logs` 与 `GET /api/admin/violations`，完成鉴权、筛选、稳定分页、同快照与日期安全边界。
8. 编写审计/违约查询权限与脱敏测试，覆盖匿名/过期/学生 401/403、敏感哨兵、筛选边界、空结果、分页一致与日期 422。
9. 验证 DDL 重复执行、单事务失败回滚、触发器/函数清单与初始化顺序；核对无 sessions/audit_logs 审计触发器且表结构列不变。
10. 运行目标 pytest 与真实数据库正反/回滚/连接复用/并发用例，以独立连接对账业务行、审计行、操作者、原因与多行计数。
11. 运行完整后端回归、静态检查、前端 101 项与类型/生产构建，清理临时夹具与审计行并核对九表基线与 `audit_logs=0`。
12. 使用真实 ego-browser 对既有管理员占位页与学生首页执行只读回归烟测，记录视口、错误监听与真实 PNG 尺寸，不建设管理界面。
13. 同步 `docs/design.md`、`database/README.md` 与 `README.md` 的审计触发器、上下文、查询、DDL 安装/重跑/失败恢复说明，核对范围无越界。
14. 检查差异、敏感信息、临时脚本与数据清理，准备报告、证据与逐项人工复核依据，停在 ACCEPTANCE 等待独立复核。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | `write_audit_log()` 与幂等触发器覆盖 users、study_rooms、seats、room_schedules、room_closures、reservations、violations，按显式白名单记录 INSERT/UPDATE/DELETE；UPDATE 仅记录实际变化字段，无变化不写；sessions/audit_logs 无审计触发器；审计 JSON 不含 password_hash、会话、令牌、layout_config、image_url 或整行用户信息，敏感哨兵扫描通过 | db、static、人工复核 |
| AC02 | 事务局部上下文区分 ADMIN、STUDENT、SYSTEM：M6.1 七个管理写、学生创建/取消/签到/提前结束与按需及周期过期结算分别绑定正确角色/operator_id/reason；缺失、空白、未知角色、角色与用户不匹配或 SYSTEM 携带旧 operator_id 被拒绝并回滚；同连接管理员甲→乙→系统→甲切换不串身份，提交/回滚后设置不泄漏 | db、api、人工复核 |
| AC03 | 业务写入与审计同事务：管理员维护座位/房间/计划/闭馆/限制/取消及学生/系统操作成功后审计行与业务行同连接可见；在业务写入后强制抛错或审计上下文失败时独立连接核对业务与 audit_logs 均无提交；状态守卫拒绝的非法转换不产生审计；无全局异常吞错 | db、api、人工复核 |
| AC04 | 重复取消/签到/解除限制与同值 UPDATE（含仅 updated_at 变化）不新增审计；一次事务多行（嵌套创建房间/座位/计划、多行更新）按实际变更行逐条记录 table_name、record_id、operation、old_data/new_data 与共同操作者和原因；周计划 record_id 以 room_id:weekday 可定位 | db、api、人工复核 |
| AC05 | GET `/api/admin/audit-logs` 按 operator_id、table_name、record_id、operation、from、to 稳定分页，items/total 同快照、空结果 total=0、非法筛选/最大日期上界返回 422 VALIDATION_ERROR 无 500；返回 operator_id/operator_role、操作、表、记录键、时间、原因与白名单 old_data/new_data；匿名/过期/停用 401、学生/受限学生 403，响应无密码摘要、会话、令牌、SQL 或堆栈 | api、db、人工复核 |
| AC06 | GET `/api/admin/violations` 只读返回违约事实与最小学生标识，按 user_id、reservation_id、from、to 分页筛选与安全日期边界通过；匿名 401、学生 403、管理员 200，不提供新增/修改/删除或写操作，敏感哨兵不泄露 | api、db、人工复核 |
| AC07 | `database/06_triggers.sql` 追加的函数/触发器使用 `CREATE OR REPLACE`/`DROP IF EXISTS`+`CREATE` 可重复执行，`init.sql` 顺序保持不变；在 quietseat_test 单事务应用或失败回滚后函数/触发器清单稳定、无表/列/索引/演示数据改动；database/README、docs/design、README 同步安装、重跑、失败恢复与直接 SQL 上下文说明 | static、db、人工复核 |
| AC08 | 既有 108 项后端测试（含 M6.1 管理/并发）全部保留并通过，仅做测试上下文绑定、审计行清理与 M6.2 触发器清单期望的必要适配且不弱化旧断言；新增审计/查询测试无跳过；前端 20 套件 101 项、静态检查、类型检查与生产构建全部通过，无新依赖或锁文件变化 | regression、static、build、人工复核 |
| AC09 | M6.2 不改前端，Harness 必测 ui 仅用真实 ego-browser 对既有管理员占位页与学生首页做只读回归烟测，记录视口、无横向溢出与错误监听、真实 PNG 及实际尺寸；管理界面与审计页面交互明确留待 M6.3 | ui、人工复核 |
| AC10 | 所有真实数据库测试只在 quietseat_test 使用带唯一标记的临时管理员/学生/会话/房间/座位/计划/闭馆/预约/违约/审计夹具；结束后逆依赖清理临时审计行与夹具，九表计数、演示快照与 audit_logs=0 恢复演示基线且序列未重置；未修改演示数据、表结构、历史证据或超出授权范围 | db、regression、人工复核 |

## 停止条件
本任务必测项为 api、build、db、regression、static、ui。static、build、regression 由 Harness 固定入口采集；api、db 为人工类证据，须将真实数据库触发器/上下文/回滚/查询与并发日志、脱敏响应、DDL 重跑与基线清理输出放入本轮缓存原始目录后经 `task.py collect` 导入；ui 证据须为真实浏览器既有页面 PNG/JPEG 与实际视口/尺寸记录。实施阶段按 testing 开轮次，依次完成固定项、人工联调、collect、preflight、verify、review，暂停在 ACCEPTANCE；review.md 为每条含人工复核的 AC 写独立依据行。未获用户明确批准前不得 start 或实施，不得执行 DDL/安装触发器/修改源码，未获明确验收前不得 accept、commit、push、archive，不得进入 M6.3 或 M7。若出现审计触发器阻断既有合法业务且无法在授权内兼容、敏感字段进入日志或响应、上下文身份串用、审计失败导致部分提交、真实数据库回滚/并发对账失败、基线或历史证据污染、需要修改表结构/前端/Harness/依赖或证据不可复现，立即保留现场并 fail 或 block，不放宽断言、不用模拟数据库或顺序请求冒充真实并发与审计验证，不自行扩大权限。
