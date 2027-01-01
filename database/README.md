# 数据库实施说明

当前提供静态核对后的首版 DDL，尚未在 PostgreSQL 执行。仅在明确授权的独立空库中使用。保留原课程库，禁止用清库脚本代替初始化。需要 PostgreSQL 提供 btree_gist，扩展不可用时停止并报告，不自动提权。

## 首次建库验收

先确认已创建本机空库 quietseat_test、当前用户和目标 schema。以下命令从项目根目录执行，使用本机已有的 PostgreSQL 认证方式。

```powershell
psql -X -h 127.0.0.1 -d quietseat_test -c "SELECT current_database(), current_user, current_schema();"
psql -X -h 127.0.0.1 -d quietseat_test -c "\dt"
```

确认目标和写入授权后，单独执行初始化。init.sql 使用 psql 相对路径引入文件，任一错误会中止，未提交的事务回滚。脚本仅执行一次，不会自动删除旧表。

```powershell
psql -X -h 127.0.0.1 -d quietseat_test -f database/init.sql
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/check.sql
```

核对 btree_gist 扩展 1 行、9 张表、exclude_seat_time_overlap 与 exclude_user_time_overlap 两条约束，并确认缺失项查询均返回 0 行。check.sql 仅展示元数据，仍需执行计划中的行为测试。

## 关系与职责

| 表 | 标识与关系 | 维护原则 |
|---|---|---|
| users | username 唯一 | 学生与管理员共表，停用保留历史 |
| sessions | token_hash 唯一，引用用户 | 只存令牌摘要 |
| study_rooms | 建筑、楼层、名称联合唯一 | 布局配置仅保存门窗等装饰几何 |
| seats | 房间内座号、坐标分别唯一 | 只保存设施及维护状态 |
| room_schedules | 房间与 ISO 星期为联合主键 | 每日一个开放区间 |
| room_closures | 多个区间引用同一房间 | 临时闭馆优先于周计划 |
| reservations | 引用用户和座位 | 保留计划时间与实际到离场时间，提前结束须在开始后 |
| violations | reservation_id 唯一 | 通过预约关联学生，避免重复存学号 |
| audit_logs | operator_id 可空 | 系统任务允许空操作人，只记录脱敏字段 |

容量由座位统计得到，所属房间经座位关联，预约状态按指定时段计算。存在历史预约的座位禁止跨房间移动。完整字段与约束见 [建表脚本](01_schema.sql) 和 [冲突约束](02_constraints.sql)，键、函数依赖与 3NF 说明见[数据字典](../docs/data-dictionary.md)。

## 待数据库验证假设

以下内容仅经静态核对，须在授权独立空库由 M1.2、M1.3 实测：

- init.sql 在单个事务中按序加载 01_schema.sql 与 02_constraints.sql，btree_gist 可用，check.sql 返回 1 行扩展、9 张表、2 条排斥约束且缺失项为 0 行（A02）。
- 重复学号、同房重复座号、无效外键、结束早于开始与 08:15 起始分别触发预期唯一、外键、CHECK 错误，合法对照成功（A03）。
- 起止对齐、30 分钟至 4 小时时长、不跨日、R04 两条排斥约束的冲突与相邻时段行为符合左闭右开语义，取消后可重订原段（A04）。

## 完整性与冲突测试

