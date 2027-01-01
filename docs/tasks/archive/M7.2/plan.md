# M7.2 · 统计 SQL 与统计 API 实施计划

## 建设背景

M7.1 已验收、集成、发布并归档，`develop` 已包含四个统计视图与独立验证；当前没有统计查询脚本和统计 HTTP 接口，M7.3 的学习日历、管理趋势看板与时段热力图缺少统一数据服务。已重新阅读设计交接包 `README.md`、`Visual.md`、`Contract.md`、`Statistics.sql`、`Acceptance.md`、`A16.json` 并再次离线走查 `QuietSeat-M7.html` 的管理端、学生端、A16、热力图与无数据状态：原型使用合成空间、固定 2026-12 样本与模拟控制，不含真实认证、服务端快照、历史翻月与权限错误，只能作为设计与口径输入，不能作为实现证据。M7.1 实际交付的四个视图与字段签名已满足 `Statistics.sql` 对 Q1–Q6 的依赖；`Statistics.sql` 的 `d1/d2/rid/uid/at` 与 `rid=0` 仅作内部示例约定，生产 API 必须省略 `room_id` 表示全部、禁止传入 0，`uid` 必须来自会话，`at` 必须由服务端单次采样。参考 SQL 的 Q7 全历史从未预约反连接没有对应 HTTP 响应字段，M7.2 只在示例 SQL 与验证中交付，不擅自新增接口字段。

## 建设目标

交付可运行只读统计 SQL 与三个真实统计 GET API，为 M7.3 日历、看板和热力图提供统一数据服务。

## 预期成果

交付 `database/examples/statistics.sql` 只读参数化示例、`backend/app/api/statistics.py`、`backend/app/services/statistics.py`、`backend/app/repositories/statistics.py`、路由与错误处理接线、`backend/tests/test_statistics.py` 及同步文档；不修改四个正式视图语义，不修改表结构、索引、触发器、前端、依赖或 Harness。

- `GET /api/me/statistics`（STUDENT 本人）：返回 `meta`、`summary{study_minutes,study_days,completed_count,no_show_count}`、零填充 `days[{day,study_minutes,completed_count,no_show_count}]` 与仅本人 `COMPLETED` 的 `sessions[{reservation_id,day,room_id,room_name,seat_number,start_time,end_time,study_minutes}]`。
- `GET /api/admin/dashboard`（ADMIN）：返回 `meta`、`current{occupied,capacity,occupancy_rate}`、`summary{reservations_count,study_minutes,no_show_count,signed,eligible,attendance_rate}`、零填充 `days`、`top_seats`、`unused_seats`；`include_heatmap=true` 时在同一快照附 `heatmap`。
- `GET /api/admin/heatmap`（ADMIN）：返回 `meta` 与 `heatmap{unit:"seat_minutes",cells:[{weekday,hour,seat_minutes}]}` 168 格；与 dashboard 复用同一查询实现。
- `database/examples/statistics.sql`：在单一只读快照事务内提供 Q1–Q7 可运行示例，覆盖日期补零、当前上座率、趋势/签到率、个人日历、时段交集、热门座位窗口排名、期间未预约 Q6 与全历史从未预约 Q7；仅用于 SQL 对账与答辩示例，不直接暴露给浏览器。
- 明确排除：M7.3 页面、URL 状态、前端组件、U01/U02 视觉与交互验收；个人违约明细接口；CSV、预测、学生排名、历史容量还原、任何写操作、新增表/列/索引或依赖。

## 实施方案

影响范围限于新增统计只读示例 SQL、后端统计 API/服务/仓储、路由注册、真实数据库测试与相关文档；兼容 M7.1 四个视图、既有鉴权/错误体/分页与 118 项后端、134 项前端基线，不修改视图业务语义、表结构、索引、触发器、既有业务接口、前端页面、Harness/Hooks 或依赖，不提前实现 M7.3 页面。

### HTTP 契约与严格参数校验

