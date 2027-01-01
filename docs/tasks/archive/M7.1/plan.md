# M7.1 · 统计数据库视图实施计划

## 建设背景

M6.1～M6.3 已通过单项验收、集成并归档，当前 `develop` 与 `origin/develop` 同步于 `f042643a105c42744a813298c8b2a044864d3fbe`，无活动任务。G08/G09 之后工作区基线相对设计交接包来源 `6c97b55` 仅增加治理工具、文档与归档证据，`database/` 脚本未变化。现有数据库已有 9 张表、两条排斥约束、`calculate_study_minutes` 与状态/审计触发器，但没有统计视图；学习日历、运营趋势、时段热力图与 A16 对账若各自拼装明细 SQL，容易产生重复口径、关联放大或日期边界不一致。

已完整阅读交接目录 `README.md`、`Visual.md`、`Contract.md`、`Views.sql`、`Statistics.sql`、`Acceptance.md`、`A16.json`，并用 ego-browser 离线走查 `QuietSeat-M7.html`：管理端房间/7–30 天/指标切换、趋势日与热力格读数、热门座位与未预约座位弹窗、指标说明；学生端日历选日与完成明细；A16 样本的 50%、2/3、90 分钟与 270 座分钟；无数据、加载失败与重新加载恢复。原型为离线合成数据与固定 2026-12 样本，含演练身份、固定 15:30 与角色切换，不含真实认证、数据库、服务端快照和权限，只能作为设计输入，不能作为实现证据。候选视图与真实字段核对基本一致：`reservations`/`seats`/`study_rooms` 字段、`calculate_study_minutes` 的四个时间参数既有签名、`room_schedules.weekday` 的 ISO 1–7 与 `room_closures` 的 `[start_time,end_time)` 均匹配；`Views.sql` 的四个视图是内部事实源，`Statistics.sql` 的 Q1–Q7、相对路径 API、`room_id` 投影、`rid=0`/`at` 演示参数与前端页面均属后续 M7.2/M7.3，不能在本项提前实现。设计交接的 `Contract.md` 与 `Statistics.sql` 对 Q3 `room_id` 的表述略有先后，真实视图必须保留 `room_id` 以便下游按空间归并。

## 建设目标

交付四个可独立核验的 PostgreSQL 统计视图及可重复初始化顺序，为学习日历、运营趋势、时段热力图和 A16 对账提供一致数据基础。

## 预期成果

交付 `database/04_views.sql` 的四个普通统计视图、更新后的 `init.sql` 依赖顺序、独立数据库反例测试 `database/tests/views.sql` 与同步的数据库/设计/数据字典契约文档；不改动现有表结构、索引、函数、触发器、演示数据、后端接口或前端页面。

- `v_reservation_details`：每预约一行，投影预约与座位/空间、状态、计划与实际时间、上海学习日、签到截止、是否已签到/完成和逐单完成分钟，是四视图内部事实源。
- `v_room_capacity`：每空间一行，含无座位空房，按当前座位状态统计总数/启用/维修/停用；只表达当前容量，不叠加周计划、闭馆或历史容量。
- `v_user_study_stats`：每学生每上海学习日一行，稀疏聚合非取消预约数、完成场次、违约场次与完成分钟；不固化当前时钟、学习日数、日均或比率。
- `v_daily_room_stats`：每空间每上海学习日一行，稀疏聚合非取消预约数、取消数、完成场次、违约场次与完成分钟；不固化当前时钟、签到率、上座率或历史容量。
- 明确排除：M7.2 的日期补零统计 SQL、Q1–Q7 查询、HTTP 接口与统计服务；M7.3 的学生日历、管理趋势/热力图页面、A16 三方对账与截图；任何新表、新列、新索引、新依赖、历史容量还原、预测、排名写入或 CSV 导出。

## 实施方案

影响范围限于数据库新增四个只读普通视图、初始化依赖顺序、数据库反例测试与相关契约文档；兼容现有 9 张表、两条排斥约束、`calculate_study_minutes`、10 个正式触发器、演示数据及 M6 后端接口/前端页面，不修改 01/02/05/06 的既有定义、不新增 API 或页面。

