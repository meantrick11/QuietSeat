# M6.2 · 数据库审计触发器与审计查询

## 建设背景
M6.1 已完成管理员鉴权、空间/座位维护、周计划、临时闭馆、学生限制、预约查询与管理取消后端，并通过验收归档于 develop `0412d01048b5586f8903e5f219eae58a485a180f`；现有后端 108 项测试（M5 基线 76 项加 M6.1 管理 API 11 项与并发 21 项）和前端 20 套件 101 项测试通过，`audit_logs` 仍为空，`sessions` 为空。当前数据库 `06_triggers.sql` 只有 `reservations_state_guard`、`reservations_updated_at` 与 `users_updated_at`，没有审计写入机制；M6.1 管理写仅通过 `repositories/admin.py::set_write_context` 在同一连接同一事务内设置 `quietseat.operator_id` 与 `quietseat.audit_reason`，学生创建、取消、签到、提前结束与过期结算尚未设置操作者上下文，`GET /api/admin/audit-logs` 与只读 `GET /api/admin/violations` 尚未实现。A15 要求管理员取消、解除限制及查看审计时记录身份、时间、原因和脱敏前后值且无会话凭据，学生越权返回 403。用户已批准本计划的技术决策，并要求实施前完成四项限定修订：一、解决演示数据初始化兼容性，使经 `init.sql` 安装审计触发器后的全新库仍能导入演示数据；二、适配历史测试与新审计语义，尤其是 `test_admin_concurrency.py` 回滚后 `audit_logs` 全表为 0 的旧断言；三、强化事务原子性并用真实故障注入验证；四、补充操作者业务归属校验与审计可信边界文档。本项在 M6.1 实际实现与数据库现有表结构基础上设计并实施审计触发器、事务上下文、审计/违约只读查询与真实数据库测试；不改前端、不改表结构，不进入 M6.3 管理界面或 M7 统计。

## 建设目标
以数据库触发器与管理查询保证业务变更与审计记录原子一致、身份可追溯且不泄露敏感信息。

## 预期成果
`database/06_triggers.sql` 增加 `write_audit_log()` 与幂等触发器，按已批准的七表白名单（users 仅 UPDATE `restricted_until`；study_rooms、seats、room_schedules、room_closures、reservations、violations 覆盖 INSERT/UPDATE/DELETE；sessions 与 audit_logs 不设审计触发器）记录完整白名单或仅变化字段，不记录 `password_hash`、会话、令牌、layout_config、image_url 或整行用户信息；审计插入失败或业务后抛错时业务与日志共同回滚。统一事务上下文明确区分 ADMIN、STUDENT、SYSTEM：通过 `set_config(..., true)` 在同一事务内绑定，复用连接切换管理员、学生或系统结算时身份与原因不串用；缺失或非法上下文、角色与用户不匹配、SYSTEM 携带非空操作者、学生操作关联其他学生预约、非管理员执行空间维护均被拒绝并回滚。`scripts/generate_demo_data.py` 仅增加审计上下文兼容性：在基础数据、历史预约、违约、限制与维修座位写入的实际事务内绑定 SYSTEM 上下文及独立演示初始化原因，保持预览不写库、空库检查、数据库隔离与失败整体回滚，不提供缺失上下文降级或跳过审计开关。新增管理员只读 `GET /api/admin/audit-logs`（operator_id、table_name、record_id、operation、上海日期闭区间筛选、稳定分页、同快照、脱敏白名单前后值与推导 operator_role）与 `GET /api/admin/violations`（学生、预约、日期筛选）。既有 108 项后端测试全部保留并按新语义精确适配，新增真实 PostgreSQL 正反测试覆盖白名单、归属校验、无变化更新、多行操作、回滚、连接复用、并发身份隔离、事务原子性与事务内可回滚审计故障注入、审计查询权限及演示数据导入路径兼容性；`database/tests/integrity.sql` 适配回滚事务上下文；文档明确当前测试库基线与全新初始化加演示导入后的审计基线、DDL 安装/重跑/失败恢复、`operator_role` 历史局限、上下文的可信边界、不承诺抵抗任意数据库权限操作者与自由文本敏感信息处理原则；M6.2 不建设管理界面。

## 实施方案
影响范围限于数据库触发器脚本、演示数据生成器的审计上下文兼容、完整性测试脚本、后端事务上下文与预约/过期/管理服务、审计与违约只读管理 API、真实数据库测试及既有测试夹具适配、相关设计文档；兼容现有学生与管理员 API 响应契约、M6.1 管理写锁序、预约状态守卫与更新时间触发器、当前测试库九表与 `audit_logs=0` 基线、108 项后端与 101 项前端基线；涉及 `database/06_triggers.sql`、`database/tests/integrity.sql`、`scripts/generate_demo_data.py`、`backend/app/services/audit.py`（新增）、`backend/app/repositories/audit.py`（新增）、`backend/app/repositories/admin.py`、`backend/app/services/admin.py`、`backend/app/services/reservations.py`、`backend/app/services/expiry.py`、`backend/app/api/admin.py`、`backend/tests/test_audit.py`（新增）及既有测试夹具上下文、逻辑清理与触发器清单断言更新、`database/README.md`、`docs/design.md`、`docs/data-dictionary.md`、`README.md` 与本任务材料/证据；不修改表结构、列类型、索引、01/02/05 号 SQL 或 `init.sql` 顺序，不修改前端、Harness、Hooks、依赖或历史封存材料。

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