三个路由均为只读 GET，沿用 `/api`、现有会话 Cookie、`{code,message}` 错误体与 `database_profile`。`from`、`to` 为必填成对 `YYYY-MM-DD`，区间上下界均包含、跨度 1–31 天、`from <= to`、`to` 不晚于采样时点在上海的今天，历史下界允许。API 不提供隐藏默认值，M7.3 页面负责“学生默认本月一日至今天、管理端默认含今天近 7 日”；示例的 `at/uid/rid=0` 不得出现在生产参数中。

- 先鉴权再处理资源和参数：匿名、失效或停用 401 `UNAUTHENTICATED`；学生访问管理端 403 `FORBIDDEN`；管理员访问个人统计 403 `FORBIDDEN`；受限学生仍可读取本人历史。管理端 `room_id` 可选正整数，0、负数、布尔/非整数或重复参数返回 422；合法但不存在的空间返回 404 `NOT_FOUND`（在鉴权与基础参数合法后查库）。
- 三个路由均拒绝未知、重复或越权查询参数：个人接口仅允许 `from`、`to`，管理接口仅允许 `from`、`to`、`room_id`，dashboard 额外允许 `include_heatmap`；传入 `user_id`、`as_of`、`include_heatmap` 给非允许接口等一律 422 `VALIDATION_ERROR`。非法日期、缺失成对、逆序、超 31 天、未来上界、非法布尔值统一 422；GET 方法错误沿用 405。
- `meta` 固定包含 `from`、`to`、`timezone:"Asia/Shanghai"`、`as_of`（带 `+08:00` 的 ISO 8601）与 `room_id`（全部或学生为 `null`，管理筛选为整数）；`days` 按 day 升序、无重复且覆盖区间每一天；`cells` 先 weekday 1–7 再 hour 0–23；`sessions` 按 `start_time,reservation_id` 排序；`top_seats` 按次数降序、`room_id,seat_id` 升序截断 5 行。所有 API 时间点统一序列化为 `Asia/Shanghai` 带偏移 ISO 8601，ID 为整数，分钟与计数为整数，比例为 0–1 原始数值或 `null`。

### 指标口径与服务层/仓储层