### 四视图契约、粒度与不适用范围

| 视图 | 粒度与字段类型 | 过滤/口径 | 空值与不适用范围 |
| --- | --- | --- | --- |
| `v_reservation_details` | 每预约一行：`reservation_id bigint`、`user_id bigint`、`room_id bigint`、`seat_id bigint`、`seat_number varchar(16)`、`start_time timestamptz`、`end_time timestamptz`、`status text`、`check_in_time timestamptz`、`check_out_time timestamptz`、`study_date date`、`deadline timestamptz`、`attended boolean`、`study_minutes integer` | `reservations JOIN seats` 一对一取 `room_id`/`seat_number`；`study_date = (start_time AT TIME ZONE 'Asia/Shanghai')::date`；`deadline = start_time + 15 分钟`；`attended = status IN ('CHECKED_IN','COMPLETED')`；仅 `COMPLETED` 调用 `calculate_study_minutes`，其余为 0 | 签到/签退时间随状态可空，其余逻辑非空；不含 room_name、当前房间/座位状态、当前容量或比率；所有预约状态均保留，不作为对外响应 |
| `v_room_capacity` | 每空间一行：`room_id bigint`、`room_name varchar(100)`、`room_status text`、`total_seats bigint`、`active_seats bigint`、`maintenance_seats bigint`、`disabled_seats bigint` | `study_rooms LEFT JOIN seats` 按房间分组；`count(s.id)` 与按 `ACTIVE`/`MAINTENANCE`/`DISABLED` 的 `FILTER` 计数；空房保留一行全 0 | 计数字段非空；只表示当前设备状态，不叠加周计划、闭馆、预约或历史容量，不得单独充当上座率分母 |
| `v_user_study_stats` | 每学生每上海日一行：`user_id bigint`、`study_date date`、`reservations_count bigint`、`completed_count bigint`、`no_show_count bigint`、`study_minutes bigint` | 从 `v_reservation_details` 按 `user_id, study_date` 分组；`reservations_count` 仅 `status <> 'CANCELLED'`；完成/违约按状态计数；`sum(study_minutes)` 仅已完成分钟 | 聚合后的计数与分钟非空；仅按预约存在的日生成稀疏行，无预约日不补零；含仅取消日（非取消计数与分钟为 0）；不存当前时钟、学习日数、日均或签到率 |
| `v_daily_room_stats` | 每空间每上海日一行：`room_id bigint`、`study_date date`、`reservations_count bigint`、`cancelled_count bigint`、`completed_count bigint`、`no_show_count bigint`、`study_minutes bigint` | 从 `v_reservation_details` 按 `room_id, study_date` 分组；`reservations_count` 仅非取消，`cancelled_count` 统计取消，完成/违约按状态计数；`sum(study_minutes)` | 聚合后的计数与分钟非空；仅按预约存在的日生成稀疏行，无预约日不补零；含仅取消日；不存签到率、上座率、开放容量、日期补零或当前时钟 |

- **完成分钟与预约覆盖分离**：只有 `COMPLETED` 的逐单 `calculate_study_minutes` 汇总进 `study_minutes`；非取消的 `BOOKED`/`CHECKED_IN`/`COMPLETED`/`NO_SHOW` 计入覆盖或预约数量。`CHECKED_IN` 提前签到不计完成分钟，`CANCELLED` 不进完成分钟和非取消计数；预约覆盖、小时交集、签到率与按空间排名由 M7.2 从这些原始列计算。
- **稀疏聚合与下游补零**：两个日聚合视图只返回有预约的日期键；M7.2 查询对请求区间生成日期序列后左连接并补零，零分母转 `null`/“暂无数据”；当前时钟 `T`、`as_of`、`attended` 截止判定与比例只在 M7.2/M7.3 单次快照中计算，不固化进视图。
- **不读敏感与无关数据**：四个视图只读取 `reservations`、`seats`、`study_rooms` 与不可变 `calculate_study_minutes`，不读 `sessions`、`password_hash`、自由文本、`audit_logs` JSON 或 `room_closures`/`room_schedules` 的当前状态；不改写、不调用过期结算函数、不钉住写入锁。

