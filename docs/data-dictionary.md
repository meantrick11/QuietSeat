# 数据字典与范式说明

本文记录 QuietSeat 数据库 9 张表的结构、键、完整性约束、函数依赖与 3NF 判断依据，并解释审计快照与布局 JSON 的设计取舍。字段与约束以 [01_schema.sql](../database/01_schema.sql) 和 [02_constraints.sql](../database/02_constraints.sql) 为准，业务规则见 [requirements.md](requirements.md)，接口与事务设计见 [design.md](design.md)。

## 1. 记号与总体约定

- 记法：`X → Y` 表示属性集 `X` 函数决定属性集 `Y`；候选键是其函数闭包包含表中全部属性的极小属性集；主键从候选键中选定。
- 所有 `id` 列使用 `bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY`，只作为代理键，不承载业务语义。
- 外键默认使用 `NO ACTION`，不级联删除，配合 R10 保留历史数据；除 `audit_logs.operator_id` 允许为空外，外键列均为 `NOT NULL`。
- 时间类型：计划时间、到离场时间、闭馆与审计时间为带时区的 `timestamptz`；`room_schedules` 的开放时段为本地墙上时间 `time`，按上海时区解释。
- 文字编码与换行由工程检查统一为 UTF-8 无 BOM、LF。

## 2. 逐表定义

### 2.1 users（用户）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 用户代理键 |
| username | varchar(32) NOT NULL, UNIQUE | 登录名，唯一 |
| password_hash | text NOT NULL | 密码哈希，不存明文 |
| real_name | varchar(50) NOT NULL | 显示姓名 |
| role | text NOT NULL, CHECK IN ('STUDENT','ADMIN') | 角色 |
| status | text NOT NULL DEFAULT 'ACTIVE', CHECK IN ('ACTIVE','DISABLED') | 账号状态 |
| restricted_until | timestamptz | 违约限制截止时间，空表示未限制 |
| created_at | timestamptz NOT NULL DEFAULT now() | 创建时间 |
| updated_at | timestamptz NOT NULL DEFAULT now() | 更新时间 |

- 候选键：`{id}`、`{username}`。
- 外键：无。
- 主要函数依赖：`id →` 全部属性；`username →` 全部属性。`role`、`status`、`restricted_until` 等描述属性由用户标识决定，不存在由非键属性决定其他非键属性的约束性依赖。
- 3NF 判断：两个候选键均为单属性，不存在部分依赖；所有非主属性直接依赖于候选键，不存在经非键属性传递的依赖，满足 3NF（在仅考虑键约束决定的函数依赖时也满足 BCNF）。限制状态通过 `restricted_until` 与违约记录推算，不重复保存“是否受限”的冗余标志。

### 2.2 study_rooms（自习室）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 房间代理键 |
| name | varchar(100) NOT NULL | 房间名称 |
| building | varchar(100) NOT NULL | 所在建筑 |
| floor | smallint NOT NULL | 楼层 |
| description | text | 房间介绍 |
| image_url | text | 展示图片地址 |
| layout_config | jsonb NOT NULL DEFAULT '{}' | 门窗等装饰几何配置，见第 4 节 |
| status | text NOT NULL DEFAULT 'ACTIVE', CHECK IN ('ACTIVE','DISABLED') | 房间状态 |
| created_at | timestamptz NOT NULL DEFAULT now() | 创建时间 |

- 候选键：`{id}`、`{building, floor, name}`（联合唯一且三列均非空）。
- 外键：无。
- 主要函数依赖：`id →` 全部属性；`{building, floor, name} →` 全部属性。`description`、`image_url`、`layout_config`、`status`、`created_at` 依赖整个房间身份；建筑或楼层单独不能决定房间属性，名称单独也不能确定楼层与建筑。
- 3NF 判断：复合候选键不存在非主属性对真子集的依赖；非主属性均直接依赖候选键，无传递依赖，满足 3NF。容量、可用数量不在此表保存，由 `seats` 与预约状态统计得到。

### 2.3 seats（座位）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 座位代理键 |
| room_id | bigint NOT NULL, FK → study_rooms(id) | 所属房间 |
| seat_number | varchar(16) NOT NULL | 房间内座号 |
| position_x | integer NOT NULL, CHECK >= 0 | 平面图 x 坐标 |
| position_y | integer NOT NULL, CHECK >= 0 | 平面图 y 坐标 |
| rotation | smallint NOT NULL DEFAULT 0, CHECK IN (0,90,180,270) | 座位朝向角度 |
| has_power | boolean NOT NULL DEFAULT false | 是否有电源 |
| is_window | boolean NOT NULL DEFAULT false | 是否靠窗 |
| is_quiet | boolean NOT NULL DEFAULT false | 是否安静区 |
| status | text NOT NULL DEFAULT 'ACTIVE', CHECK IN ('ACTIVE','MAINTENANCE','DISABLED') | 座位状态 |