- **Q1 当前上座率**：使用采样时点 T 的上海本地星期和时钟；仅统计 `study_rooms.status='ACTIVE'`、当天 `room_schedules` 满足 `open_time <= 本地时刻 < close_time`、无 `room_closures` 覆盖 `[start_time,end_time)` 的房间；分母为这些房间当前 `v_room_capacity.active_seats` 之和，分子在同范围房间中按 `v_reservation_details` 关联当前 `seats.status='ACTIVE'` 去重统计 `CHECKED_IN` 且 `greatest(start_time,check_in_time) <= T < end_time` 的座位。禁止用 `get_available_seats` 结果充当分母；缺周计划、停用、维修、重叠闭馆不重复扣减；容量 0 时 `occupancy_rate=null`，分子 0 且分母正时为 0。日期范围切换不回放历史容量，当前指标始终按 T。
- **Q2 趋势与签到率**：按计划开始上海日；`reservations_count` 为非取消记录数（含 BOOKED/CHECKED_IN/COMPLETED/NO_SHOW），`study_minutes` 仅 COMPLETED 求和，`no_show_count` 为 NO_SHOW；`eligible` 在明细层按 `status<>'CANCELLED' AND deadline<=T` 统计，`signed` 为其中 `CHECKED_IN/COMPLETED`；跨日/跨房先分别汇总分子、分母再相除。`v_daily_room_stats` 与明细/签到部分分开聚合后按日期左连接，禁止把不同粒度结果直接连接放大；缺日补零，空分母为 `null`，逾期 BOOKED 只进入分母不推断为已记违约。
- **Q3 个人学习日历**：SQL 以会话用户 ID 为过滤条件，只从 `v_user_study_stats` 按日左连接生成日期序列补零；`study_days` 为本人区间内 `study_minutes>0` 的天数，`completed_count` 含 0 分钟完成场次；`sessions` 仅本人 `COMPLETED` 明细，关联房间名并包含 `room_id`，用 `calculate_study_minutes` 已产出的分钟，不读取其他学生记录再在应用层筛选；个人常去空间由 M7.3 从完整 `sessions` 汇总，本接口不新增字段。
- **Q4 热力图**：按上海自然日生成每日 24 个小时槽，将非取消预约 `[start_time,end_time)` 与小时 `[lo,lo+1h)` 求半开交集，按 ISO 星期与小时累加整数座分钟；包含 NO_SHOW、CHECKED_IN、COMPLETED，排除 CANCELLED，保留提前结束的原预约时段；不除以周数，168 格总和必须等于区间非取消计划座分钟，仅反映预约需求，不推断实际使用或开放率。
- **Q5 热门座位**：非取消预约按 `room_id+seat_id` 计数并关联房间名，使用 `dense_rank() OVER (ORDER BY count DESC)`，同分共享名次，按次数降序、`room_id,seat_id` 升序取前 5 行；`n` 映射为 `count`，不返回学生身份，不把并列截断误称为全局唯一排名。
- **Q6/Q7 未预约座位**：Q6 返回选定范围全部座位（含 MAINTENANCE、DISABLED）中在 `[from 00:00+08, (to+1) 00:00+08)` 无非取消预约的座位，按 `room_id,seat_id` 排序并关联房间名；Q7 用全历史 `NOT EXISTS` 检查任意状态（含取消）是否出现过，只在 `statistics.sql` 与测试中交付，Q6/Q7 结果必须在“仅取消记录”样本上有差异。
- **服务/仓储边界**：路由负责参数外形与依赖，服务负责严格日期/范围/房间校验、单次 `as_of`、响应装配和 `StatisticsError`（422/404 映射），仓储只执行 Psycopg 参数化 SQL 并返回原始类型；所有查询复用 M7.1 视图与既有函数，不拼接用户输入、不读 `sessions`/密码/自由文本/审计 JSON、不写库、不调用过期结算。`database/examples/statistics.sql` 采用 psql 变量和显式只读事务，仅作示例与人工对账，不替代应用绑定参数。S2 在 A16 固定样本中有一条 NO_SHOW 和一条 CANCELLED，正确预期是 `study_minutes=0`、`study_days=0`、`completed_count=0`、`no_show_count=1`、`sessions=[]`，其 `days[].no_show_count` 同样为 1；禁止为迎合错误预期修改视图或业务口径。

### 时间快照、一致性与性能

- 每次请求由可注入时钟采样一次带时区 T，转换为上海时区并用于未来上界判断、`as_of`、Q1 当前上座与 Q2 签到截止；同一请求内禁止重复取当前时间。鉴权在独立连接完成后，统计服务另开 `database.transaction(profile)`，在首条业务查询前执行 `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY`（复用既有 `begin_read_snapshot` 模式），在同一连接读取当前、趋势、排行、未预约及可选热力图；GET 不触发过期扫描、不加写锁、不产生审计或会话写入。
- `dashboard?include_heatmap=true` 与独立 `heatmap` 复用同一查询函数，但快照边界不同：同一次 dashboard 请求内的 `current`/`summary`/`days`/`top_seats`/`unused_seats` 与附带的 `heatmap` 必须使用同一统计连接、同一 `REPEATABLE READ READ ONLY` 快照与同一采样时间 T；独立 `GET /api/admin/heatmap` 是另一个 HTTP 请求，拥有自己的快照，不承诺并发写入情况下与先前 dashboard 数据完全一致，测试不把两个独立请求强行拼合成同一 T。响应生成后校验分子不超分母、日期齐全无重复、168 格齐全、日累计等于汇总等不变量；发现内部不一致返回明确错误而非伪造零值。
- 性能上全部聚合与日期补零在数据库完成，SQL 使用日期范围与房间谓词、按日期连接小时槽而不是把全部预约加载到 Python，不按天 N+1 查询；31 天窗口上限与 `unused_seats` 完整简表遵循现有契约，M7.2 不新增索引或依赖，M8.3 再评估查询优化。在现有演示数据规模（5 房、216 座、10000 条预约）上对 Q2 趋势聚合、Q4 热力图、Q5 热门座位分别记录代表性 `EXPLAIN (ANALYZE, BUFFERS)` 执行计划，核对扫描行数、返回/中间结果行数、主要执行节点（Seq Scan/Index Scan/Join/Sort/Aggregate 等）、Buffers、查询次数与耗时，识别重复扫描与关联放大风险；不强制使用索引，不把单次最快耗时或测试数量当正确性结论。