### 初始化顺序与存量安装

- `init.sql` 保持 `ON_ERROR_STOP` 与单事务，依赖顺序调整为 `01_schema.sql → 02_constraints.sql → 05_functions.sql → 04_views.sql → 06_triggers.sql`；编号表示归类，依赖先于编号，不能为加视图重跑建表或替换既有函数。`database/README.md` 同步记录新顺序、存量安装、重复执行与失败恢复。
- 存量 `quietseat_test` 仅在后续获得明确权限后，以独立事务应用 `database/04_views.sql`；应用前先只读核对目标数据库、当前用户、schema、`calculate_study_minutes` 签名、同名对象与列名/顺序/类型。若发现非本项目对象、已有不兼容视图列或阻塞依赖立即停止并保留现场，不使用 `DROP CASCADE`、不清库、不重建表。
- 重复执行使用 `CREATE OR REPLACE VIEW` 且保持列名、顺序、类型稳定；首次安装、二次执行、故意失败事务回滚分别记录对象目录与数据指纹。全新空库初始化未获本轮授权时不创建、不重建；若后续未获单独授权，交付材料必须明确标记“空库初始化未实测”，不得用存量库结果替代。

### 独立验证与反例设计

- **V01 依赖与可重复性**：目录断言四视图存在、列名/顺序/类型正确、`05_functions.sql` 先于 `04_views.sql`、`04_views.sql` 先于 `06_triggers.sql`；记录安装前后表、列、约束、索引、触发器、函数、视图、序列目录与九表行数/审计基线。单事务应用、重复执行、故意失败回滚分别核对；失败事务内临时探针不残留，既有对象与数据不变。
- **V02 粒度与 A16 下游可推导性**：按 A16 固定样本构造唯一标记临时夹具，四条预约明细应得到 1 行房间容量（2 个启用座位）、2 条学生日（S1：非取消 2、完成 1、完成分钟 90；S2：非取消 1、违约 1、完成分钟 0）、1 条房间日（非取消 3、取消 1、完成 1、违约 1、完成分钟 90）。另加无座位空房应保留容量 0 行、无预约日不生成稀疏行；学生同日跨两个房间仍只有一条学生日；仅取消日保留稀疏行且非取消计数/完成分钟为 0；同一房间多学生、同一学生多房间时逐组核对总和与行数，覆盖关联放大反例。
- **V03 时长与边界**：提前签到 13:55、计划 14:00–16:00、15:00 完成应计 60 分钟；14:02:40 签到至 14:03:39 完成应计 0 分钟（59 秒向下取整）；未完成记录为 0；当前座位改维修后历史完成记录仍保留原值，当前容量启用数相应下降；上海日期边界使用 UTC 前一日时间戳验证 `study_date` 取上海日；切换会话 `SET TIME ZONE` 到 UTC/其他时区后 `study_date`、`deadline` 不变。
- **A16 独立手算边界**：从四条基础明细独立推导上座率 1/2、签到率 2/3、完成分钟 90 与预约覆盖 270 座分钟（唯一非取消计划区间贡献 120+90+60，周三 09 点 30、10/11/14/15 点各 60，其余 163 格为 0）。该推导只证明下游可由四视图原始列正确推出，不等于 M7.2 的 Q1–Q7/API 或 M7.3 页面已通过；测试期望必须手写/由独立基础行计算，禁止用被测视图或同一函数反向生成期望。
- **安装与清理边界**：所有数据库行为用例优先在单个事务内构造唯一标记夹具并回滚；API/UI 烟测若需持久临时账号或记录，按本轮唯一标记、明确归属与精确主键清理，禁止按最大 ID、时间范围、全表或宽泛原因删除，禁止清库、`TRUNCATE`、重置序列与全库过期扫描。清理前用另一独立会话写入一条合法保留记录，先核对该记录逐字段不受主夹具清理影响，之后仅按其自身精确主键清理；同时核对九表基线、审计增量/既有审计保留、视图与既有对象无残留。

### 验证层次与职责