`sessions` 与 `audit_logs` 不挂审计触发器，登录/登出与权限校验不写审计；房态布局 JSON、图片地址、用户档案与认证字段不进入任何审计 JSON。`audit_logs` 既有列 `operator_id`（系统结算与初始化为 NULL）、`operation`（INSERT/UPDATE/DELETE）、`table_name`、`record_id`、`old_data`、`new_data`、`reason`、`created_at` 已满足需求，不新增表、列或索引；周计划以 `room_id:weekday` 组合文本定位，其他单主键表以 id 字符串定位；一次事务影响多行时按表名、record_id、operation 与实际变更字段逐行对账。拒绝的业务操作（如触发器守卫、约束冲突、权限拒绝）不产生审计行；审计触发器不捕获和吞掉异常，审计插入失败向调用方抛出并使整个业务语句与事务回滚。

### 事务上下文、操作者分类、业务归属与身份隔离
在 `backend/app/repositories/audit.py` 集中定义设置名、三类角色常量、事务局部绑定函数与只读 SQL，在 `backend/app/services/audit.py` 提供上下文助手、参数校验与审计查询服务，避免仓储层依赖服务层或业务服务与查询服务循环依赖。沿用 `quietseat.operator_id`、`quietseat.audit_reason`，新增 `quietseat.actor_role`（仅允许 `ADMIN`、`STUDENT`、`SYSTEM`）。所有绑定均通过 `set_config(..., true)` 在当前事务内设置，提交或回滚后自动失效，不写入会话级配置、不修改连接默认值；每个被审计的写服务必须在自己的 `database.transaction` 内绑定一次，不允许依赖上一请求或上一事务上下文。`repositories/admin.py::set_write_context` 保持既有调用签名并委托共享助手设置 `ADMIN`；`services/reservations.py` 的创建、取消、签到、提前结束分别在写事务内绑定 `STUDENT`、当前学生 id 与明确动作原因；`services/expiry.py` 的按需与周期过期结算在自身事务内绑定 `SYSTEM`、空 operator_id 与固定系统结算原因；管理写继续使用管理员会话 id 与用户填写原因；查询等只读事务不设置上下文也不产生审计。

`write_audit_log()` 在写入前校验上下文与业务归属：`actor_role` 缺失、空白或不在三类内时抛出 `check_violation`；`ADMIN`/`STUDENT` 必须提供非空白数字 operator_id、对应用户存在且其 `users.role` 与 actor_role 一致，并要求非空白 reason；`SYSTEM` 必须使 operator_id 为空（即使连接此前保存过管理员 id 也不得沿用）且 reason 非空；角色匹配之外还校验业务归属：空间维护表（study_rooms、seats、room_schedules、room_closures）只允许 ADMIN 或系统初始化 SYSTEM，学生或角色不匹配者被拒绝；users 仅 ADMIN 或 SYSTEM 可更新 restricted_until；reservations 允许 ADMIN、SYSTEM 或 STUDENT，且 STUDENT 仅能操作 `user_id` 等于其 operator_id 的预约（INSERT 校验 NEW.user_id，UPDATE 校验 OLD 与 NEW，DELETE 校验 OLD），操作他人预约或以错误上下文绑定均被拒绝；violations 仅允许 SYSTEM（系统结算与初始化）写入。校验失败时业务 DML 因语句异常回滚且不写审计。`audit_logs.operator_id` 写入真实用户 id，SYSTEM 写 NULL。合法 SYSTEM 操作范围明确区分：演示数据初始化（基础数据、历史预约、违约、限制与维修座位，使用独立演示初始化原因）、系统过期结算（reservations/violations/users 限制更新，使用固定结算原因）、测试夹具（唯一标记临时数据，事务内或逆依赖清理，使用独立测试夹具原因）；测试夹具与演示初始化不得冒充业务用户上下文。审计查询通过左连接 `users` 推导 `operator_role`（ADMIN/STUDENT，NULL 视为 SYSTEM），不新增审计角色列；该推导基于查询时 `users.role`，属于历史局限：用户角色若日后变更，旧审计推导角色随之变化，当前不增加角色快照列。文档同时明确：事务上下文由应用服务层在事务内绑定并经触发器校验存在性、角色匹配与业务归属，但触发器无法证明设置上下文者的来源；当前审计面向应用层误用与遗漏，不承诺抵抗拥有任意数据库权限（可改函数、禁用触发器、直接改审计表）的操作者；reason、description、cancel_reason 等自由文本原样记录与返回，不得写入口令、令牌、会话或无关敏感信息，管理端只读展示按纯文本转义原则处理，不做 HTML 拼接或日志插值。管理端接口与测试须覆盖同物理连接依次以管理员甲、管理员乙、系统结算、管理员甲（回滚）切换时每条审计的 operator_id/reason 隔离，不允许缺失操作人或前事务身份泄漏。既有学生接口响应与认证 Cookie 不新增任何操作者/审计字段。