### 独立验证与反例设计

- **先失败测试**：先编写 `backend/tests/test_statistics.py` 的 A16 与参数/口径反例并在实现前确认失败，再最小实现通过；覆盖错误候选（只改测试内预期或受控替代查询，不改正式视图），证明断言能捕获关联放大、取消记录计入、按计划时长替代完成分钟、重复取时点或空分母误算等语义错误。
- **A16 SQL/API 对账**：在授权 `quietseat_test` 用唯一标记临时空间/座位/学生/周计划/预约构造固定夹具，注入 T=`2026-12-30T15:30:00+08:00`；独立手算预期为当前 1/2（0.5）、签到 2/3（0.6666666666666666）、预约 3、完成 90 分钟、周三 09/10/11/14/15 点 30/60/60/60/60 座分钟、其余 163 格 0、合计 270、热门 A01=2/A02=1、未预约空、S1 学习 1 天/完成 1 场/90 分钟；S2 有 1 条 NO_SHOW 与 1 条 CANCELLED，预期 `study_minutes=0`、`study_days=0`、`completed_count=0`、`no_show_count=1`、`sessions=[]`，对应日期 `days[].no_show_count=1`。分别执行 `database/examples/statistics.sql` 与真实 API 同参数请求，与基础明细/独立期望逐项核对，验证 7 天范围缺失日补零；不使用被测视图/接口反向生成期望，也不以两个共享错误实现的一致作为正确性证明。M7.2 只完成 SQL/API 层 S01，不宣称 M7.3 页面与完整三方对账通过。
- **S02 边界**：开门瞬间计入、关门瞬间排除；缺周计划、房间/座位停用、维修、重叠闭馆不重复扣减；13:55 提前签到在 14:00 前不占当前座位、14:00 占、16:00 释放；截止前 1 秒不入签到分母、恰好截止入分母、逾期 BOOKED 入分母但不入 `no_show_count`；当前容量使用当前状态，历史完成不受维修影响。
- **S03 区间、排行与日期**：09:30–11:00 只在 09、10 桶分别 30/60 且逐桶总量守恒；跨月、跨年、闰日与 31 天端点日期序列无缺日/重复日，超过 31 天或未来上界 422；同名座号不同房间按 `room_id+seat_id` 区分；并列第 5 名保留并列名次并按稳定键截断；只有取消或无预约时段返回全零/空集合与 `null` 比率；Q6 与 Q7 在仅取消样本上不同。
- **S04 权限、异常与并发**：匿名/过期/停用 401、学生管理接口 403、管理员个人接口 403、受限学生可读本人历史、学生无法指定他人、未知/重复参数与越权参数 422、合法不存在房间 404；只读 GET 前后九表业务与审计无新增。并发验证必须使用真实独立连接与同步屏障并保存明确执行时序、连接与数据对账依据：统计连接先设置 `REPEATABLE READ READ ONLY` 并执行首次实际读取建立快照（仅 `SET TRANSACTION` 不算建立快照），屏障通知另一连接完成一次业务变更（如取消或签到）并提交，统计连接随后继续读取并返回同一旧快照下的完整一致结果；该请求结束后新请求读取最新状态。验证当前请求内部 current/day/ratio 不混时点，不把两个独立 HTTP 请求的并发结果强行拼合。
- **数据库隔离与清理**：所有真实夹具仅在授权 `127.0.0.1:5432/quietseat_test` 创建，使用唯一标记与精确归属清理，禁止最大 ID、时间范围、全表删除、清库、`TRUNCATE` 或重置序列；真实写入夹具按 M6.2 上下文，清理前后用 M7.1 的 `views_digest.sql` 核对对象与九表数据稳定摘要、保留另一会话合法记录与既有审计，演示数据不变。保留四个正式视图与 10 个触发器；不执行全库过期扫描或周期任务。
- **API/UI/DB 证据分层**：backend pytest 和真实数据库测试提供自动回归；人工 `db` 日志记录 `statistics.sql` Q1–Q7、独立对账、对象/数据摘要与清理；人工 `api` 日志记录真实回环 HTTP 请求/响应字段与错误矩阵；`ui` 因 M7.2 不改前端，仅对既有学生/管理页面做真实桌面/移动烟测并保存 PNG，不把原型截图或既有页面冒充 M7.3 统计页面。`build`/`regression` 由 Harness 固定入口执行。