- 候选键：`{id}`、`{room_id, seat_number}`、`{room_id, position_x, position_y}`。
- 外键：`room_id → study_rooms.id`（非空）。
- 主要函数依赖：`id →` 全部属性；`{room_id, seat_number} →` 全部属性；`{room_id, position_x, position_y} →` 全部属性。座号与坐标分别在同一房间内唯一；设施与状态是座位属性，不依赖其他非键属性。
- 3NF 判断：三个候选键均满足最小性；复合候选键下不存在部分依赖（座号或坐标单独不决定座位全部属性），也不存在非主属性间的传递依赖，满足 3NF。房间容量、所属建筑通过 `room_id` 关联得到，不复制到 `seats`。

### 2.4 room_schedules（周开放计划）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| room_id | bigint NOT NULL, FK → study_rooms(id) | 所属房间 |
| weekday | smallint NOT NULL, CHECK BETWEEN 1 AND 7 | ISO 周一到周日 |
| open_time | time NOT NULL | 开放起始 |
| close_time | time NOT NULL | 开放结束 |

- 候选键：`{room_id, weekday}`（联合主键）；无其他候选键。
- 外键：`room_id → study_rooms.id`。
- 表级约束：`open_time < close_time`；每个房间每个星期最多一条记录，对应“每日单段开放”的设计决定。
- 主要函数依赖：`{room_id, weekday} → open_time, close_time`。仅凭 `room_id` 或 `weekday` 都无法确定开放区间。
- 3NF 判断：所有非主属性 `open_time`、`close_time` 完全依赖主键 `{room_id, weekday}`，不存在部分依赖；两个时间属性之间没有函数决定关系，不存在传递依赖，满足 3NF。未配置的星期视为不开放，不建空行。

### 2.5 room_closures（临时闭馆）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 闭馆记录代理键 |
| room_id | bigint NOT NULL, FK → study_rooms(id) | 所属房间 |
| start_time | timestamptz NOT NULL | 闭馆开始 |
| end_time | timestamptz NOT NULL | 闭馆结束 |
| reason | text NOT NULL | 闭馆原因 |

- 候选键：`{id}`。
- 外键：`room_id → study_rooms.id`。
- 表级约束：`start_time < end_time`。
- 主要函数依赖：`id →` 全部属性。闭馆区间与原因属于单次闭馆事件，`room_id` 只是引用属性。
- 3NF 判断：候选键为单属性，不存在部分依赖；原因、区间与房间均由闭馆身份决定，无传递依赖，满足 3NF。闭馆允许多个区间指向同一房间，重叠闭馆在业务层按并集处理，不增加唯一约束。闭馆与有效预约的冲突由 R10 要求拒绝或先处理预约。

### 2.6 reservations（预约）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 预约代理键 |
| user_id | bigint NOT NULL, FK → users(id) | 预约学生 |
| seat_id | bigint NOT NULL, FK → seats(id) | 预约座位 |
| start_time | timestamptz NOT NULL | 计划开始 |
| end_time | timestamptz NOT NULL | 计划结束 |
| status | text NOT NULL DEFAULT 'BOOKED', CHECK IN ('BOOKED','CHECKED_IN','COMPLETED','CANCELLED','NO_SHOW') | 预约状态 |
| check_in_time | timestamptz | 实际签到时间 |
| check_out_time | timestamptz | 实际签退时间 |
| cancelled_at | timestamptz | 取消时间 |
| cancel_reason | text | 取消原因，管理取消需说明 |
| created_at | timestamptz NOT NULL DEFAULT now() | 创建时间 |
| updated_at | timestamptz NOT NULL DEFAULT now() | 更新时间 |