### 演示数据初始化兼容性与两条审计基线
`init.sql` 保持 01/02/05/06 顺序不变，因此全新库初始化时审计触发器先于演示数据导入安装。仅对 `scripts/generate_demo_data.py` 做最小兼容性修改：在 `apply_plan` 的基础数据写入事务与 `apply_reservations`、`rollback_check` 共用的历史预约写入事务开始处绑定事务局部 SYSTEM 上下文（actor_role=SYSTEM、operator_id 空、独立原因“演示数据初始化”），不修改已有数据生成规则、随机种子、数量、时间分布、状态分布、密码方案或布尔判定；保持默认预览不连接数据库、空库/基础数据完整性检查、仅允许 quietseat_test 回环写入、`--inject-failure` 整批回滚等既有能力；不得允许缺失上下文自动降级为 SYSTEM，不得增加通用跳过审计开关，不得禁用正式审计触发器规避验证。基线明确区分：当前既有 `quietseat_test` 在本轮测试清理后的既有基线为九表演示数据不变且 `audit_logs=0`；今后全新初始化并按既定参数导入演示数据后的预期审计基线为：基础阶段 256 条 INSERT 审计（study_rooms 5、seats 216、room_schedules 35；users 为 INSERT 不设审计触发），预约阶段 10864 条（reservations 10000 条 INSERT、violations 800 条 INSERT、users 限制更新 60 条 UPDATE、seats 维修状态 4 条 UPDATE），合计 11116 条，operator_id 全为 NULL、reason 为演示数据初始化。本轮不授权清空现有测试库、重新导入演示数据或创建其他数据库；兼容性通过隔离临时夹具、导入路径测试、事务回滚演练或其他等价方法验证：包括在回滚事务内以唯一标记夹具调用生成器实际写入路径与上下文助手，核对无上下文被拒、SYSTEM 上下文写入产生预期白名单审计、注入失败后业务与审计整体回滚、审计触发器保持启用且未被跳过，以及静态核对生成参数与分发逻辑未变；若完整空库重建无法在授权范围内实测，报告与证据必须明确披露，不得宣称已完成真实全新初始化验证。

### 事务原子性与真实故障注入
分别验证四类场景，并以独立连接核对业务行最终值、审计新增数量及敏感字段：正常业务与审计在同一事务共同提交且独立连接可见；业务写入及审计插入完成后主动抛错，业务与审计共同回滚；审计写入本身失败导致业务整体回滚；多行操作中途失败不产生部分业务或审计提交。故障注入仅在 `quietseat_test` 隔离测试事务内、针对唯一标记夹具实施可回滚注入：测试事务内创建唯一命名的临时触发器函数并在 `audit_logs` 上创建仅匹配该唯一标记记录键的临时触发器（或等价事务内机制）使对应审计插入抛出异常，断言异常后业务与审计均未提交；事务回滚后核对 `pg_trigger`、`pg_proc` 无该临时对象残留，不替换、不停用、不删除任何既有业务触发器与正式审计触发器，不触碰演示数据，不留测试专用数据库对象。多行场景用唯一标记夹具执行同语句多行插入或多行更新并在中途触发审计故障或约束失败，核对整条语句与事务零部分提交。

### 历史测试与新审计语义适配
全面核对现有 108 项后端测试中的审计断言、触发器清单断言、临时夹具、直接 SQL 与清理断言；允许必要的上下文绑定与兼容性调整，保留原业务验证意图，不删除原测试、不降低断言强度、不跳过测试。`test_admin_concurrency.py` 中管理员维护回滚后 `audit_logs` 全表为 0 的失效断言改为按操作对象、操作者、record_id、operation 与前后基线核对：验证已回滚管理员操作对对应记录新增审计为 0、随后成功的学生创建预约新增 1 条 operator 为该学生且 operation=INSERT、table_name=reservations、record_id 为该预约 id 的审计、其他记录不受影响。夹具直接 SQL 写入被审计表时绑定对应 SYSTEM/ADMIN/STUDENT 临时上下文；清理阶段绑定上下文并在删除用户前按夹具 record_id、表名、操作者等精确条件逆依赖删除本轮夹具审计行，恢复正常测试库 `audit_logs=0` 基线且不误删演示或其他数据；原始连接中的直接 UPDATE（如持有锁期间模拟并发）在同一事务内绑定适用上下文。触发器清单断言更新为 M6.2 预期集合（既有三个触发器加七个审计触发器），保留 sessions 与 audit_logs 无审计触发器的负向断言。`database/tests/integrity.sql` 在其回滚事务开始处绑定 SYSTEM 测试上下文，保持 A03/A04 断言与回滚语义不变。每一类旧断言调整在报告与 execution 中说明原因和替代验证依据。