## 验收标准

成功条件为：三个统计 GET 接口按契约返回完整字段、严格校验、正确鉴权且只读无副作用；Q1–Q6 与个人统计口径在 A16、边界、区间、排行、零分母与补零样本上与独立手算一致；`database/examples/statistics.sql` 可运行并与 API 对账，Q6/Q7 区分正确；读取使用单只读快照与单一时点并在并发变化下保持快照自洽；错误候选可让断言失败；学生数据隔离、敏感信息不输出、测试夹具精确清理且数据库对象/数据稳定；静态、构建、完整回归与既有页面 UI 烟测通过。具体判据见 AC01 至 AC09。

## 风险与应对措施

- **口径漂移与多表放大**：Q1 分母必须来自当前启用容量叠加周计划与闭馆而非 `get_available_seats`；Q2 分开聚合日统计与签到分母再按日连接；Q3 在 SQL 层过滤本人；Q6/Q7 语义不得混用。所有关键样本用基础明细独立手算，不用同一视图或接口自证。
- **时间与零值语义**：统一使用带偏移 T 与上海自然日 `[起日零点,末日次日零点)`，同一请求只采样一次；分母 0 返回 `null`、分子 0 且分母正返回 0、缺日补零、失败不得补零；覆盖开门/关门、签到截止、13:55 提前签到、16:00 释放、跨月和闰日边界。
- **权限、参数与隐私**：严格拒绝未知/重复/越权查询参数与 `user_id`/`as_of` 注入；学生身份只取会话且在 SQL 过滤，管理员响应不返回学生身份或自由文本，读不到 `sessions`、密码或审计 JSON；所有 SQL 参数化、错误不泄露 SQL 或堆栈。
- **快照与并发**：`REPEATABLE READ READ ONLY` 必须在统计连接首条业务查询前设置，快照在首次实际读取时建立；鉴权独立连接完成，所有指标共用一个连接与一个 T；dashboard 同请求附 heatmap 必须同连接同快照同 T，独立 heatmap 请求不承诺跨请求并发一致；测试用真实独立连接与同步屏障按“首次读取建立快照→另一连接变更并提交→当前请求继续读取→后续请求读新值”的时序证明旧快照内部一致、新请求全新，不能用顺序调用或模拟响应替代。
- **性能与范围蔓延**：31 天范围与房间/日期谓词下推，聚合和补零在数据库完成，避免 N+1 与 Python 全量加载；在演示规模记录 Q2/Q4/Q5 代表性 `EXPLAIN (ANALYZE, BUFFERS)` 的节点、扫描/中间行数、Buffers、查询次数和耗时，识别重复扫描与关联放大，不以最快单次作结论；本轮不新增索引、不强制使用索引，优化留待 M8；不新增依赖、不改正式视图/表/触发器/前端；不提前实现 M7.3 页面或新增 Q7 HTTP 字段。
- **证据与清理边界**：M7.2 不改前端，UI 仅既有页面烟测；原型与候选 SQL 不作实现证据；真实数据库测试只操作 `quietseat_test` 唯一标记夹具并按精确归属清理，保留正式视图、触发器、演示数据与另一会话记录，禁止全表/最大 ID/时间范围清理或重置序列。

## 待决策事项