- 候选键：`{id}`。`{user_id, start_time}` 与 `{seat_id, start_time}` 不是候选键：取消或违约后的历史记录允许与同学生、同座位的未来预约在时间上相邻或重复预订同一段。
- 外键：`user_id → users.id`、`seat_id → seats.id`（均非空）。
- 主要函数依赖：`id →` 全部属性；状态、计划时间与实际到离场时间同属一次预约事件。表内不存 `seat_number`、`room_id`、`real_name` 或预约时长列：座号与房间经 `seat_id` 关联，时长由 `end_time - start_time` 计算，学习分钟由签到与计划区间计算，避免产生 `seat_id → seat_number` 等经外键的传递依赖与更新异常。
- 3NF 判断：主键为单属性，不存在部分依赖；所有非主属性直接依赖 `id`，无经非键属性的传递依赖，满足 3NF。
- 表级 CHECK 约束（覆盖 R02 与状态一致性）：
  - 时长 `end_time - start_time` 在 30 分钟至 4 小时之间。
  - 计划起止按 `Asia/Shanghai` 换算后为同一日期，禁止跨日。
  - 起止时间对齐整点或半点（`extract(epoch ...) % 1800 = 0`）。
  - 状态与时间字段互相对应：`CHECKED_IN`/`COMPLETED` 当且仅当有 `check_in_time`；`COMPLETED` 当且仅当有 `check_out_time`；`CANCELLED` 当且仅当有 `cancelled_at`。
  - 签到窗口为开始前 10 分钟至开始后 15 分钟（含左不含右）。
  - 签退时间不早于开始时间，不早于签到时间且不晚于计划结束时间（R08）。
- 排斥约束（覆盖 R04，见 [02_constraints.sql](../database/02_constraints.sql)）：
  - `exclude_seat_time_overlap`：同一座位在 `BOOKED`、`CHECKED_IN` 状态下，区间 `[start_time, end_time)` 不允许重叠。
  - `exclude_user_time_overlap`：同一学生在 `BOOKED`、`CHECKED_IN` 状态下，区间不允许重叠。
  - 约束使用部分索引谓词排除终态与取消记录，因此相邻区间 `[08:00,10:00)` 与 `[10:00,12:00)` 合法，取消后可重订原段。排斥约束是业务完整性约束，不属于函数依赖，不改变 3NF 判断。

### 2.7 violations（违约记录）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 违约记录代理键 |
| reservation_id | bigint NOT NULL UNIQUE, FK → reservations(id) | 对应预约 |
| type | text NOT NULL, CHECK (= 'NO_SHOW') | 违约类型，当前仅未签到 |
| created_at | timestamptz NOT NULL DEFAULT now() | 违约发生时间 |

- 候选键：`{id}`、`{reservation_id}`（唯一且非空）。
- 外键：`reservation_id → reservations(id)`。
- 主要函数依赖：`id →` 全部属性；`reservation_id →` 全部属性（一条预约最多一条违约记录，由唯一约束保证）。
- 3NF 判断：两个候选键均为单属性，不存在部分依赖；`type`、`created_at` 直接依赖违约记录身份，不存在传递依赖，满足 3NF。学生、座位等信息通过预约关联取得，不重复保存 `user_id` 或学号，避免冗余与更新异常。

### 2.8 audit_logs（审计日志）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 审计记录代理键 |
| operator_id | bigint, FK → users(id) | 操作人，可空以表示系统任务 |
| operation | text NOT NULL | 操作类型 |
| table_name | text NOT NULL | 被操作表名 |
| record_id | text NOT NULL | 被操作记录标识（跨表，不使用外键） |
| old_data | jsonb | 修改前脱敏快照，可空 |
| new_data | jsonb | 修改后脱敏快照，可空 |
| reason | text | 操作原因，管理取消与解除限制需记录 |
| created_at | timestamptz NOT NULL DEFAULT now() | 操作时间 |

- 候选键：`{id}`。
- 外键：`operator_id → users(id)`，允许为空；`record_id` 为通用文本标识，不设外键，避免跨表多态引用破坏引用完整性。
- 主要函数依赖：`id →` 全部属性。一次审计事件持有唯一的操作人、目标、前后快照与原因，不存在由非键属性决定其他属性的约束性依赖。
- 3NF 判断：候选键为单属性，无部分依赖；无传递依赖，满足 3NF。`old_data`、`new_data` 刻意保存事件时刻的“快照值”而非当前实体属性，见第 4 节。

### 2.9 sessions（会话）

| 字段 | 类型与约束 | 说明 |
|---|---|---|
| id | bigint identity, PK | 会话代理键 |
| user_id | bigint NOT NULL, FK → users(id) | 所属用户 |
| token_hash | text NOT NULL, UNIQUE | 会话令牌摘要，不存明文 |
| created_at | timestamptz NOT NULL DEFAULT now() | 创建时间 |
| expires_at | timestamptz NOT NULL | 过期时间 |