- `static`：工程检查与文档链接、SQL 包含顺序、当前任务差异范围。
- `db`：授权 `127.0.0.1:5432/quietseat_test` 上的人工数据库日志，包含目录签名、单事务安装、重复执行、失败回滚、V01–V03 正反例、A16 下游推导、清理对账；原始日志经 `collect` 导入 `manual/`，不写入自动清单。
- `api`、`ui`：不新增统计接口和页面；安装视图后做既有健康/登录/管理只读接口与真实浏览器既有学生/管理页面烟测，记录状态码、脱敏请求摘要、视口、控制台/网络错误与真实 PNG/JPEG，原型截图不作实现证据。
- `build`、`regression`：由 Harness 固定入口实际执行类型检查、生产构建、已有前端测试、已有后端测试与完整脚本回归；不能用局部命令结果替代。
- 失败场景（缺少 `calculate_study_minutes`、已有不兼容视图、事务半安装、关联放大、日期/时区偏移、清理越界、既有基线变化）必须保留失败现场，修正后重测并新建轮次；不可放宽断言或伪造成功。

## 验收标准

成功条件为：四视图粒度、字段类型、空值、过滤与不适用范围可由目录检查和独立手算反例核验；A16 四条明细可推导一条容量、两条学生日、一条房间日及 1/2、2/3、90 分钟、270 座分钟的下游预期；存量库单事务安装、重复执行、失败回滚、精确清理与另一会话记录保留通过；现有静态、回归、构建、API 与 UI 烟测无回归；空库重建未授权时如实标记未实测。具体判据见 AC01 至 AC08。

## 风险与应对措施

- **粒度或关联放大**：`v_reservation_details` 的座位关联必须保持一预约一行；两个日聚合按自身粒度汇总，禁止把不同粒度视图直接连接后再求和；用 A16 四条明细、跨房同日与多学生多房间样本独立核对行数和总和。
- **时间与日期边界**：`study_date` 必须显式使用 `Asia/Shanghai`，`deadline` 使用绝对 `timestamptz`；覆盖上海日/UTC 日不一致与切换会话时区反例，避免依赖服务器时区或会话时区。
- **当前状态与历史混淆**：`v_room_capacity` 只表达当前容量，当前维修/停用不得抹去历史预约明细或完成分钟；Q1 的开放计划、闭馆与当前容量叠加留给 M7.2，禁止把 `get_available_seats` 结果当容量分母。
- **依赖与初始化兼容**：`04_views.sql` 必须在 `05_functions.sql` 之后、`06_triggers.sql` 之前加载；已有库缺函数、同名对象不兼容或列签名冲突即停，不 `DROP CASCADE`、不清库、不替换既有函数；重复执行与失败回滚须有对象/数据对账。
- **清理越界与基线污染**：临时夹具只用唯一标记与精确归属清理，禁止最大 ID/时间范围/全表删除与序列重置；清理前保留另一会话合法记录作反例，保留既有审计行，禁止触碰演示数据或课程库。
- **范围蔓延与证据失实**：不提前实现 M7.2 查询/API 或 M7.3 页面，不安装依赖、不改 Harness/Hooks；原型、候选 SQL 或局部静态检查不能替代真实数据库、既有 API 与真实页面烟测；空库初始化未授权则不创建并明确披露未实测。

## 待决策事项

请批准本计划，并确认后续实施授权仅限 `127.0.0.1:5432/quietseat_test` 内的四个视图 DDL 安装/重复执行/失败回滚、回滚事务数据库反例、唯一标记临时夹具及精确清理、现有回归与临时回环 API/UI 烟测。确认不授权新建或重建空库、清库、`TRUNCATE`、重置序列、修改演示数据、全库过期扫描、修改 01/02/05/06 既有定义、修改后端/前端/Harness/Hooks/依赖或提交推送；确认 M7.2 统计查询/API 与 M7.3 页面不在本项范围；空库初始化若未另获授权将在交付材料中标为未实测。

---

## 基线与依赖