在已初始化的专用库中执行：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/integrity.sql
```

脚本在单个事务内构造两个用户、一个测试房间与两个座位，使用独立异常块验证 A03（重复学号、同房重复座号、无效外键、结束早于开始、08:15 起始与合法对照）和 A04（座位冲突、用户冲突、相邻时段成功、取消后重订原段）；任一意外成功、SQLSTATE 或约束名不符都会使脚本非零退出。脚本开头在回滚事务内绑定 SYSTEM 审计上下文（原因“完整性测试夹具”），以满足已安装审计触发器后的写入校验；结尾回滚时业务与审计一并撤销，不残留数据或审计记录。预期输出包含 `A03 A04 integrity checks passed` 与 `test_users`、`test_rooms`、`test_reservations` 均为 0。

## 演示基础数据

`scripts/generate_demo_data.py` 默认只预览，不连接数据库；只有同时提供 `--apply` 与 `--database quietseat_test` 且目标库为空时才写入。基础数据包含 5 间自习室（每间 7 天 08:00–22:00 开放计划）、216 个座位、300 名学生与 2 名管理员；固定种子与基准日期用于复现。

```powershell
# 预览：不连接数据库
.\.venv\Scripts\python.exe scripts/generate_demo_data.py --seed 20261225 --base-date 2026-12-25
# 写入：需要临时环境变量 PGPASSWORD 与 QUIETSEAT_DEMO_PASSWORD（不落盘、不打印）
.\.venv\Scripts\python.exe scripts/generate_demo_data.py --seed 20261225 --base-date 2026-12-25 --apply --database quietseat_test
```

演示密码使用 Python 标准库 `scrypt`（N=16384、r=8、p=1，盐 16 字节，输出 32 字节）按 `scrypt$N$r$p$salt$hash` 格式存储，`salt` 由种子与用户名确定性派生；数据库与日志均不保存明文。未指定目标库、目标不是 `quietseat_test`、缺少凭据或库内已有数据时脚本拒绝写入并保持数据不变。预约、违约、审计与闭馆数据不由基础阶段生成。

M6.2 审计兼容：init.sql 会在演示数据导入前安装 06 审计触发器，因此 scripts/generate_demo_data.py 仅在实际写入事务内绑定事务局部 SYSTEM 审计上下文（actor_role=SYSTEM、operator_id 为空、原因“演示数据初始化”），覆盖基础数据、历史预约、违约、限制与维修座位写入；不修改生成规则、种子、数量或业务分布，保持默认预览不写库、空库检查、数据库隔离与失败整体回滚，不提供缺失上下文自动降级为 SYSTEM、跳过审计开关或禁用触发器的能力。缺失上下文时触发器直接拒绝写入。按现有生成规则与触发器覆盖离线计算，全新初始化并导入演示数据后的预期审计基线为 11120 条：基础阶段 256 条 INSERT 审计（study_rooms 5、seats 216、room_schedules 35；users 为 INSERT 不设审计触发），预约阶段 10864 条（reservations 10000 条 INSERT、violations 800 条 INSERT、users 限制更新 60 条 UPDATE、seats 维修状态 4 条 UPDATE），全部 operator_id 为 NULL、reason 为“演示数据初始化”。该 11120 是依据生成器实际产出数量、受限用户数 60、维修座位数 4 与触发器覆盖规则计算的预期基线，不是真实全量导入实测结果。以上预期由隔离事务夹具、导入路径测试与回滚演练验证；本轮未清空现有测试库或重新导入演示数据，未执行真实全新空库重建，现有 quietseat_test 在测试清理后的既有基线仍为演示数据原样且 `audit_logs=0`。

## 历史预约与场景数据

在已写入基础数据的 `quietseat_test` 上使用 `--stage reservations`；默认 `--stage base` 保留基础数据阶段行为。该阶段默认只预览，写入时只需临时环境变量 `PGPASSWORD`，不修改演示口令。固定种子、基准日期与基准时刻（默认 14:00，Asia/Shanghai，08:30–19:00 且对齐整点或半点）决定预览输出；基准日期前 89 天至基准日共 90 天窗口内生成 10,000 条预约：COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100。历史日仅含 COMPLETED、CANCELLED 与 NO_SHOW，基准日仅含 BOOKED 与 CHECKED_IN；每条 NO_SHOW 对应唯一 `violations` 记录，`created_at` 为预约开始后 15 分钟。

```powershell
# 预览：不连接数据库
.\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 --stage reservations --base-time 14:00
# 写入：需要临时环境变量 PGPASSWORD（不落盘、不打印）
.\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 --stage reservations --base-time 14:00 --apply --database quietseat_test
# 回滚验证：在事务末尾注入失败，退出码非 0，数据应完整恢复
.\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 --stage reservations --base-time 14:00 --apply --database quietseat_test --inject-failure
```

- R05：按用户与上海日期累计 BOOKED、CHECKED_IN 的计划时长及 COMPLETED 的实际学习时长（签到与计划开始较晚者至签退与计划结束较早者，最少 0 分钟），每日不超过 480 分钟；CANCELLED 与 NO_SHOW 不占额度。
- R09：按违约时间升序维护滚动 30 天窗口，每次触发第 3 次违约且违约时间不早于当前限制期时，将 `users.restricted_until` 设为违约时间加 7 天；重复扫描结果一致，未触发用户保持为空。
- R06：生成时按时间顺序模拟，受限期 `[违约时间, restricted_until)` 内不为该用户创建新预约，所有 `created_at` 早于开始时间且不晚于基准时刻。
- 场景样例：基准时刻下可签到的 14:00–17:00 BOOKED（签到窗口 13:50–14:15）、08:00–09:00 待违约 BOOKED、13:55 签到 14:00–17:00 的 CHECKED_IN、保留空闲座位，以及 4 个无基准日有效预约的 `MAINTENANCE` 座位。
- 回滚快照包含全部 9 张表行数、座位状态与 `users.restricted_until`；注入失败后三者须与写入前完全一致。
- 拒绝规则：仅接受 `--database quietseat_test` 与本机回环地址；基础数据不完整（非 5 房、216 座、35 条周计划、302 账号、全 ACTIVE 座位或已存在受限用户）、已有预约/违约/闭馆记录或参数非法时拒绝写入并保持数据不变。

## 查询基线与 A05

`database/examples/baseline.sql` 是只读的演示数据汇总与 A05 检查脚本，在已写入 M2.1 基础数据与 M2.2 历史预约的 `quietseat_test` 中执行：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/examples/baseline.sql
```