- 候选键：`{id}`、`{token_hash}`。
- 外键：`user_id → users.id`。
- 表级约束：`expires_at > created_at`。
- 主要函数依赖：`id →` 全部属性；`token_hash →` 全部属性（令牌摘要唯一）。`expires_at` 由会话创建策略生成，依赖会话身份而非其他非键属性。
- 3NF 判断：候选键均为单属性，无部分依赖；非主属性不存在相互决定的传递依赖，满足 3NF。会话数据与审计日志隔离，审计禁止写入令牌或密码摘要。

## 3. 规范化判断汇总

| 表 | 候选键 | 主要函数依赖 | 部分依赖 | 传递依赖 | 结论 |
|---|---|---|---|---|---|
| users | id；username | id→全部；username→全部 | 无（单属性键） | 无 | 3NF |
| study_rooms | id；building+floor+name | 两候选键→全部 | 无 | 无 | 3NF |
| seats | id；room_id+seat_number；room_id+position_x+position_y | 三候选键→全部 | 无 | 无 | 3NF |
| room_schedules | room_id+weekday | 键→open_time, close_time | 无 | 无 | 3NF |
| room_closures | id | id→全部 | 无（单属性键） | 无 | 3NF |
| reservations | id | id→全部 | 无（单属性键） | 无（不复制外键路径属性） | 3NF |
| violations | id；reservation_id | 两候选键→全部 | 无 | 无 | 3NF |
| audit_logs | id | id→全部 | 无（单属性键） | 无（快照为原子值） | 3NF |
| sessions | id；token_hash | 两候选键→全部 | 无 | 无 | 3NF |

所有表均以代理键定位实体，业务唯一性由候选键（唯一约束或联合主键）保证；外键只引用被引用表的代理键，不复制被引用表的描述属性。可计算值（容量、所属房间、学习分钟、可用数量、限制状态）不落冗余列，从结构上避免由传递依赖带来的更新、插入与删除异常。

## 4. 审计快照与布局 JSON 说明

### 4.1 audit_logs 的前后快照

- **用途**：记录管理员或系统任务修改业务字段前后的值，支持 A15 要求的审计追溯与答辩演示；`operation`、`table_name`、`record_id` 定位对象，`reason` 保存取消、解除限制等操作原因，`created_at` 记录时间，`operator_id` 为空表示定时或系统任务。
- **脱敏边界**：只写业务允许字段，排除 `password_hash`、`token_hash` 及会话明细；快照不保存 Cookie 或明文令牌。
- **为何用 JSON 快照而非拆列**：不同表的被审计字段集合不同，拆成固定列会导致大量空列或为每类实体建附表；快照是某次审计事件在时间点上的不可变副本，写入后不再更新，属于“事件事实”，不是实体当前状态的冗余存储。其原子值依赖于审计记录主键，不引入部分或传递依赖，因此不破坏本表的 3NF。
- **写入时机**：由 `06_triggers.sql` 的 `write_audit_log()` 在业务语句的同一事务内经七个表级审计触发器写入，业务语句或事务回滚时不留下审计记录；sessions 与 audit_logs 不设审计触发器。管理员/学生/系统上下文通过事务局部 `set_config` 绑定，缺失或非法上下文、角色与用户不匹配、错误业务归属由触发器抛出 check_violation 拒绝。
- **推导属性 operator_role**：查询层通过 `audit_logs.operator_id` 左连接 `users.role` 推导 operator_role（operator_id 为空表示 SYSTEM），不落库为列；该值取决于查询时的 users.role，若用户角色日后变化，旧审计行的推导角色会变化，这是不新增角色快照列的历史局限。
- **可信边界与自由文本**：事务上下文由应用服务层绑定并经触发器校验，但无法证明设置来源；审计用于约束应用层误用与遗漏，不承诺抵抗拥有任意数据库权限（可改函数、禁用触发器或直接改审计表）的操作者。reason、description、cancel_reason 等自由文本原样记录与返回，不得写入口令、令牌、会话或无关敏感信息，展示按纯文本转义原则处理。
- **基线口径**：当前 quietseat_test 测试清理后的既有基线为 audit_logs=0；全新初始化并导入演示数据后按生成器实际产出与触发器覆盖离线计算的预期基线为 11120 条（基础 256 与预约阶段 10864，operator_id 全空、原因“演示数据初始化”），属于预期计算基线而非真实全量导入实测；通用测试通过明确归属的业务对象、操作者、精确审计主键与唯一标记清理并核对增量，不依赖 audit_logs 全表为空。