分支 `feat/m7.1-statistics-views` 由已同步 `develop` 的 `f042643a105c42744a813298c8b2a044864d3fbe` 经 `task.py create` 创建，记录用户原话“验收 M6 阶段，允许开始 M7.1 的计划建设。”；M6.1–M6.3 均归档，G09 已归档，无其他活动任务。设计交接包基于 `6c97b55`，经 `git diff --stat 6c97b55..f042643` 核对后续只涉及 G08/G09 工具、规则、文档与归档证据，不涉及 `database/`。按归档材料，`quietseat_test` 既有基线为 9 表 users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，3 个既有函数与 10 个正式触发器保留；本轮未连接数据库，实施前需在授权范围内只读复核实际基线。归档回归基线为后端 118 项、前端 28 套件 134 项，实施时以当次实测为准；不新增依赖或锁文件变化。依据：交接包全部文本材料、`docs/requirements.md` R01–R10、`docs/acceptance.md` A16、`docs/design.md`、`database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`06_triggers.sql`、`database/README.md` 与路线图 M7.1；技能路由为计划 writing-plans、实施测试 tdd/test-driven-development、故障 systematic-debugging、真实浏览器 ego-browser、交付前 code-review。

## 文件与权限

本轮只填写 `docs/tasks/active/M7.1/plan.md` 并运行计划校验与摘要，停在 PLAN_REVIEW；不修改业务源码、数据库、测试、文档或 Harness/Hooks，不连接数据库、不执行 DDL、不启动服务、不安装依赖、不提交或推送。获批实施后允许新增/修改：`database/04_views.sql`（新增四个视图）、`database/init.sql`（仅依赖顺序）、`database/tests/views.sql`（新增反例与对账）、`database/README.md`、`docs/design.md`、`docs/data-dictionary.md`、`README.md`（仅必要同步）与本任务材料/证据；不修改 `database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`06_triggers.sql` 的既有定义，不修改 `backend/`、`frontend/`、`scripts/`、`AGENTS.md`、`docs/harness.md`、历史封存材料、依赖或 Git 配置。实施阶段数据库操作严格限定 `127.0.0.1:5432/quietseat_test`：仅应用与验证四个 `CREATE OR REPLACE VIEW`、在回滚事务内构造/清理唯一标记夹具、按精确归属清理临时对象/行、运行现有回归；API/UI 烟测仅使用临时回环 uvicorn 测试档案与 Vite，结束后停止本次进程；不得新建/重建/删除数据库、不得访问课程库或开发库、不得修改演示数据、清库、`TRUNCATE`、重置序列、全库过期扫描，不得把真实凭据、令牌或会话写入日志/截图/证据。

## 顺序步骤

1. 对照交接包与当前脚本冻结四视图粒度、列名/类型/空值/过滤口径和不适用范围，确认基线差异仅治理工具与文档、不涉及 `database/`。
2. 在授权测试库先做只读前置核对：数据库/用户/schema、`calculate_study_minutes` 签名、同名视图与列、9 表行数、既有对象与审计基线；发现不兼容对象立即停下保留现场。
3. 先编写 `database/tests/views.sql` 的失败反例，覆盖四视图签名与依赖、A16 四条明细对账、空房、同日跨房、仅取消、提前签到、59 秒零分钟、维修保留历史、关联不放大、日期边界和会话时区。
4. 在缺少视图时运行反例确认脚本非零失败并可复现，记录失败输出；期望值由手写基础行和独立计算得到，禁止用被测视图生成期望。
5. 实现 `database/04_views.sql` 四个普通视图，复用 `calculate_study_minutes`，保持定义不读会话/敏感数据、不写库、不固化 `now()`、比率或历史容量。
6. 更新 `database/init.sql` 为 `01→02→05→04→06` 顺序，保持 `ON_ERROR_STOP` 与单事务；同步 `database/README.md`、`docs/design.md`、`docs/data-dictionary.md` 与 `README.md` 的视图契约、安装/重复/回滚/空库未实测说明。
7. 静态复核视图定义、差异范围、文档链接与既有测试对新的初始化顺序的兼容性，确认没有新增依赖、锁文件变化或敏感内容。
8. 准备并记录只适用于授权 `quietseat_test` 的安装、重复执行、失败回滚、对象/数据指纹、唯一标记清理和另一会话记录保留的验证材料，等待统一验证轮次执行。