### 审计与违约只读查询及权限
新增 `GET /api/admin/audit-logs` 与只读 `GET /api/admin/violations`（M6.1 未实现，A15 与 M6.2 Acceptance 10 要求日志与违约管理端点对匿名/学生拒绝）。全部路由复用 `require_admin`，鉴权先于参数与对象检查：匿名、过期、停用 401，学生与受限学生 403，管理员只读成功；不提供审计新增、修改、删除或违约写入入口，不执行数据库写操作。列表统一 `page`（从 1）与 `page_size`（默认 20，最大 100），返回 `{items,total,page,page_size}`，items 与 total 在同一只读 REPEATABLE READ 快照读取，稳定排序最终以 id 结尾。

- `GET /api/admin/audit-logs`：筛选 `operator_id`、`table_name`（限定被审计表白名单）、`record_id`、`operation`（INSERT/UPDATE/DELETE）、`from`、`to`（上海日期，闭区间，复用安全日区间助手；非法日期、from>to、9999-12-31 等最大日期无法构造上界返回 422 `VALIDATION_ERROR` 而不是 500）；默认按 `created_at DESC, id DESC`。每项返回 id、operator_id、operator_role、operation、table_name、record_id、old_data、new_data、reason、created_at；响应与日志不返回密码摘要、会话、令牌、SQL 或堆栈。
- `GET /api/admin/violations`：筛选 `user_id`、`reservation_id`、`from`、`to`（上海日期，同样安全边界与 422），分页返回 id、reservation_id、user_id、username、real_name、type、created_at；只返回最小学生标识与违约事实，不返回密码摘要或会话信息。
- 两个查询均用参数化 SQL，非法筛选值、未知表名/操作、非法页码返回 422 `VALIDATION_ERROR`；不依赖当前页推算全局统计；空结果 `items=[]`、`total=0`；错误体沿用 `{code,message}`。M6.2 不新增管理页面，查询走 API 与真实数据库测试；M6.3 再接入 Vue 列表、详情、脱敏展示与 A15 端到端。

### DDL 安装、重复执行与失败恢复
`database/06_triggers.sql` 在保留既有状态守卫与更新时间函数/触发器的基础上追加 `CREATE OR REPLACE FUNCTION write_audit_log()` 及每个被审计表的 `DROP TRIGGER IF EXISTS`、`CREATE TRIGGER`，文件保持 UTF-8 无 BOM、LF，所有对象可重复执行；`database/init.sql` 已包含 06 号脚本，初始化顺序保持 01/02/05/06 不变，不改 01/02/05。仅在已授权的 `127.0.0.1:5432/quietseat_test` 通过独立事务应用（例如 `psql -X -v ON_ERROR_STOP=1 -1 -f database/06_triggers.sql`），任一语句失败整体回滚；重新执行该幂等脚本可安全替换函数与触发器，不触碰业务数据行、不重置序列。验证触发器与函数清单、重复执行两次输出稳定且 `audit_logs` 行数不变、异常事务中创建的触发器/函数回滚不残留；`database/README.md` 记录安装、重跑、失败恢复、直接 SQL 写入需先绑定事务上下文、演示导入兼容与审计基线差异、`operator_role` 历史局限、上下文可信边界与自由文本原则。失败恢复坚持保留现场、检查既有函数/触发器与约束，必要时由用户授权后按脚本重试，不使用清库或 DDL 删除业务数据。

## 验收标准
成功条件为：审计触发器在真实 PostgreSQL 上覆盖管理员维护座位/房间/计划/闭馆/限制/管理取消、学生预约动作与系统结算，字段白名单与敏感排除通过哨兵测试；事务内上下文区分 ADMIN/STUDENT/SYSTEM 并校验角色存在且匹配与业务归属，复用连接、多管理员并发、错误归属与缺失上下文拒绝均正确；业务与审计同事务原子回滚，正常提交、业务后抛错、审计插入失败与多行中途失败均经独立连接核对，事务内故障注入对象无残留；无变化与重复操作不产生重复审计，多行操作逐行准确对账；审计与违约只读查询按权限、脱敏、筛选、稳定分页与日期边界通过；演示数据生成器在真实触发器启用下以 SYSTEM 上下文兼容导入路径且保持既有生成规则、预览、隔离与回滚，兼容性验证边界与未实测项如实披露；既有 108 项后端测试经精确适配全部保留并通过且逐类说明调整原因，前端 101 项基线保留；文档同步完成 DDL 与可信边界说明。具体判据见 AC01 至 AC14，所有回滚、触发器、权限、故障注入与查询用例使用临时隔离夹具并清理核对基线。