### 4.2 study_rooms.layout_config 布局配置

- **用途**：保存房间平面图中门窗、墙体等装饰几何，供前端 SVG 选座页绘制背景；座位本身的可交互位置、朝向与设施仍由 `seats` 表的 `position_x`、`position_y`、`rotation` 与布尔列规范存储，`layout_config` 不重复座位数据。
- **为何保留 JSON**：装饰几何随房间而异且仅用于展示，列集合不稳定；将其作为单个原子展示配置存于 `study_rooms`，避免为一次性图形数据增加多张表。业务查询、约束与统计不依赖该列，缺失时默认空对象 `{}`。
- **边界**：容量、座位状态、可用性与预约归属均从 `seats`、`reservations` 等关系表计算，不从 `layout_config` 推导；跨房间移动存在历史预约的座位由业务规则 R10 拒绝并保留历史，不靠布局字段表达。

## 5. 约束与后续脚本衔接

- 初始化顺序：`init.sql` 先加载 `01_schema.sql` 的 9 张表，再加载 `02_constraints.sql` 创建 `btree_gist` 扩展与两条排斥约束，随后加载 `05_functions.sql`、`04_views.sql` 与 `06_triggers.sql`；编号表示归类，依赖先于编号。`check.sql` 只读核对对象，`tests/integrity.sql` 在绑定 SYSTEM 测试上下文的可回滚事务内验证 A03、A04，`tests/views.sql` 在单事务内验证 M7.1 视图并回滚。
- 03 索引按后续路线图在对应任务中创建并纳入依赖顺序；04 视图已由 M7.1 创建，审计触发器与上下文契约见 `06_triggers.sql` 与 `database/README.md`。
- 当前数据库已通过 M1.2 的 A02 与 M1.3 的 A03、A04 实测，证据见 [验收记录](evidence/README.md) 与对应任务归档目录。

## 6. 统计视图与数据基础（M7.1）

`database/04_views.sql` 的四个普通视图不存储冗余副本，不改变 9 张表的 3NF；它们只读事实并定义统计粒度：

| 视图 | 粒度 | 字段类型 | 过滤、空值与边界 |
| --- | --- | --- | --- |
| `v_reservation_details` | 每预约一行 | `reservation_id`、`user_id`、`room_id`、`seat_id` 为 bigint；`seat_number` 为 varchar(16)；时间点为 timestamptz；`status` 为 text；`study_date` 为 date；`attended` 为 boolean；`study_minutes` 为 integer | `reservations JOIN seats` 一对一；`study_date=(start_time AT TIME ZONE 'Asia/Shanghai')::date`；`deadline=start_time+15 分钟`；`attended=status IN ('CHECKED_IN','COMPLETED')`；仅 `COMPLETED` 调用 `calculate_study_minutes`，其余为 0；签到/签退时间随状态可空，其余逻辑非空；保留全部状态，是内部事实源 |
| `v_room_capacity` | 每空间一行 | `room_id` bigint；`room_name` varchar(100)；`room_status` text；四个座位计数为 bigint | `study_rooms LEFT JOIN seats`，空房保留且计数全 0；按 `ACTIVE`、`MAINTENANCE`、`DISABLED` 当前状态 `FILTER` 计数；不叠加周计划、闭馆、预约或历史容量 |
| `v_user_study_stats` | 每学生每上海日一行 | `user_id` bigint；`study_date` date；计数与 `study_minutes` 为 bigint | 从明细按 `user_id, study_date` 稀疏分组；仅 `CANCELLED` 不进非取消计数；完成分钟仅已完成；仅取消日保留行且非取消计数/分钟为 0；无预约日缺行；不存当前时钟、学习日数、日均或比率 |
| `v_daily_room_stats` | 每空间每上海日一行 | `room_id` bigint；`study_date` date；计数与 `study_minutes` 为 bigint | 从明细按 `room_id, study_date` 稀疏分组；`reservations_count` 非取消、`cancelled_count` 取消、完成/违约按状态、分钟仅已完成；仅取消日保留行；无预约日缺行；不存签到率、上座率或容量 |

这些视图只用于内部统计事实；M7.2 查询负责日期补零、时段交集、排名与未预约集合，M7.3 负责页面与 A16 三方对账。A16 四条明细可独立推导 1/2、2/3、90 分钟与 270 座分钟，仅证明下游可推导性，不代替完整 A16 验收。