预期输出（当前既有清理后基线）：按房间统计 5 行（座位数 48、44、44、40、40，合计 216，其中 4 个 `MAINTENANCE`；预约合计 10000）；9 张表行数为 users=302、study_rooms=5、seats=216、room_schedules=35、reservations=10000、violations=800，room_closures、audit_logs、sessions 为 0。若未来在全新初始化并导入演示数据的库上执行，`audit_logs` 应按生成规则与触发器覆盖预期为 11120（当前测试库既有基线仍为 0；operator_id 为 NULL 的审计行不计入 A05 孤儿引用）；账号为 300 名学生与 2 名管理员；预约状态为 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100。

第 5 节输出违约记录一致性：no_show_reservations=violations=unique_reservation_refs=800，non_no_show_links、wrong_type、missing_violations、duplicate_violations、orphan_violations 均为 0。第 6 节检查 8 类孤儿引用（reservations 引用 users/seats、violations 引用 reservations、seats 与 room_schedules 引用 study_rooms、sessions 引用 users、audit_logs.operator_id 非空时引用 users）均为 0；`audit_logs.operator_id` 可为空，空值不计孤儿。第 7 节按 `user_id` 与 `seat_id` 对 BOOKED、CHECKED_IN 预约自连接检查左闭右开区间重叠均为 0。第 8 节最终 A05 判定要求上述计数、违约数量与关联一致性、8 类孤儿总数 0、有效重叠总数 0 全部满足，满足时输出 `a05 = PASS`。

第 9 节使用只读 CTE 构造模拟数据验证判定逻辑，不访问或修改真实表、不关闭约束：`normal` 期望并实际为 PASS；`violation_count_mismatch`（违约数量不一致）、`violation_link_error`（违约关联错误，含遗漏、重复、关联非 NO_SHOW 与类型错误）、`orphan_reference`（含 reservations、sessions、audit_logs 孤儿且可空 operator_id 空值不计孤儿）、`effective_overlap`（有效重叠）期望并实际为 FAIL；全部 `matches_expected = true`。