用户已批准 M7.2 实施计划三项限定修订并确认原决策，无新增待决事项：1）三个统计 GET API 均要求 `from`/`to` 必填，默认范围由 M7.3 页面提供；2）Q7 仅作为 `database/examples/statistics.sql` 与课程验证，不新增 HTTP 字段；3）不修改 M7.1 四个正式视图、不提前实现 M7.3 页面、不新增依赖、不修改 Harness 或 Hooks；4）S2 预期修正为未完成分钟/学习日/完成场次为 0、`no_show_count=1`、`sessions=[]` 且对应日期 `days[].no_show_count=1`，禁止为迎合错误预期修改视图或业务口径；5）dashboard 同请求附 heatmap 同连接同快照同 T，独立 heatmap 请求不承诺跨请求并发一致，并发验证须真实独立连接与屏障并保留时序/连接/对账依据；6）在演示规模记录 Q2/Q4/Q5 `EXPLAIN (ANALYZE, BUFFERS)` 性能基线，本轮不新增或强制索引。实施授权仅限 `127.0.0.1:5432/quietseat_test` 的统计 SQL/执行计划/真实数据库验证、唯一标记临时夹具与精确清理、受控时钟与真实多连接快照并发、既有完整回归与新增统计测试、临时回环 uvicorn/Vite 与 ego-browser 既有页面烟测、使用 M7.1 稳定摘要核对对象/数据及另一会话记录保留；禁止修改演示数据、清库、`TRUNCATE`、重置序列、全库过期扫描、访问其他数据库、修改系统时间、未经批准 DDL、持久化凭据、提交推送或进入 M7.3。

---

## 基线与依赖

分支 `feat/m7.2-statistics-api` 由已同步 `develop` 的 `f36bc30704f842240270d89fa2336c0445f525af` 经 `task.py create` 创建；M7.1 已验收、推送、集成、发布并归档，G09 已归档，当前无其他活动任务。M7.1 实际交付 `database/04_views.sql`、`database/tests/views.sql`、`database/tests/views_digest.sql` 与 `database/README.md`；四个视图粒度/字段与参考 `Statistics.sql` 依赖一致，`quietseat_test` 基线为九表演示数据（users=302、study_rooms=5、seats=216、reservations=10000、violations=800、audit_logs=0、sessions=0）加 4 个正式统计视图与 10 个正式触发器。归档回归基线为后端 118 项、前端 28 套件 134 项；纳入统计测试后实际数量以当次实测为准；不新增依赖或锁文件。依据：M7 交接包全部重要材料（README/Visual/Contract/Statistics/Acceptance/A16/原型走查）、M7.1 交付与测试、`docs/requirements.md` R01–R10、`docs/acceptance.md` A16、`docs/design.md`、`docs/risk-guidance.md`、`database/04_views.sql` 与现有后端 API/事务/测试代码；技能路由沿用 writing-plans、tdd/test-driven-development、systematic-debugging、ego-browser、code-review。

## 文件与权限