## 验收矩阵

| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | `database/04_views.sql` 提供 `v_reservation_details`、`v_room_capacity`、`v_user_study_stats`、`v_daily_room_stats` 四个普通视图，列名/顺序/类型、粒度、空值、过滤与不适用范围符合契约；不读 sessions/密码/自由文本/审计 JSON，不固化当前时钟、比率或历史容量 | static、db、人工复核 |
| AC02 | A16 四条固定明细可得到一条容量、两条学生日与一条房间日；空房容量 0 行保留、无预约日不生成稀疏行，同日跨房仍为一条学生日，仅取消日不增加完成分钟与非取消计数；关联不放大，1/2、2/3、90 分钟、270 座分钟由独立手算推导并标注为下游可推导性而非完整 A16 通过 | db、人工复核 |
| AC03 | 提前签到 13:55、14:00–16:00 计划、15:00 完成计 60 分钟；14:02:40 至 14:03:39 计 0；未完成计 0；当前维修不抹去历史完成；上海日期边界与切换会话时区后 `study_date`/`deadline` 不变，测试期望独立生成 | db、人工复核 |
| AC04 | `init.sql` 顺序为 01→02→05→04→06；在授权存量库单事务安装、重复执行与故意失败回滚均核对四视图签名、既有表/列/约束/索引/触发器/函数/种子不变、失败事务无半安装；存量升级结果与空库初始化分开标注，空库未授权时不创建并按未实测披露 | static、db、人工复核 |
| AC05 | 实施前后核对九表与对象目录、审计基线和视图签名；临时夹具使用唯一标记与精确归属清理，另一独立会话合法记录在清理后逐字段保留，禁止最大 ID、时间范围、全表删除、清库、TRUNCATE 或序列重置 | db、regression、人工复核 |
| AC06 | 安装视图后既有 `/api` 健康/登录/管理只读接口烟测返回预期状态且无敏感信息；真实 ego-browser 对既有学生/管理页面做桌面与移动烟测，记录视口、控制台/网络错误和真实 PNG/JPEG，不新增统计接口或页面 | api、ui、人工复核 |
| AC07 | `database/README.md`、`docs/design.md`、`docs/data-dictionary.md`、`README.md` 与任务材料同步视图契约、依赖顺序、安装/重复/回滚、清理边界及 M7.2/M7.3 排除项；工程静态检查、完整回归、类型检查与生产构建通过，既有后端/前端测试无删除、无跳过，无新增依赖 | static、build、regression、人工复核 |
| AC08 | 变更严格限于授权文件与任务材料，不修改 01/02/05/06 既有定义、后端、前端、脚本、Harness、Hooks、历史证据或依赖；不实施 M7.2 查询/API、M7.3 页面或任何统计写入 | static、regression、人工复核 |

## 停止条件

本任务必测项为 api、build、db、regression、static、ui。本轮只填写计划并运行 `python scripts/task.py plan M7.1` 与 `python scripts/task.py summary M7.1`，随后停在 PLAN_REVIEW 等待 Codex 独立复核与用户批准；未获明确批准前不得 start、实施、连接数据库、执行 DDL、启动服务、安装依赖、提交或推送，不进入 M7.2 或 M7.3。获批后按批准顺序逐项执行，先验证失败反例再最小实现；testing 开轮后由 run 采集 static/build/regression，数据库日志、既有 API 请求记录与真实 UI 截图先存原始目录再经 collect 导入 manual/，禁止覆盖自动清单；之后按 preflight → verify → review 保存分轮证据并停在 ACCEPTANCE 等待独立复核，不得自行 accept、commit、push、merge。若出现缺失/不兼容依赖、视图签名冲突、存量基线异常、安装半提交、关联放大或时间边界失败、清理越界、敏感信息泄漏、真实数据库/浏览器证据不可复现，或需要修改未授权文件/依赖/数据库对象，立即保留现场并 fail 或 block，不放宽断言、不用原型截图或模拟响应冒充实测，不自行扩大授权或范围。