脚本仅包含只读 SELECT、只读 CTE 模拟与 psql 输出命令，不写入、不清库，可安全重复执行且输出一致。演示数据生成器重复执行 `--apply` 仍以退出码 2 拒绝并保持数据不变。生成参数为种子 20261225、基准日期 2026-12-25、基准时刻 14:00（Asia/Shanghai）。演示身份示例：学生 student001、student002 与管理员 admin01（属于 M2.1 创建的 300 名学生与 2 名管理员）；演示口令由运行 M2.1 写入时的环境变量 `QUIETSEAT_DEMO_PASSWORD` 提供，不写入仓库或日志，本脚本不校验口令。审计与闭馆数据保持为空。

## 可用座位函数

database/05_functions.sql 定义 get_available_seats(p_room_id bigint, p_start_time timestamptz, p_end_time timestamptz)，init.sql 在 02_constraints.sql 后以 \ir 引入。新空库随 init.sql 一次创建；已有 quietseat_test 仅需单独应用该函数定义，不重建表与数据：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/05_functions.sql
```

函数为 STABLE SQL，返回 seat_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet 并按 seat_number 排序。仅当起止时间有效、换算 Asia/Shanghai 后属同一本地日期、完整落在对应 ISO 星期开放区间、房间启用且不与 room_closures 重叠时，返回房间内 ACTIVE 且未与 BOOKED、CHECKED_IN 预约左闭右开区间重叠的座位；无效输入、跨日、未开放、闭馆与停用房间返回空集，相邻时段因半开区间自动释放。后端通过参数化 SQL 调用该函数，接口不返回预约人身份。

## 过期处理与学习分钟函数

database/05_functions.sql 同时定义 calculate_study_minutes 与 process_expired_reservations，更新已有 quietseat_test 时执行同一脚本即可创建或替换函数，不重建表与数据：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/05_functions.sql
```

calculate_study_minutes(p_check_in_time, p_check_out_time, p_start_time, p_end_time) 为 IMMUTABLE SQL 函数：任一参数为空返回 0，否则取签到与计划开始较晚者到签退与计划结束较早者，按向下取整分钟返回整数且最小为 0。R05 已完成时长与后续统计统一调用该函数。

process_expired_reservations(p_now timestamptz, p_user_id bigint DEFAULT NULL) 为 PL/pgSQL 函数，返回 no_show_count、completed_count、restricted_count。BOOKED 且开始后 15 分钟不晚于 p_now 的预约置为 NO_SHOW 并写入唯一违约记录，违约 created_at 取开始后 15 分钟截止时刻；按违约时间统计 (违约时间减 30 天, 违约时间] 内第 3 次违约且 restricted_until 为空或不晚于该违约时间时，设置 restricted_until 为违约时间加 7 天；CHECKED_IN 且计划结束时间不晚于 p_now 的预约结算为 COMPLETED 且 check_out_time 取计划结束时间。函数在调用方事务内原子执行，重复扫描不重复写入或处罚。p_user_id 为空时处理全部用户（周期任务使用），提供时仅处理该用户（创建预约前按需处理）。演示数据日期固定，若对演示快照执行全量扫描会按当前时间改写 BOOKED 或 CHECKED_IN 演示记录，只有明确需要时才执行。

## 状态机与更新时间触发器