本轮仅填写 `docs/tasks/active/M7.2/plan.md` 并运行计划校验/摘要，停在 PLAN_REVIEW；不修改业务源码、数据库、测试、文档或 Harness/Hooks，不连接数据库、不执行 DDL、不安装依赖、不启动服务、不提交或推送。获批实施后允许新增/修改：`database/examples/statistics.sql`（新增只读统计 SQL 示例）、`backend/app/api/statistics.py`、`backend/app/services/statistics.py`、`backend/app/repositories/statistics.py`、`backend/tests/test_statistics.py`、`backend/app/main.py`（仅注册统计路由与统计错误处理）、`docs/design.md`、`database/README.md`、`README.md` 与任务材料/证据；不修改 `database/04_views.sql`、`01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`06_triggers.sql`、`database/tests/views.sql`、`views_digest.sql` 的业务语义，不修改既有后端业务/认证/管理接口、前端、scripts、AGENTS、Harness、Hooks、历史封存材料、依赖或 Git 配置。实施阶段数据库操作严格限定 `127.0.0.1:5432/quietseat_test`：只读统计查询与示例 SQL 对账、唯一标记临时夹具写入与按精确归属清理、现有回归；临时回环 uvicorn/Vite 仅用于既有页面烟测并在结束后停止；不得新建/重建/删除数据库、清库、`TRUNCATE`、重置序列、修改演示数据、全库过期扫描或访问其他数据库；凭据仅通过临时运行环境使用且不进入仓库、日志、截图、执行记录或证据。

## 顺序步骤

1. 复核 M7 交接包、M7.1 四视图/测试与现有鉴权、事务、错误处理和测试模式，冻结三接口字段、Q1–Q7 口径、参数校验与性能边界。
2. 先编写 `backend/tests/test_statistics.py` 失败反例：A16、日期补零、S02/S03 边界、零分母、权限/参数 422/404、只读快照并发与错误候选。
3. 在授权 `quietseat_test` 用唯一标记夹具确认初始测试失败可复现，记录基础明细、独立手算预期与失败输出，期望不取自被测视图或接口。
4. 编写 `database/examples/statistics.sql`：只读单快照事务内实现 Q1–Q7，覆盖补零、小时交集、热门座位 `dense_rank`、期间未预约与全历史从未预约，参数仅作 psql 示例。
5. 实现 `backend/app/repositories/statistics.py`：参数化 SQL 复用四个视图，单 T/只读快照同连接完成 Q1–Q6，规范化时间/整数/比例并按本人过滤学生数据。
6. 实现 `backend/app/services/statistics.py`：严格日期/跨度/未来/房间校验、单次 `as_of`、响应装配、`StatisticsError` 422/404 与不泄露内部异常。
7. 新增 `backend/app/api/statistics.py` 并在 `main.py` 注册三条 GET 路由/错误处理：鉴权先于资源检查、拒绝未知/重复/越权参数、支持 dashboard `include_heatmap`。
8. 完成 `backend/tests/test_statistics.py` 并通过：SQL 示例与 API 在同一 A16 夹具对账，S2 按 `no_show_count=1` 与对应日期核对，补齐 S02/S03/S04、真实独立连接屏障快照、错误候选与精确清理/稳定摘要断言。
9. 同步 `docs/design.md`、`database/README.md`、`README.md` 的接口、口径、只读示例与 M7.3 排除项；静态复核差异、无敏感信息与依赖变化，并准备 Q2/Q4/Q5 演示规模 `EXPLAIN (ANALYZE, BUFFERS)` 采集清单。

## 验收矩阵

| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 三个只读 GET 路由字段与契约一致；`from/to` 必填成对、跨度 1–31、逆序/未来/非法日期/未知重复/越权参数/room_id=0 返回 422；匿名/过期/停用 401、学生管理端与管理员个人端 403、受限学生可读本人、合法不存在房间 404；错误体仅 `{code,message}` | api、regression、人工复核 |
| AC02 | A16 固定夹具在 SQL 示例与 API 间逐项一致：当前 1/2 与 0.5、签到 2/3 与 0.6666666666666666、预约 3、完成 90 分钟、热门 A01=2/A02=1、未预约空、S1 学习 1 天/1 场/90 分钟；S2 预期 `study_minutes=0`、`study_days=0`、`completed_count=0`、`no_show_count=1`、`sessions=[]` 且对应日期 `days[].no_show_count=1`；7 天范围缺日补零、周三 09/10/11/14/15 点 30/60/60/60/60、其余 163 格 0、总计 270 座分钟；明确仅 SQL/API 层不宣称 M7.3 页面通过 | db、api、人工复核 |
| AC03 | S02/S03 边界与区间通过：开门计入/关门排除、缺计划/停用/维修/重叠闭馆不重复扣减、提前签到与结束释放、截止前 1 秒不计/恰好截止计入/逾期 BOOKED 入分母不入 no_show；09:30–11:00 仅进 09/10 桶且逐桶守恒；跨月跨年闰日与 31 天上界正确、同名座号跨房区分、并列第 5 稳定截断、仅取消/空区间返回零与 null，Q6 与 Q7 在仅取消样本有差异 | db、api、人工复核 |
| AC04 | 统计连接在首条业务查询前设置 REPEATABLE READ READ ONLY，首次实际读取建立快照；同请求共用一个连接与一个 `as_of` T；dashboard `include_heatmap=true` 的 current/summary/days/top_seats/unused_seats 与 heatmap 同连接同快照同 T，独立 heatmap 请求拥有自己的快照且不承诺跨请求并发一致；并发验证用真实独立连接与同步屏障按“首次读取建立快照→另一连接取消/签到并提交→当前请求继续读取仍全旧且内部一致→后续请求读最新状态”时序执行并保留连接/时序/对账依据；GET 不写库、不触发过期结算、不产生审计/会话副作用 | db、api、regression、人工复核 |
| AC05 | 学生接口在 SQL 层按会话 `user_id` 过滤，仅返回本人已完成明细；管理员接口不返回学生身份、自由文本、密码/令牌或 `sessions` 表数据；敏感字段扫描通过，参数化 SQL 无用户输入拼接，异常响应不含 SQL 或堆栈 | api、static、db、人工复核 |
| AC06 | 独立反例与自证防护：A16/S02/S03/S04 测试先失败后通过；至少一类错误候选能证明断言捕获关联放大、取消计入、按计划时长误算完成分钟、重复取时点或空分母等语义错误；夹具仅在授权 `quietseat_test` 使用唯一标记并精确归属清理，保留另一会话合法记录与既有审计，数据库对象/九表稳定摘要不变、演示数据未改 | db、regression、人工复核 |
| AC07 | `database/examples/statistics.sql` 可运行且只读，覆盖 Q1–Q7（含日期补零、小时交集、热门座位 dense_rank、期间未预约、全历史从未预约），与 API A16 对账一致；`docs/design.md`、`database/README.md`、`README.md` 同步接口、口径、只读示例、M7.3 边界与验证命令 | static、db、人工复核 |
| AC08 | Harness `static`、`build`、`regression` 通过；后端既有 118 项与新增统计测试全部通过，前端 28 套件 134 项、类型检查、生产构建无回归；无新增依赖或锁文件变化；M7.2 不改前端，ui 仅真实浏览器既有学生/管理页面桌面与移动烟测并保存 PNG，不冒充 M7.3 页面 | build、regression、static、ui、人工复核 |
| AC09 | 性能与范围边界：31 天窗口、日期/房间谓词与数据库端聚合/补零，无按天 N+1、无 Python 全量装载预约；在现有演示数据规模对 Q2 趋势聚合、Q4 热力图、Q5 热门座位记录代表性 `EXPLAIN (ANALYZE, BUFFERS)`，核对扫描/中间行数、主要执行节点、Buffers、请求内查询次数与耗时，识别重复扫描与关联放大且不以最快单次作结论；本轮不新增索引、不强制使用索引，优化留待 M8；不修改四视图/表/触发器/前端/Harness/Hooks/历史证据，不实现 M7.3 页面或新增 Q7 HTTP 字段 | db、static、regression、人工复核 |

## 停止条件

本任务必测项为 api、build、db、regression、static、ui。本轮只填写计划并运行 `python scripts/task.py plan M7.2` 与 `python scripts/task.py summary M7.2`，随后停在 PLAN_REVIEW 等待 Codex 独立复核与用户批准；未获明确批准前不得 start、实施、连接数据库、执行 DDL、启动服务、安装依赖、提交或推送，不进入 M7.3。获批后按批准顺序逐项执行，先验证失败反例再最小实现；testing 开轮后由 run 采集 static/build/regression，数据库日志、既有 API 请求记录与真实 UI 截图先存原始目录再经 collect 导入 manual/，禁止覆盖自动清单；之后按 preflight → verify → review 保存分轮证据并停在 ACCEPTANCE 等待独立复核，不得自行 accept、commit、push、merge 或进入下一项。若出现指标口径无法与独立手算一致、权限/隐私泄漏、快照并发不一致、错误候选无法被捕获、夹具清理越界、数据库基线或历史证据污染、性能不可接受、需要修改未授权文件/依赖/数据库对象或真实接口/浏览器证据不可复现，立即保留现场并 fail 或 block，不放宽断言、不用原型截图或模拟响应冒充实测，不自行扩大授权或范围。