## 风险与应对措施
- 触发器阻断既有测试或服务路径：新增审计触发器会让所有直接 SQL 变更被审计表要求上下文；逐项梳理 `test_admin.py`、`test_admin_concurrency.py`、`test_reservations*.py`、`test_expiry.py`、`test_rooms.py`、`test_triggers.py`、`database/tests/integrity.sql` 的直接 SQL 夹具并绑定对应测试上下文，保留 108 项断言不删除不弱化；M6.1 中“仅三个触发器”的断言更新为 M6.2 预期审计触发器集合，同时保留无 sessions/audit_logs 触发器的负向断言。
- 演示数据初始化被新触发器阻断：`init.sql` 安装 06 后导入演示数据会在无上下文写入时失败；按授权仅修改生成器在写事务内绑定 SYSTEM 演示初始化原因，不增加跳过开关或关闭触发器；通过回滚事务内夹具调用实际写入路径、注入失败回滚与静态参数核对验证兼容性，明确披露未执行真实全新空库重建。
- 审计行污染测试基线：触发器生效后每次测试写操作都会新增 `audit_logs`，现有夹具清理未删除审计行会导致计数失败；所有夹具按临时 operator_id、record_id、表名精确逆依赖清理审计行，删除用户前先清理引用日志，恢复 `audit_logs=0` 与九表基线，禁止修改演示数据或重置序列。
- 身份串用或错误归属：使用会话级设置或连接复用可能把上一管理员身份带入系统结算；统一事务局部绑定、每次写事务显式设置、触发器校验角色/用户匹配、学生本人归属、空间维护仅管理员、SYSTEM 必须清空 operator_id，测试覆盖同连接管理员甲→管理员乙→系统→管理员甲回滚、学生操作他人预约、非管理员空间维护、系统携带旧身份与缺失上下文拒绝。
- 敏感数据泄漏：禁止整行转存，使用显式白名单 `jsonb_build_object` 与 changed-only UPDATE；不审计 sessions/audit_logs，不收录 password_hash、用户名/真名、layout_config、image_url、时间戳元数据；用虚构敏感哨兵扫描审计 JSON、查询响应、日志与截图；所有查询仅管理员可读。
- 审计失败或异常被吞：触发器不捕获异常、不使用 autonomous 事务或后台写入；业务后强制抛错、无效上下文、审计临时故障注入与触发器错误均须回滚业务与日志，独立连接核对；故障注入对象仅存在于回滚事务内且核实无残留；禁止全局 `Exception` 捕获掩盖审计失败。
- 无变化/重复操作噪声：UPDATE 仅白名单字段有 `IS DISTINCT FROM` 差异才写日志，重复取消/签到/解除不更新业务行时不产生新增日志；多行操作按实际变更行记录，测试核对旧值/新值键与数量。
- 既有数据与时间边界：`from/to` 日期查询遇到第 9999-12-31 日等无法构造上界返回 422 而非 500；不执行全库过期扫描、不触碰演示数据，临时系统结算仅针对临时用户范围；不清理现有测试库或重新导入演示数据。
- 范围与阶段蔓延：不修改表结构、列、索引、前端、依赖、Harness、Hooks 或历史证据；不提前建设 M6.3 管理界面或 M7 统计；正式审计触发器保留在测试库，不在清理阶段删除；完成后停在 ACCEPTANCE 等待独立复核。

## 待决策事项
用户已批准 M6.2 实施计划并确认以下决策，无新增待决事项：1）七表审计白名单与 users 仅 `restricted_until`；UPDATE 仅保存实际变化字段，INSERT/DELETE 保存完整允许字段；sessions、audit_logs 不设触发器。2）ADMIN、STUDENT、SYSTEM 三类事务局部上下文通过 `set_config(..., true)` 在同一事务绑定；SYSTEM 使用空 operator_id 与明确系统原因。3）`room_id:weekday` 组合记录键、上海时区日期筛选、安全日期边界与稳定分页；提供只读 `GET /api/admin/audit-logs` 与 `GET /api/admin/violations`。4）不新增表、列、索引，不改变初始化依赖顺序；不建设管理端前端，ui 仅执行既有页面真实烟测。限定修订四项已纳入本计划：演示数据初始化兼容性与两条基线区分、历史测试精确适配、事务原子性与事务内可回滚审计故障注入、操作者业务归属与审计可信边界；授权严格限定 `127.0.0.1:5432/quietseat_test` 的函数/触发器安装与重复执行、唯一标记临时夹具、临时用户范围过期结算、真实独立连接与并发/回滚/连接复用/故障注入测试、完整回归与前端构建、临时回环服务与既有页面真实浏览器烟测、仅清理本轮明确归属的临时数据和临时审计记录；禁止修改既有演示数据、清库/TRUNCATE/重置序列、全库过期扫描或周期任务、改表结构/列/索引、访问其他数据库、改系统时间、改前端/Harness/Hooks/历史证据、安装升级依赖及把真实凭据/令牌/会话写入日志或证据。

---