database/06_triggers.sql 定义状态守卫与更新时间维护触发器，init.sql 在 05_functions.sql 后引入；已有 quietseat_test 可单独执行且可重复应用：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/06_triggers.sql
```

reservations 上的 reservations_state_guard 触发器只允许 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED 及非终态同状态更新；COMPLETED、CANCELLED、NO_SHOW 终态行拒绝任何 UPDATE，非法转换与终态回退抛出 SQLSTATE check_violation 且不改变原行。users 与 reservations 上的更新时间触发器在 UPDATE 未显式改变 updated_at 时将其设为 now()，显式指定 updated_at 时保留该值，以兼容服务注入时钟与受控时钟处理。

## 审计触发器与事务上下文

database/06_triggers.sql 同时定义 write_audit_log() 与七个幂等审计触发器（audit_users、audit_study_rooms、audit_seats、audit_room_schedules、audit_room_closures、audit_reservations、audit_violations），均为 AFTER INSERT OR UPDATE OR DELETE FOR EACH ROW。sessions 与 audit_logs 不设审计触发器；不修改表、列、索引与初始化顺序。已有库安装、重复执行或失败回滚验证使用单事务应用：

```powershell
psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/06_triggers.sql
```

脚本使用 CREATE OR REPLACE FUNCTION 与 DROP TRIGGER IF EXISTS + CREATE TRIGGER，可安全重复执行；任一语句失败时整个事务回滚，不留下部分函数或触发器。失败恢复应保留现场，核对函数/触发器清单与既有约束后由授权重试，不使用清库或删除业务数据。M7.1 后 `init.sql` 顺序为 `01_schema.sql → 02_constraints.sql → 05_functions.sql → 04_views.sql → 06_triggers.sql`，编号表示归类，依赖先于编号。

审计白名单：users 仅记录 UPDATE 的 restricted_until 变化；study_rooms 记录 name、building、floor、description、status（不含 layout_config、image_url）；seats 记录 room_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet、status；room_schedules 记录 room_id、weekday、open_time、close_time，record_id 为 `room_id:weekday` 组合文本；room_closures 记录 room_id、start_time、end_time（操作原因保存在 audit_logs.reason）；reservations 记录 user_id、seat_id、start_time、end_time、status、check_in_time、check_out_time、cancelled_at、cancel_reason（不含 created_at、updated_at）；violations 记录 reservation_id、type、created_at。UPDATE 仅保存实际变化的允许字段，白名单字段均未变化时不写审计；INSERT 保存完整白名单 new_data 与空 old_data；DELETE 保存完整白名单 old_data 与空 new_data。触发器显式构造白名单 JSON，不使用整行转写，不记录 password_hash、token_hash、会话、layout_config、image_url 或整行用户信息；审计插入失败或业务后抛错时业务与审计在同一事务共同回滚。

所有被审计表的直接 SQL 写入都必须先在当前事务内绑定操作者上下文：`quietseat.actor_role`（ADMIN、STUDENT、SYSTEM）、`quietseat.operator_id`、`quietseat.audit_reason`，例如通过 `SELECT set_config('quietseat.actor_role','SYSTEM',true), set_config('quietseat.operator_id','',true), set_config('quietseat.audit_reason','手工维护说明',true)`。上下文仅在当前事务有效，提交或回滚后失效；缺失、空白、未知角色、角色与用户不匹配、SYSTEM 携带非空 operator_id、学生操作他人预约、非管理员修改空间/计划/闭馆/用户限制或非 SYSTEM 写违约记录均抛出 check_violation 并回滚。应用服务在各自事务内绑定：管理写为 ADMIN，学生预约动作为 STUDENT（仅本人预约），系统过期结算为 SYSTEM 空操作者与固定原因“系统过期结算”。合法 SYSTEM 范围明确区分：演示数据初始化（独立原因“演示数据初始化”，覆盖全部被审计表的初始导入）、系统过期结算（reservations/violations/users 限制更新）与测试夹具（唯一标记临时数据与独立原因，事务内或逆依赖清理）。直接调用 process_expired_reservations 等会改写被审计表的函数前也必须在同一事务绑定 SYSTEM 上下文，否则写入被拒绝。

审计基线与跨表查询：当前 quietseat_test 测试清理后的既有基线为九表演示数据原样且 `audit_logs=0`；今后全新初始化并导入演示数据后的预期基线（离线按生成规则与触发器覆盖计算，非真实全量导入实测）为 `audit_logs=11120`（基础 256 与预约阶段 10864，operator_id 全为空、原因“演示数据初始化”）。通用测试断言不得依赖 `audit_logs` 全局为空：夹具清理仅按明确归属的临时业务对象、临时操作者、精确审计主键与唯一标记删除，并验证既有审计行不变、增量精确及独立会话记录不受影响；当前测试库清理后仍要求无残留临时审计行。管理员只读 GET /api/admin/audit-logs 与 GET /api/admin/violations 查询分别按白名单与最小学生标识返回，不提供写入口；operator_role 由当前 users.role 左连接推导（operator_id 为空视为 SYSTEM），用户未来角色变化会影响旧审计行的推导角色，这是不新增角色快照列的历史局限。应用事务上下文由服务层设置并经触发器校验身份存在、角色匹配与业务归属，但触发器不证明设置来源；审计不承诺抵抗拥有任意数据库权限（可改函数、禁用触发器或直接改审计表）的操作者。reason、description、cancel_reason 等自由文本原样保存与返回，不得填入口令、令牌、会话或无关敏感信息，管理展示按纯文本转义原则处理。

## 统计视图与独立反例（M7.1）

`database/04_views.sql` 提供四个只读普通视图，均不读 `sessions`、密码摘要、自由文本或审计 JSON，不调用过期结算函数，不固化当前时钟、比率或历史容量：

- `v_reservation_details`：每预约一行，投影预约与空间/座位、状态、计划与实际时间、上海学习日 `study_date`、签到截止 `deadline`、`attended` 与逐单完成分钟 `study_minutes`。仅 `COMPLETED` 调用 `calculate_study_minutes`，其余为 0；签到/签退时间可空，其余逻辑非空；是内部事实源，不能直接对外返回。
- `v_room_capacity`：每空间一行，`LEFT JOIN` 保留无座位空房且所有座位计数为 0；按 `ACTIVE`、`MAINTENANCE`、`DISABLED` 统计当前座位状态，不叠加周计划、闭馆、预约或历史容量，不得单独作为上座率分母。
- `v_user_study_stats`：每学生每上海学习日一行，按学生与日期稀疏聚合非取消预约数、完成场次、违约场次和完成分钟；仅取消日保留一行且非取消计数/完成分钟为 0，无预约日不生成行；不固化当前时钟、学习日数、日均或签到率。
- `v_daily_room_stats`：每空间每上海学习日一行，按空间与日期稀疏聚合非取消预约数、取消数、完成场次、违约场次和完成分钟；仅取消日保留行，无预约日不生成行；不固化当前时间、签到率、上座率或历史容量。

ID 使用 `bigint`，日期 `date`，时间点 `timestamptz`，逐单分钟 `integer`，日聚合计数与分钟为 `bigint`。`study_date` 显式按 `Asia/Shanghai` 计算，`deadline` 为绝对时间点加 15 分钟；切换会话时区不改变 `study_date` 与 `deadline` 的 Epoch/时间点比较。A16 的四条明细可独立推导当前上座 1/2、签到 2/3、完成 90 分钟和预约覆盖 270 座分钟，这只是下游可推导性，不代表 M7.2 统计查询/API 或 M7.3 页面已实现或通过。

`init.sql` 在 `05_functions.sql` 之后、`06_triggers.sql` 之前加载 `04_views.sql`，保持 `ON_ERROR_STOP` 与单事务。已有 `quietseat_test` 仅在获得授权后单事务应用，不重建表、不替换既有函数、不 `DROP CASCADE`、不清库；重复执行 `CREATE OR REPLACE VIEW` 应保持列名、顺序、类型稳定，失败事务不应留下半安装对象；本轮未获授权新建或重建空库，空库初始化不冒充已实测：

```powershell
psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/04_views.sql
```

独立反例与对账脚本 `database/tests/views.sql` 仅在授权 `quietseat_test` 的单个事务内执行并回滚；在任何夹具写入或测试对象创建前强制校验 `current_database()`、`inet_server_addr()` 与 `inet_server_port()` 必须为 `127.0.0.1:5432/quietseat_test`，不匹配立即失败，不依赖注释或最终回滚保证隔离。脚本还通过事务临时函数验证合法目标与受控非法数据库/地址/端口/空值被拒绝（不实际连接其他数据库）。内容包含四视图目录签名、A16 四条明细到容量/学生日/房间日、空房、无预约日、仅取消日、同日跨房、提前签到、59 秒零分钟、维修保留历史、上海日期与会话时区、清理残留核对；另在事务内创建仅回滚可见的错误候选 schema，证明断言能捕获关联放大、空房漏计和完成分钟误算，不触碰正式视图：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/views.sql
```