## 基线与依赖
分支 `feat/m6.2-audit-triggers` 由已同步的 develop `0412d01048b5586f8903e5f219eae58a485a180f` 经 `task.py create` 创建；M6.1 已验收、合入、发布并归档，任务提交 `fd56572`，无其他活动任务。后端基线为 108 项真实数据库/接口测试（M5 76 项 + M6.1 管理 API 11 项 + 并发 21 项），前端基线为 Vue 3.5.43、vue-router 4.6.5、Vite 7.3.6、TypeScript 5.9.3，20 套件 101 项；`package-lock.json` 不变。当前 `quietseat_test` 基线为 9 表：`users=302`（学生 300、管理员 2、受限 60）、`study_rooms=5`、`seats=216`（维修 4）、`room_schedules=35`、`room_closures=0`、`reservations=10000`（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、`violations=800`、`audit_logs=0`、`sessions=0`；既有触发器为 `reservations_state_guard`、`reservations_updated_at`、`users_updated_at`，`audit_logs` 已存在但无触发器。今后全新初始化并导入演示数据后的预期审计基线为 11116 条（基础阶段 256、预约阶段 10864，operator_id 全空）；两条基线在文档与证据中分别标注。实现依据为 `docs/requirements.md` R06/R09/R10、`docs/acceptance.md` A15、M6 交接 README/Contract/Acceptance 的 M6.2 条目 08～10、路线图 `docs/superpowers/plans/2026-12-21-quietseat.md`、`docs/design.md`、`database/01_schema.sql`、`database/06_triggers.sql`、M6.1 实际 `set_write_context`/服务代码及归档证据。实施技能按执行手册路由：计划 writing-plans，业务代码 tdd/test-driven-development，故障 systematic-debugging，真实数据库与浏览器烟测按 harness，交付前 code-review；不新增依赖。