预期退出码 0，输出包含 `M71 target guard passed`、`M71 target guard rejected 7 controlled invalid targets`、`M71 views checks passed`，残留用户/房间/审计/探针 schema 计数均为 0。

对象与数据稳定性摘要使用只读脚本 `database/tests/views_digest.sql`：对既有表、列、约束、索引、触发器、函数与序列定义按稳定排序计算定义摘要，对九表数据按固定会话格式计算逐表行数与非明文内容摘要，仅输出名称、计数与摘要，不输出密码哈希、令牌、个人信息或原始记录；四个新增正式视图单列为允许新增对象摘要，序列当前值单列为允许变化值且不计入稳定摘要。应在重复安装、故意失败回滚和测试夹具清理前后分别运行并比较稳定段：

```powershell
psql -X -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/views_digest.sql
```

首次安装前未采集的摘要不补造，首次安装与本轮复验的证据边界需在任务材料中分开披露；不得为重现首次安装删除正式视图或重建数据库。

## 统计查询示例（M7.2）

`database/examples/statistics.sql` 是只读 Q1–Q7 对账与答辩示例，在单个 `REPEATABLE READ READ ONLY` 事务内依次输出当前上座率、趋势与签到率、个人日历/已完成明细、星期×小时座分钟热力图 168 格、热门座位 `dense_rank` 前 5 行、期间未预约座位 Q6 与全历史从未预约座位 Q7。示例参数为 `d1`、`d2`、`rid`、`uid`、`at`；`rid=0` 仅在示例中表示全部空间，生产 API 必须省略 `room_id` 表示全部并禁止传入 0，`uid` 必须来自会话，`at` 必须由服务端单次采样。应用层使用 Psycopg 绑定参数复用同口径 SQL，不直接执行 psql 变量文件，也不暴露 Q7 HTTP 字段：

```powershell
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test ^
  -v d1=2026-12-30 -v d2=2026-12-30 -v rid=0 -v uid=1 ^
  -v at=2026-12-30T15:30:00+08:00 -f database/examples/statistics.sql
```

M7.2 的 HTTP 契约、严格参数校验、鉴权、单只读快照与指标口径见 [技术设计](../docs/design.md)；读取接口与既有回归测试使用授权 `quietseat_test` 的唯一标记临时夹具并按精确归属清理，不新增索引或修改四个正式视图。M7.2 的日期补零、时段交集、排名/未预约查询与 HTTP 接口，以及 M7.3 的页面与 A16 三方联调仍在后续任务。

## 后续脚本

05_functions.sql、04_views.sql 与 06_triggers.sql 已纳入 init.sql（含可用座位、学习分钟、过期处理函数、四个统计视图、状态及审计触发器）。后续仅按依赖顺序追加 03_indexes.sql，实际创建后才纳入 init.sql。演示数据和性能数据独立加载，禁止在初始化时自动导入。