## 文件与权限
本计划阶段仅创建任务材料 `docs/tasks/active/M6.2/` 与计划文件；不执行 DDL、不安装触发器、不启动服务、不连接或写入数据库、不变更环境配置、不安装依赖、不修改业务源码、frontend、Harness、Git Hooks 或历史证据，不提交推送。实施阶段允许追加/修改 `database/06_triggers.sql`、`database/tests/integrity.sql`、`scripts/generate_demo_data.py`（仅审计上下文兼容，不改数据生成规则/种子/数量/分布及既有预览、隔离、回滚能力）、`database/README.md`、`backend/app/services/audit.py`（新增）、`backend/app/repositories/audit.py`（新增）、`backend/app/repositories/admin.py`（上下文委托）、`backend/app/services/admin.py`、`backend/app/services/reservations.py`、`backend/app/services/expiry.py`、`backend/app/api/admin.py`、`backend/tests/test_audit.py`（新增）及既有相关测试的上下文绑定、逻辑清理与触发器清单断言更新、`docs/design.md`、`docs/data-dictionary.md`、`README.md` 与本任务材料/证据；不修改 `database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`init.sql`、`session`/认证契约、前端、Harness、`AGENTS.md`、`docs/harness.md`、`docs/tasks/archive/`、`docs/evidence/`、`config/`、`package-lock.json`、Git 配置或项目 Hooks；不改写 M6.1 封存材料。数据库与测试权限严格限定 `127.0.0.1:5432/quietseat_test`：仅允许安装、重复执行及失败回滚验证 `06_triggers.sql` 的函数/触发器（不修改表、列、索引或演示数据）、创建并清理带唯一标记的临时管理员/学生/会话/房间/座位/计划/闭馆/预约/违约/审计夹具、按临时用户范围执行系统过期结算、真实独立连接/并发屏障/回滚/连接复用/审计故障注入测试、完整后端回归与前端 101 项及类型/构建、临时回环服务与真实浏览器既有页面只读烟测；故障注入对象仅在隔离测试事务内创建并在回滚后核对无残留，正式审计触发器保留在测试库不在清理阶段删除；结束后停止进程、清理临时脚本、仅清理本轮明确归属的临时数据与审计记录并核对九表基线、审计基线、演示数据快照、触发器清单、临时对象残留、序列未回退与进程状态。禁止修改演示账号/数据、清库/TRUNCATE/重置序列、全库扫描过期、启用周期任务、修改表结构/列/索引、访问其他数据库、修改系统时间、修改前端/Harness/Hooks/历史证据或新增依赖，禁止将真实凭据/会话/令牌写入日志或证据。

## 顺序步骤
1. 核对 M6 交接条目 08～10、M6.1 上下文/锁/查询实现与现有 108 后端、101 前端基线，冻结被审计表、白名单、记录键、三类主体规则与审计基线口径。
2. 先编写触发器失败反例：缺失/空白/未知角色、operator_id 与角色不匹配、系统携带旧 operator_id、学生操作他人预约、非管理员空间维护、敏感哨兵、无变化与重复更新、守卫拒绝与审计失败回滚。
3. 先编写真实数据库正反用例：管理员维护座位/房间/计划/闭馆/限制/管理取消、学生创建/取消/签到/结束、系统结算、多行操作与复合键定位、连接复用与回滚后上下文隔离。
4. 先编写演示数据导入路径兼容性失败用例：在回滚事务内以唯一标记夹具调用生成器写入路径，验证无上下文被拒与绑定 SYSTEM 演示原因后审计正确、注入失败整体回滚且未绕过触发器。
5. 在 `database/06_triggers.sql` 追加 `write_audit_log()` 与幂等触发器，使用显式白名单 JSON、UPDATE 变化比较、统一记录键、角色与业务归属校验，不修改表结构。
6. 新增 `repositories/audit.py`（上下文常量、绑定与只读 SQL）与 `services/audit.py`（上下文助手、参数校验与查询服务），保持数据访问与业务服务解耦无循环依赖。
7. 接入管理写（委托 ADMIN）、学生预约写（STUDENT 本人）与系统过期结算（SYSTEM 空操作者），落实事务局部绑定、角色归属与旧上下文失效。
8. 仅对 `scripts/generate_demo_data.py` 增加实际写入事务内 SYSTEM 演示初始化上下文绑定，保持数据生成规则、种子、数量、分布、预览、空库检查、隔离与整体回滚。
9. 适配既有测试夹具上下文绑定、直接 SQL、逻辑清理与触发器清单断言；改造 `test_admin_concurrency.py` 全表零断言为按对象/操作者/record_id/operation 与前后基线核对；更新 `integrity.sql` 回滚上下文。
10. 实现管理员只读 `GET /api/admin/audit-logs` 与 `GET /api/admin/violations`，完成鉴权、筛选、稳定分页、同快照与上海日期安全边界。
11. 编写审计/违约查询权限与脱敏测试，覆盖匿名/过期/停用 401、学生/受限学生 403、敏感哨兵、筛选边界、空结果、分页一致与日期 422。
12. 编写事务原子性与真实故障注入用例：正常共同提交、业务后抛错共同回滚、审计插入失败回滚、多行中途失败无部分提交，独立连接核对业务行、审计数与敏感字段并核对临时注入对象无残留。
13. 验证 DDL 重复执行、单事务失败回滚、触发器/函数清单与初始化顺序；核对无 sessions/audit_logs 审计触发器且表结构列索引不变。
14. 运行完整后端回归、静态检查、前端 101 项与类型/生产构建，清理临时夹具与审计行并核对九表基线、审计基线、演示快照、触发器清单与序列未回退。
15. 使用真实 ego-browser 对既有管理员占位页与学生首页执行只读回归烟测，记录视口、错误监听与真实 PNG 尺寸，不建设管理界面。
16. 同步 `database/README.md`、`docs/design.md`、`docs/data-dictionary.md` 与 `README.md` 的审计触发器、演示初始化兼容与双基线、历史测试适配、DDL 安装/重跑/失败恢复、operator_role 局限、上下文可信边界与自由文本原则；核对差异与清理并停在待验收状态。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | `write_audit_log()` 与幂等触发器覆盖 users、study_rooms、seats、room_schedules、room_closures、reservations、violations，按显式白名单记录 INSERT/UPDATE/DELETE；UPDATE 仅记录实际变化字段，无变化不写；sessions/audit_logs 无审计触发器；审计 JSON 不含 password_hash、会话、令牌、layout_config、image_url 或整行用户信息，敏感哨兵扫描通过 | db、static、人工复核 |
| AC02 | 事务局部上下文区分 ADMIN、STUDENT、SYSTEM：管理写、学生创建/取消/签到/提前结束与按需及周期过期结算分别绑定正确角色/operator_id/reason；缺失、空白、未知角色、角色与用户不匹配、SYSTEM 携带旧 operator_id、学生操作他人预约、非管理员空间维护均被拒绝并回滚；同连接管理员甲→乙→系统→甲切换不串身份，提交/回滚后设置不泄漏 | db、api、人工复核 |
| AC03 | 业务写入与审计同事务：成功业务与审计共同提交且独立连接可见；业务及审计后主动抛错或上下文失败时业务与 audit_logs 均无提交；审计写入自身失败导致业务整体回滚；多行操作中途失败无部分业务或审计提交；状态守卫拒绝不产生审计 | db、api、人工复核 |
| AC04 | 重复取消/签到/解除限制与同值 UPDATE（含仅 updated_at 变化）不新增审计；一次事务多行按实际变更行逐条记录 table_name、record_id、operation、old_data/new_data 与共同操作者和原因；周计划 record_id 以 room_id:weekday 可定位 | db、api、人工复核 |
| AC05 | GET `/api/admin/audit-logs` 按 operator_id、table_name、record_id、operation、from、to 稳定分页，items/total 同快照、空结果 total=0、非法筛选/最大日期上界返回 422 VALIDATION_ERROR 无 500；返回 operator_id/operator_role、操作、表、记录键、时间、原因与白名单 old_data/new_data；匿名/过期/停用 401、学生/受限学生 403，响应无密码摘要、会话、令牌、SQL 或堆栈 | api、db、人工复核 |
| AC06 | GET `/api/admin/violations` 只读返回违约事实与最小学生标识，按 user_id、reservation_id、from、to 分页筛选与安全日期边界通过；匿名 401、学生 403、管理员 200，不提供新增/修改/删除或写操作，敏感哨兵不泄露 | api、db、人工复核 |
| AC07 | `database/06_triggers.sql` 追加的函数/触发器可重复执行，`init.sql` 顺序保持不变；在 quietseat_test 单事务应用或失败回滚后函数/触发器清单稳定、无表/列/索引/演示数据改动；文档同步安装、重跑、失败恢复与直接 SQL 上下文说明 | static、db、人工复核 |
| AC08 | 既有 108 项后端测试全部保留并通过，仅做夹具上下文绑定、审计行逻辑清理、触发器清单期望与精确对账等必要适配且逐类说明原因；新增审计/查询测试无跳过；前端 20 套件 101 项、静态检查、类型检查与生产构建全部通过，无新依赖或锁文件变化 | regression、static、build、人工复核 |
| AC09 | M6.2 不改前端，Harness 必测 ui 仅用真实 ego-browser 对既有管理员占位页与学生首页做只读回归烟测，记录视口、无横向溢出与错误监听、真实 PNG 及实际尺寸；管理界面与审计页面交互明确留待 M6.3 | ui、人工复核 |
| AC10 | 所有真实数据库测试只在 quietseat_test 使用带唯一标记的临时夹具；结束后逆依赖清理临时审计行与夹具，九表计数、演示快照与当前 audit_logs=0 恢复演示基线且序列未重置；未修改演示数据、表结构、历史证据或超出授权范围；临时故障注入对象无残留，正式审计触发器保留 | db、regression、人工复核 |
| AC11 | `scripts/generate_demo_data.py` 仅增加实际写入事务内 SYSTEM 演示初始化上下文绑定，生成规则/种子/数量/分布/预览/空库检查/隔离/整体回滚不变，无缺失上下文降级或跳过审计开关且未禁用触发器；隔离夹具导入路径与回滚演练验证兼容并核对预期审计基线，明确区分当前测试库 audit_logs=0 与全新导入后 11116 条预期基线，如实披露未实测全新空库重建 | static、db、人工复核 |
| AC12 | `test_admin_concurrency.py` 失效全表零断言改为按对象、操作者、record_id、operation 及前后基线核对：已回滚管理员操作新增审计为 0、成功学生预约新增正确学生审计、其他记录不受影响；108 项测试无删除、无跳过、无降级断言，旧断言调整逐类说明原因与替代依据 | regression、db、人工复核 |
| AC13 | 事务原子性与真实故障注入四个场景均通过独立连接核对业务行最终值、审计新增数量及敏感字段；故障注入仅在隔离测试事务内对唯一标记夹具创建临时函数/触发器并随事务回滚，`pg_trigger`/`pg_proc` 与既有业务触发器、演示数据无残留或破坏 | db、人工复核 |
| AC14 | 操作者业务归属与可信边界：学生操作他人预约、非管理员空间维护、系统结算携带旧用户身份、连接复用与回滚后上下文泄漏均有正反用例；文档明确 SYSTEM 初始化/测试夹具/系统结算合法范围区分、operator_role 由当前 users.role 推导的历史局限、应用事务上下文可信边界、不承诺抵抗任意数据库权限操作者、reason/description/cancel_reason 自由文本敏感信息处理与展示原则 | db、static、人工复核 |

## 停止条件
本任务必测项为 api、build、db、regression、static、ui。static、build、regression 由 Harness 固定入口采集；api、db 为人工类证据，须将真实数据库触发器/上下文/归属/回滚/故障注入/查询与并发日志、脱敏响应、DDL 重跑、演示导入路径兼容演练与基线清理输出放入本轮缓存原始目录后经 `task.py collect` 导入；ui 证据须为真实浏览器既有页面 PNG/JPEG 与实际视口/尺寸记录。实施阶段按 testing 开轮次，依次完成固定项、人工联调、collect、preflight、verify、review，完成 review 后停在 ACCEPTANCE 等待 Codex 独立复核；review.md 为每条含人工复核的 AC 写独立依据行。未获用户明确批准前不得 start 或实施；严格按批准计划逐项执行，先写失败反例再最小实现；不得自行 accept、commit、push、merge，不得进入 M6.3 或 M7。若出现审计触发器阻断既有合法业务且无法在授权内兼容、敏感字段进入日志或响应、上下文身份串用或归属校验失效、审计失败导致部分提交、故障注入对象残留、真实数据库回滚/并发对账失败、基线或历史证据污染、需要修改表结构/前端/Harness/依赖或证据不可复现，立即保留现场并 fail 或 block，不放宽断言、不用模拟数据库或顺序请求冒充真实并发与审计验证，不自行扩大权限。
