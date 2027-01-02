# 系统设计与接口约定

已实现的 API 为 GET /api/health、认证接口 POST /api/auth/login、POST /api/auth/logout、GET /api/auth/me，房间只读接口 GET /api/rooms、GET /api/rooms/{id}、GET /api/rooms/{id}/schedule、GET /api/rooms/{id}/seats、GET /api/rooms/{id}/availability，预约接口 POST /api/reservations、GET /api/reservations、GET /api/reservations/{id}、POST /api/reservations/{id}/cancel、POST /api/reservations/{id}/check-in、POST /api/reservations/{id}/check-out，M6.1 管理端 `/api/admin/*` 后端接口（详见管理端接口与并发控制），以及 M6.2 管理员只读审计查询 GET /api/admin/audit-logs 与 GET /api/admin/violations（详见审计触发器与可信边界）。管理端界面与审计查询已由 M6.2/M6.3 实现；M7.1 已提供统计数据库视图，M7.2 已提供只读统计 SQL 示例与 `/api/me/statistics`、`/api/admin/dashboard`、`/api/admin/heatmap` 接口，M7.3 已交付学生学习足迹与管理员运营分析页面及前端统一请求/响应守卫，三项均已验收、集成并归档。

## 数据流

Vue 页面 → 相对路径 /api → FastAPI 路由 → 业务服务 → Psycopg 参数化 SQL → PostgreSQL。M0 仅验证 HTTP 层。后续按功能创建 app/api、services、repositories、schemas，不提前创建空模块。

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : owns
    USERS ||--o{ RESERVATIONS : books
    USERS o|--o{ AUDIT_LOGS : operates
    STUDY_ROOMS ||--o{ SEATS : contains
    STUDY_ROOMS ||--o{ ROOM_SCHEDULES : opens
    STUDY_ROOMS ||--o{ ROOM_CLOSURES : closes
    SEATS ||--o{ RESERVATIONS : receives
    RESERVATIONS ||--o| VIOLATIONS : generates
```

## 接口契约

以下路径统一加 /api，时间使用带偏移量的 ISO 8601。列表支持 page、page_size，响应含 items、total。写操作从会话取得身份，验证权限与请求来源。Cookie 采用 HttpOnly 和 SameSite，HTTPS 部署启用 Secure。会话失效后需重新登录。

| 方法与路径 | 输入与结果 |
|---|---|
| POST /auth/login、POST /auth/logout、GET /auth/me | 账号密码换会话、注销、获取 id 和 role |
| GET /rooms、GET /rooms/{id}、GET /rooms/{id}/schedule | 起止时间、设施筛选，返回空间资料、开放信息和可用数量 |
| GET /rooms/{id}/seats、GET /rooms/{id}/availability | start_time、end_time，返回座位布局和可用状态或数量，隐藏其他学生身份 |
| POST /reservations | seat_id、start_time、end_time，成功 201，返回 id 和 BOOKED |
| GET /reservations、GET /reservations/{id} | 当前学生列表与详情 |
| POST /reservations/{id}/cancel、check-in、check-out | 对指定记录执行动作并返回新状态 |
| GET /me/statistics、GET /me/violations | 个人学习日历、累计分钟与违约历史 |
| POST /admin/rooms、PATCH /admin/rooms/{id}、PATCH /admin/seats/{id} | 新建房间、更改开放计划和设施维护状态 |
| GET /admin/users、PATCH /admin/users&#47;{id} | 用户查询、限制与解除，操作写明原因 |
| GET /admin/reservations、POST /admin/reservations/{id}/cancel | 按日期、空间、状态查询和管理取消 |
| GET /admin/dashboard、/admin/heatmap、/admin/audit-logs、/admin/violations | 管理统计和记录 |

错误体包含 code、message。401 未登录，403 权限不足，404 资源不可见，409 预约冲突或非法状态，422 参数不符合规则。不得返回原始 SQL 异常。

## 认证与会话

展开上方认证契约的已实现细节：

- POST /api/auth/login 接收 username 与 password 的 JSON，按 scrypt$N$r$p$salt$hash 格式校验 M2.1 哈希，参数限定 N=16384、r=8、p=1、16 字节盐与 32 字节摘要；成功返回 id、username、real_name、role 并设置 quietseat_session Cookie。未知账号、错误口令与停用账号统一 401（INVALID_CREDENTIALS）且不创建会话。
- GET /api/auth/me 依据 Cookie 会话返回当前用户 id、username、real_name、role；无 Cookie、伪造令牌、过期会话与登出后复用的旧令牌均返回 401（UNAUTHENTICATED）。
- POST /api/auth/logout 删除当前会话摘要记录并清除 Cookie，无会话时也安全返回。
- 会话令牌使用 secrets 随机生成，sessions 只保存其 SHA-256 摘要，有效期 12 小时，过期或用户停用视为未登录；Cookie 为 HttpOnly、SameSite=Lax、Path=/，仅 HTTPS 部署加 Secure。
- 提供管理员角色校验依赖，学生访问管理员受保护范围返回 403（FORBIDDEN），管理员通过；错误体统一为 code 与 message，不返回原始 SQL 异常、密码摘要或会话令牌。

## 数据库连接与事务边界

后端通过 app/database.py 读取项目根目录 .env 的 DATABASE_URL 与 TEST_DATABASE_URL，进程环境变量优先。测试连接只接受 TEST_DATABASE_URL 且必须指向回环 127.0.0.1 或 ::1 的 quietseat_test，不回退 DATABASE_URL，并拒绝 service、多主机、非回环 hostaddr 与附加查询参数改写目标；应用连接拒绝指向 quietseat_test。缺失或不合规配置在建立连接前明确报错，报错与日志不包含口令。连接建立后还会核对实际数据库名与服务器地址。

服务层通过 transaction() 上下文控制事务：正常退出提交，异常回滚并原样抛出异常，finally 关闭连接；模块导入与健康检查不建立数据库连接。数据访问层接收连接执行参数化 SQL，不自行提交。

## 房间与可用座位

database/05_functions.sql 定义 STABLE SQL 函数 get_available_seats(p_room_id bigint, p_start_time timestamptz, p_end_time timestamptz)，由 init.sql 在 02_constraints.sql 后引入。函数返回 seat_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet 并按 seat_number 排序；仅当起止时间有效、换算 Asia/Shanghai 后属同一本地日期、完整落在对应 ISO 星期开放区间、房间启用且无闭馆重叠时，返回房间内 ACTIVE 且不与 BOOKED、CHECKED_IN 预约左闭右开区间重叠的座位。无效、跨日、未开放、闭馆与停用房间返回空集，相邻时段自然释放。

房间只读接口均要求已登录会话，未登录返回 401；房间不存在或停用返回 404，时间参数缺少、不成对、非带偏移 ISO 8601 或起点不早于终点返回 422，错误体为 code 与 message。时间参数 start_time、end_time 与设施筛选 has_power、is_window、is_quiet 可组合使用，响应不包含预约人、会话或其他学生身份。

- GET /api/rooms：支持可选成对 start_time、end_time 与设施筛选，以及 page、page_size，返回 items 与 total；每项含房间资料、周开放计划与 available_count，未提供时间时 available_count 为空。
- GET /api/rooms/{id}：返回房间详情、layout_config、周开放计划与可选时间下的 available_count。
- GET /api/rooms/{id}/schedule：返回 room_id、items 与 total，每项含 weekday、open_time、close_time。
- GET /api/rooms/{id}/seats：要求 start_time、end_time 与可选设施筛选，按 position_y、position_x、seat_number 返回座位布局字段、status、available 布尔值、total 与 available_count；维修与停用座位在无筛选时保留展示但不可选，设施筛选只列出匹配座位。
- GET /api/rooms/{id}/availability：返回与 get_available_seats 及相同设施筛选口径一致的 available_count，与列表和布局接口在同一时间与筛选下数量一致。

## 预约事务

1. 先处理目标范围过期记录。创建事务按用户、房间、座位的固定次序锁定，用户行排他锁串行计算日额度，房间和座位共享锁与维护更新互斥。
2. 重新检查 R01 至 R06 后写入。排斥约束异常回滚后按约束名映射 SEAT_TIME_CONFLICT 或 USER_TIME_CONFLICT，返回 409。只在提交成功后返回 201。
3. 签到、取消、超时使用带状态和时间条件的 UPDATE … RETURNING。超时更新、违约写入和限制更新必须同事务。定时扫描与按需处理共用逻辑。
4. 审计只允许业务字段，用事务内操作人上下文区分学生、管理员与后台任务。不得写登录密钥或会话令牌。

已实现的服务层约定：app/services/reservations.py 提供 create_reservation、list_reservations、get_reservation、cancel_reservation、check_in_reservation 与 finish_reservation，接收可注入当前时间并按 Asia/Shanghai 计算日期；数据访问位于 app/repositories/reservations.py，全部经 transaction() 事务边界。创建按用户 FOR UPDATE、房间 FOR SHARE、座位 FOR SHARE 的固定顺序加锁并重检 R01～R06；R05 当日额度按 BOOKED、CHECKED_IN 预约时长与 COMPLETED 实际时长累计且不超过 480 分钟。规则不符返回 422 INVALID_RESERVATION，停用或受限返回 403 ACCOUNT_DISABLED 或 ACCOUNT_RESTRICTED，冲突与额度返回 409 SEAT_TIME_CONFLICT、USER_TIME_CONFLICT 或 DAILY_QUOTA_EXCEEDED。取消仅限本人 BOOKED 且当前早于开始时间；签到窗口为开始前 10 分钟至开始后 15 分钟含左不含右；提前结束限已签到且当前不早于开始不晚于计划结束。重复签到、取消或结束返回当前记录且不改变终态与首次时间戳，跨状态动作返回 409 RESERVATION_STATE_CONFLICT；他人预约统一返回 404 NOT_FOUND。预约 HTTP 路由由 M4.2 提供，到期结算与限制触发由 M4.3 提供，终态回退触发器由 M4.4 提供。

## 预约接口

预约接口均要求已登录会话，操作人取自当前用户，未登录返回 401；请求体禁止额外字段，客户端不能传入用户标识或服务端时间。服务端当前时间由可覆盖依赖提供，默认取真实 UTC 时间，测试与回环证据可覆盖。

- POST /api/reservations 接收 seat_id、start_time、end_time（带偏移 ISO 8601），成功返回 201 与预约表示：id、seat_id、start_time、end_time、status、check_in_time、check_out_time、cancelled_at、cancel_reason、created_at、updated_at，不返回 user_id 等内部字段；规则错误 422 INVALID_RESERVATION，停用或受限 403 ACCOUNT_DISABLED 或 ACCOUNT_RESTRICTED，座位冲突、用户冲突与额度 409 SEAT_TIME_CONFLICT、USER_TIME_CONFLICT、DAILY_QUOTA_EXCEEDED。
- GET /api/reservations 支持 page、page_size，默认第 1 页每页 20 条且上限 100，返回 items 与 total，仅含当前用户记录并按开始时间倒序；GET /api/reservations/{id} 仅本人可见，他人或不存在统一返回 404 NOT_FOUND。
- POST /api/reservations/{id}/cancel、check-in、check-out 复用 M4.1 条件更新服务，成功返回 200 与更新后的预约表示；同一动作重复调用返回 200 当前记录且不改变终态与首次时间戳，跨状态动作返回 409 RESERVATION_STATE_CONFLICT，他人记录返回 404；管理取消由 M6.1 管理端接口提供，到期结算与限制触发由 M4.3 提供。

## 管理端接口与并发控制

M6.1 新增 backend/app/api/admin.py、services/admin.py 与 repositories/admin.py，挂载在 `/api/admin` 下。全部路由要求有效管理员会话：匿名、过期、停用返回 401，学生与受限学生返回 403，鉴权先于对象存在性检查；请求模型禁止额外字段，拒绝客户端传入 operator_id、role、审计时间与未授权列，JSON 整数与布尔严格区分且不做自动转换：座位坐标为 0–2147483647 的整数、楼层为 smallint 范围、设施仅接受布尔值、闭馆与限制时间仅接受带偏移 ISO 8601 字符串；日期查询无法构造合法区间（如超过 Python 可表示上界）统一返回 422 VALIDATION_ERROR；所有写请求要求非空白 reason（1–200 字），管理写方法核对同源 Origin，沿用 HttpOnly、SameSite=Lax 会话 Cookie。统一 AdminError 响应保留 `{code,message}`，管理错误额外返回白名单字段 `conflict_count`、`conflicts`、`current`、`existing_id`、`field`；学生既有错误体与状态码保持不变。

- 房间：GET `/api/admin/rooms` 与房间详情支持包含停用房间的 q、status 查询及 `{items,total,page,page_size}` 分页；创建 `POST /api/admin/rooms` 在单事务内创建固定 DISABLED 房间、真实坐标初始座位与最多七条周计划，不接受客户端 status/layout_config，不生成默认规则布局，重复位置/座号/坐标/星期整笔回滚；PATCH 房间允许 name、building、floor、description、status 并使用 expected 对照锁内旧值；停用整间房检查全部 BOOKED/CHECKED_IN 预约。
- 座位：PATCH `/api/admin/seats/{id}` 允许 status、has_power、is_window、is_quiet 与对应 expected；先读 room_id，锁房间 FOR UPDATE 后锁座位 FOR UPDATE 并复核归属；座位停用/维修（ACTIVE→非 ACTIVE）检查该座全部有效预约，冲突返回 409 ACTIVE_RESERVATION_CONFLICT；恢复为 ACTIVE 不因有效预约误拒且保留既有记录；房间/座位均无 updated_at，逐字段比较旧值，无变化不写库。
- 周计划与闭馆：`PUT /api/admin/rooms/{id}/schedules/{weekday}` 接收 expected 原时段或 null 与 schedule 新时段或 null；按上海 isoweekday 检查全部受影响日期的有效预约，包含未来其他周同星期预约，起止恰好落在边界可接受，不同星期、其他房间与相邻边界不受影响。`GET/POST /api/admin/rooms/{id}/closures` 支持日期范围分页与临时闭馆创建；闭馆冲突按新闭馆与已有闭馆并集与有效预约相交判断，完全相同起止返回 409 DUPLICATE_RESOURCE 与 existing_id，不同合法请求允许分别成功。
- 学生限制：GET `/api/admin/users` 仅返回 STUDENT 的 id、username、real_name、status、restricted_until、updated_at；PATCH 学生单项路径仅允许 restricted_until（必须晚于取得用户行锁后的当前时间或为 null）、expected_updated_at 与 reason，目标管理员或不存在统一 404，禁止修改角色/密码/状态；限制与解除不删除预约、违约或既有违约事件，重复过期扫描不重新处罚旧违约。
- 预约与取消：GET `/api/admin/reservations` 支持 date（上海日区间相交）、room_id、seat_id、status、user_id、q 与稳定分页，行与总数在只读稳定快照读取；`POST /api/admin/reservations/{id}/cancel` 要求 reason 与 expected_status=BOOKED，取得目标预约行锁后重新取得服务端当前时间，仅 BOOKED 且早于开始后 15 分钟可取消，写入 cancel_reason 与 cancelled_at；CHECKED_IN、COMPLETED、NO_SHOW 与已超过截止的 BOOKED 返回 409 RESERVATION_STATE_CONFLICT（超期提示待结算且不触发全库扫描）；已 CANCELLED 重复请求返回原记录，不覆盖首次原因与时间。
- 并发协议与时间边界：学生创建继续按用户 FOR UPDATE → 房间 FOR SHARE → 座位 FOR SHARE → 重查后插入；管理维护统一锁房间 FOR UPDATE（座位写再按 id 升序锁座位并复核归属），随后用新语句重读有效预约；管理取消只锁目标预约行，限制/解除只锁目标用户行，任何路径不反向申请学生锁或房间锁。READ COMMITTED 下等待结束后由新语句重新读取状态与业务时间；管理取消等待期间跨过签到截止、学生签到或预约进入终态时按锁后时间/状态重判，用户限制等待期间时间到期或行被更新时按锁后时间与 expected_updated_at 重判。管理写在同一连接同一事务内通过 repositories/admin.py 的 set_write_context 设置事务局部 `quietseat.operator_id` 与 `quietseat.audit_reason`，M6.2 起该函数委托共享仓储助手同时设置 `quietseat.actor_role=ADMIN`，由审计触发器校验与写入 audit_logs；M6.1 阶段不创建审计触发器、不写 audit_logs。错误码沿用 401 UNAUTHENTICATED、403 FORBIDDEN、404 NOT_FOUND、422 VALIDATION_ERROR，并区分 409 ACTIVE_RESERVATION_CONFLICT、STALE_WRITE、DUPLICATE_RESOURCE 与 RESERVATION_STATE_CONFLICT；冲突明细最多返回 10 条并给出完整 conflict_count。管理界面、审计查询与统计分别留待 M6.3、M6.2 与 M7。

## 过期结算与学习时长

database/05_functions.sql 提供 calculate_study_minutes 与 process_expired_reservations。calculate_study_minutes 对空值返回 0，其余按签到与计划开始较晚者至签退与计划结束较早者的区间向下取整分钟并最小为 0；R05 已完成分钟与后续统计共用该函数。

process_expired_reservations(p_now, p_user_id DEFAULT NULL) 返回 no_show_count、completed_count、restricted_count：BOOKED 预约在开始后 15 分钟截止时刻仍无签到时置 NO_SHOW、updated_at 为 p_now，并写入 created_at 为截止时刻的唯一违约；按违约时间在 (违约时间减 30 天, 违约时间] 内达到第 3 次且 restricted_until 为空或不晚于该违约时间时设置 restricted_until 为违约时间加 7 天；CHECKED_IN 预约到计划结束时间结算为 COMPLETED 且 check_out_time 为计划结束时间。函数在调用方事务内执行，重复扫描幂等。p_user_id 为空时处理全部用户，用于周期任务；提供时只处理该用户，用于创建预约前的按需处理。应用层默认不启动周期任务，仅当 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 为正整数时随生命周期周期调用，避免对演示或测试库按真实时间自动改写数据。A12 的管理员限制与解除由 M6.1 管理端接口提供；原因与前后值审计由 M6.2 审计触发器在同一事务记录。

## 统计视图与数据基础（M7.1）

database/04_views.sql 定义四个只读普通视图，由 init.sql 在 05_functions.sql 之后、06_triggers.sql 之前加载（01→02→05→04→06），不读 sessions、密码摘要、自由文本或审计 JSON，不固化当前时钟、比率或历史容量：

- v_reservation_details：每预约一行，含 reservation_id、user_id、room_id、seat_id、seat_number、计划与实际时间、status、check_in_time、check_out_time、study_date（start_time 按 Asia/Shanghai 的日期）、deadline（start_time 加 15 分钟）、attended（CHECKED_IN 或 COMPLETED）与 study_minutes（仅 COMPLETED 调用 calculate_study_minutes，其余 0）；内部事实源，不直接对外返回。
- v_room_capacity：每空间一行，LEFT JOIN 保留空房且计数全 0；统计当前 ACTIVE、MAINTENANCE、DISABLED 座位数，不叠加周计划、闭馆、预约或历史容量。
- v_user_study_stats：每学生每上海日一行，稀疏聚合非取消预约数、完成/违约场次与完成分钟；仅取消日保留计数/分钟为 0 的行，无预约日缺行，补零由 M7.2 查询负责。
- v_daily_room_stats：每空间每上海日一行，稀疏聚合非取消预约数、取消数、完成/违约场次与完成分钟；仅取消日保留行，无预约日缺行，不存签到率、上座率或容量。

A16 四条固定明细可推导当前上座 1/2、签到 2/3、完成 90 分钟与预约覆盖 270 座分钟，属于下游可推导性验证；M7.2 已在 SQL/API 层按固定夹具对账，M7.3 round-03 已完成页面与完整 A16 SQL/API/UI 三方及 168 格逐坐标对账，详见 [M7 阶段验收材料](milestones/M7.md) 与归档 round-03 报告。

## 统计 SQL 与只读 API（M7.2）

database/examples/statistics.sql 提供 Q1–Q7 只读参数化示例（`d1/d2/rid/uid/at`，`rid=0` 仅示例内部表示全部），单事务 `REPEATABLE READ READ ONLY` 执行；应用使用 Psycopg 绑定参数，不直接执行 psql 变量文件，Q7 全历史从未预约只在示例 SQL 与测试中交付，不新增 HTTP 字段。

- `GET /api/me/statistics`（STUDENT 本人）：必填 `from/to`；返回 `meta`（from、to、timezone、as_of、room_id=null）、`summary{study_minutes,study_days,completed_count,no_show_count}`、按日补零的 `days[{day,study_minutes,completed_count,no_show_count}]` 与仅本人 `COMPLETED` 的 `sessions[{reservation_id,day,room_id,room_name,seat_number,start_time,end_time,study_minutes}]`；`study_days` 只计学习分钟大于 0 的天，0 分钟完成计完成场次，S2 的一条 NO_SHOW 计 `no_show_count=1` 且 `sessions=[]`。
- `GET /api/admin/dashboard`（ADMIN）：必填 `from/to`，可选正整数 `room_id` 与 `include_heatmap=true`；返回 `meta`、`current{occupied,capacity,occupancy_rate}`、`summary{reservations_count,study_minutes,no_show_count,signed,eligible,attendance_rate}`、零填充 `days`、`top_seats` 与 `unused_seats`，启用 `include_heatmap` 时在同一快照附 `heatmap`。
- `GET /api/admin/heatmap`（ADMIN）：必填 `from/to` 与可选 `room_id`；返回 `meta` 与 `heatmap{unit:"seat_minutes",cells:[{weekday,hour,seat_minutes}]}` 168 格，与 dashboard 复用同一仓储查询，但独立 HTTP 请求拥有自己的快照，不承诺与先前 dashboard 在并发写入下完全一致。

所有接口只读 GET，沿用会话 Cookie、`{code,message}` 错误体与既有认证：匿名/失效/停用 401，角色越权 403，学生不能在 SQL 之外读取他人数据，管理员响应不返回学生身份、密码、会话或审计 JSON；`from/to` 必须为合法 `YYYY-MM-DD` 成对日期、区间 1–31 天、不倒序且上界不晚于采样时点 T 的上海今天；未知/重复/越权查询参数、`user_id`、`as_of`、`room_id=0`、非法布尔均返回 422，合法但不存在的空间返回 404。`room_id` 在转入整数前校验 `1–9223372036854775807` 范围内的纯数字与 19 位长度上限，最大值接受后按资源存在性返回 404，最大值加一、20 位或超长数字串及非数字均在任何统计仓储调用前返回 422 `VALIDATION_ERROR`。服务端每次请求只采样一个带时区 T，鉴权使用独立连接后，统计服务在首条业务查询前设置 `REPEATABLE READ READ ONLY` 并在同一连接读取当前、趋势、排行、未预约与可选热力图；同请求指标不混时点，dashboard 附带的 heatmap 与当前/汇总/日期/排行/未预约同连接同快照同 T；独立 heatmap 请求不与其他请求共享快照。服务层在返回响应前以内存轻量校验检查 current occupied/capacity 非负且 occupied 不超 capacity、signed/eligible 非负且 signed 不超 eligible、days 完整覆盖区间且无重复有序、heatmap 168 个唯一合法坐标和非负整数分钟、个人完成明细与逐日/汇总分钟和场次一致、汇总与逐日计数一致及零分母为 `null`；内部数据不一致时返回 500 `STATISTICS_INCONSISTENT` 与脱敏消息“统计数据不一致，请稍后重试”，不强制修正、不静默补零，也不额外查询数据库。Q1 使用当前启用容量叠加周计划与闭馆及 CHECKED_IN 实际占用，不把 `get_available_seats` 当分母；Q2 分开聚合日统计与签到分母后按日连接，跨日/跨房先汇总分子分母再相除；Q4 用半开小时交集累加 168 格座分钟；Q5 使用 `dense_rank` 并按稳定键截断前 5 行；Q6 包含停用/维修座位且排除取消。比例在分母为 0 时返回 `null`，分子 0 且分母正时为 0，缺日补零；`meta` 使用 `Asia/Shanghai` 与带偏移 ISO 时间点，计数与分钟为整数。

## 状态机与更新时间触发器

database/06_triggers.sql 在数据库层守卫预约状态机：reservations_state_guard 只允许 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED 以及非终态同状态更新；COMPLETED、CANCELLED、NO_SHOW 终态行拒绝任何 UPDATE，非法转换与终态回退抛出 check_violation 且不改变原行。reservations_updated_at 与 users_updated_at 触发器在 UPDATE 未显式改变 updated_at 时赋值为 now()，显式指定 updated_at 时保留该值，确保服务注入时钟、过期处理受控时钟与既有测试断言一致。M6.2 的审计触发器在同一文件追加，见下节。

## 审计触发器与可信边界

M6.2 在 database/06_triggers.sql 追加 write_audit_log() 与七个幂等审计触发器（audit_users、audit_study_rooms、audit_seats、audit_room_schedules、audit_room_closures、audit_reservations、audit_violations），统一为 AFTER INSERT OR UPDATE OR DELETE FOR EACH ROW。sessions 与 audit_logs 不设审计触发器；登录、登出与权限校验不写审计。审计只按显式白名单用 jsonb_build_object 构造 old_data/new_data，不使用整行转写或黑名单扣减：users 仅记录 UPDATE 的 restricted_until；study_rooms 记录 name、building、floor、description、status（不含 layout_config、image_url）；seats、room_schedules、room_closures、reservations、violations 按白名单字段记录。UPDATE 仅保存实际变化的允许字段，白名单字段全部未变化（包括仅 updated_at 由触发器更新）不写审计；INSERT 保存完整白名单 new_data 与空 old_data，DELETE 保存完整白名单 old_data 与空 new_data。room_schedules 的 record_id 为 `room_id:weekday` 组合文本，其余表为 id 文本。审计插入与业务写入处于同一事务，审计失败或业务后抛错时共同回滚。

事务上下文由后端服务层在各自 database.transaction 内通过 set_config(..., true) 绑定 `quietseat.actor_role`、`quietseat.operator_id`、`quietseat.audit_reason`，提交或回滚后自动失效：管理写使用 ADMIN 与管理员用户 id 及用户填写原因；学生创建、取消、签到、提前结束使用 STUDENT 与当前学生 id 及动作原因；系统过期结算与演示数据初始化使用 SYSTEM、空 operator_id 与明确系统原因。write_audit_log() 不只检查角色名称：ADMIN/STUDENT 必须对应真实存在且 users.role 匹配的用户；SYSTEM 必须 operator_id 为空且原因非空；空间维护表与 users 限制更新只允许 ADMIN 或 SYSTEM，违约记录只允许 SYSTEM，学生只能操作 user_id 等于本人的预约；缺失、空白、未知角色、角色不匹配、错误归属均抛出 check_violation 并回滚业务。合法 SYSTEM 操作范围区分为演示数据初始化（基础数据、历史预约、违约、限制与维修座位，使用独立原因“演示数据初始化”，见 database/README.md）、系统过期结算（reservations、violations 与 users 限制更新，固定原因“系统过期结算”）与测试夹具（唯一标记临时数据，事务内或逆依赖清理）；测试夹具与演示初始化不得冒充业务用户上下文。

可信边界与已知局限：audit_logs 不新增角色快照列，GET /api/admin/audit-logs 的 operator_role 由当前 users.role 左连接推导（operator_id 为空视为 SYSTEM）；因此 operator_role 反映查询时的 users.role，若用户角色日后变更，旧审计行的推导角色会随之变化，这是不使用角色快照列的历史局限。应用事务上下文由后端服务层在事务内设置并经数据库触发器校验存在性、角色匹配与业务归属，触发器无法证明设置上下文者的来源；当前审计模型用于发现和约束应用层误用、遗漏与错误归属，不承诺抵抗拥有任意数据库权限（可改写函数、禁用触发器或直接修改审计表）的操作者。reason、description、cancel_reason 等自由文本原样写入与返回：操作原因用于记录业务说明，描述与取消原因属于用户/管理员输入的自由文本，不得写入口令、令牌、会话或无关个人敏感信息；管理查询以 JSON 纯文本字段返回，展示端按纯文本转义渲染，不拼接 HTML、不写入日志或 SQL 文本。

审计基线与测试清理边界：当前 quietseat_test 测试清理后的既有基线为演示数据原样且 audit_logs=0；全新初始化并导入演示数据后的预期基线按生成器实际数量与触发器覆盖离线计算为 11120 条（基础阶段 256：study_rooms 5、seats 216、room_schedules 35，users 为 INSERT 不设审计触发；预约阶段 10864：reservations 10000、violations 800、users 限制更新 60、seats 维修状态 4；operator_id 全部为空、原因“演示数据初始化”），该值属于预期基线而非真实全量导入实测结果，未执行真实全新空库重建。通用测试不得依赖 audit_logs 全表为空：夹具清理只按明确归属的临时业务对象、临时操作者、精确审计主键与唯一标记删除，并验证既有审计行不变、测试增量精确以及另一独立会话合法审计记录完整保留。

管理员只读接口 GET /api/admin/audit-logs 支持 operator_id、table_name（限定被审计表白名单）、record_id、operation（INSERT/UPDATE/DELETE）、from/to（上海时区日期闭区间，from/to 可单边提供；非法日期、from 晚于 to 或 9999-12-31 等无法构造上界返回 422 VALIDATION_ERROR）与 page/page_size（默认 1/20，上限 100）稳定分页，items 与 total 在同一只读 REPEATABLE READ 快照读取，按 created_at DESC、id DESC 排序，每项返回 id、operator_id、operator_role、operation、table_name、record_id、old_data、new_data、reason、created_at。GET /api/admin/violations 只读返回 id、reservation_id、user_id、username、real_name、type、created_at，支持 user_id、reservation_id、from/to 分页筛选与相同安全日期边界。两个接口复用管理员鉴权：匿名、过期、停用 401，学生与受限学生 403，管理员 200；不提供审计或违约写接口，响应不包含 password_hash、token_hash、会话令牌、SQL 异常或堆栈。

## 界面验收基线

产品统一品牌为 QuietSeat · 静座，采用 A+C 融合的校园视觉方向：松绿 #126349、暖白 #F6F7F2、正文 #19382E、陶土 #B55834，卡片白与细边界 #E0E6DF；标题少量使用 Georgia 与宋体回退，正文使用系统无衬线字体栈，编号与数字使用等宽字体栈，以 8px 为间距基准，桌面内容宽度上限 1270px。原生 CSS 设计变量集中在 frontend/src/styles/tokens.css，公共基础与组件样式分层维护；图标与原创插画从原型提取为内联 SVG 组件，不引用外链图片。路由使用 vue-router 4，认证状态使用 Vue 响应式模块，不引入额外 UI 框架。

学生端路由为登录页、学生首页、空间探索页、自习室座位地图页 /rooms/:id、我的预约页 /reservations 与预约详情页 /reservations/:id：登录页桌面为插画与表单双栏、窄屏上下排列，真实账号登录并区分匿名首次访问与会话过期；首页保留校园钟楼首屏、真实日期问候、悬浮式日期时段查询栏与自习室主题卡片，并在存在仍有效预约时展示下一场预约；探索页保留楼宇与自习室搜索、电源/靠窗/安静筛选、真实余座、加载、空结果、错误重试与 URL 查询上下文恢复，房间卡片可进入对应自习室并携带时段、设施与搜索上下文，返回时恢复原页面。桌面使用顶部横向导航与最大 1270px 内容宽度，手机使用底部导航并尊重安全区，导航开放首页、探索空间、我的预约与学习足迹。M7.3 起学生学习足迹路由 `/statistics` 接入真实 `/api/me/statistics`，管理员登录进入 `/admin` 工作台并使用侧栏加工作区，运营分析路由 `/admin/statistics` 接入真实 `/api/admin/dashboard?include_heatmap=true`；两类统计图表均使用现有 Vue 3、CSS Grid/Flex 与内联 SVG 自绘，不引入 ECharts、图标库或其他前端依赖。

座位地图页以完整座位布局接口（不传设施参数）驱动 SVG 平面图，严格按数据库 position_x、position_y、rotation 与 seat_number 计算边界、坐标与桌椅方向，适配不同规模自习室；设施筛选仅根据座位设施列在客户端弱化未匹配座位并保持位置与边界稳定。每次时段或设施查询变化均在同一查询版本内重新获取未按设施裁剪的完整座位数据、本人预约列表与带筛选的 availability，先计算本人有效预约集合再按完整布局计算筛选可选数并与服务端数量对账，可选数量与选座资格统一排除本人预约；本人有效预约与 available=true 存在明确矛盾时按跨接口不一致处理。并发导致不一致时同一版本最多尝试两次（首次请求加一次额外重试），仍不一致则进入明确的错误重试状态，不静默展示矛盾数据；刷新期间禁用座位选择，成功后再校验并保留或清除原选择。状态区分可选、已选、当前不可选、维修、停用、本人预约与不符筛选：维修和停用依据座位 status，当前不可选仅表示 ACTIVE 且 available 为 false 而不推断为他人预约，本人预约仅以只读方式消费当前用户预约列表中与所选房间座位及时间重叠的 BOOKED、CHECKED_IN 记录，不展示任何他人信息。地图支持键盘方向导航、Enter 或空格选择、鼠标与触摸缩放平移及恢复完整视图；确认区在桌面右侧、手机底部导航上方显示实时选座预览和真实“确认预约”入口，提交真实 M4 创建接口，不再只是只读预览。手机端确认区在普通选座与 409 冲突时吸附于底部导航上方且不遮挡内容；窄屏且短视口（最大宽度 820px 且最大高度 700px）下确认区改为地图面板之后的自然流式区域，避免遮挡座位点击与缩放控件；待核对状态收起无实际提交价值的吸附确认栏，仅保留待核对提示与核对预约入口。切换时段清空选择，设施变化仅保留仍有效选择，长时间停留按上海时间与七日窗口校验时段有效性；确认弹窗二次确认后提交，成功按返回 id 定位当前预约；320px 窄屏下时间查询栏日期独占一行、起止时间并排并保持 44px 控件高度，首页首屏文案与插画保持间距不重叠。每页涵盖加载、空数据、错误和重试。查询无时段时余座为空，不得显示为 0；设施未选中时省略参数，搜索基于全库分页结果而非当前分页。

学生预约闭环把业务状态与请求状态分离：业务状态仅由服务端预约记录和当前时间推导待签到、可签到、学习中、待结算与终态等展示与可执行动作，不自行生成终态；客户端时钟预判只作提示，服务端响应与回读为准，因时间边界或状态冲突被拒绝时刷新预约与列表并按服务端最新状态恢复。请求协调器以账号代次和同步写锁保证同一意图只发送一次 POST，实际发送前必须将不含密码、Cookie、令牌等凭据的非敏感待核对意图可靠保存到当前标签页会话存储并回读验证，按账号标识绑定；存储不可用、写入异常或回读失败时阻止创建 POST 并明确提示，不静默退化。响应超时、断网、无法解析或不确定 5xx 时进入待核对，只读回查本人列表并按座位、标准化起止时间与创建前已有 id 排除旧记录，唯一匹配才定位已有预约，不自动重发或伪造成功；浏览器强制刷新后按当前账号恢复意图并只读核对，账号切换或退出清除或忽略原账号意图，已保存但请求未发出的意图查无记录时继续保持待核对。本人预约列表分页校验总数漂移、跨页重复 id 与缺失记录，同一轮最多重读两次，仍不一致时显示读取不完整并允许重试，不完整列表不得用于确认待核对创建。动作回执核对按原操作与最新状态判断：取消确认 CANCELLED，签到确认 CHECKED_IN 或有签到事实支持的 COMPLETED，提前结束确认 COMPLETED；仍为原状态时保持待核对并可继续查询，进入其他状态时说明当前状态与操作未生效，不将读取成功视为写入成功、不自动重发。Store 编排层按操作回执序号仅应用一次写入结果，并以更新时间与终态守卫避免旧回执覆盖较新的真实服务端读取。四类 409 按 code 分流：座位冲突清除选择并锁定地图，在保留日期时段与筛选项的完整刷新后手动重选；用户时间冲突、额度不足与状态冲突分别提示并回读，不误标座位。共享展示索引按房间去重缓存 seat_id 到房间名称、楼宇、楼层、座号与设施等展示字段，冷启动失败或缺失时降级为“座位信息暂不可用 · 预约 #id”，不推导可用性。写成功递增全局数据版本并更新目标记录，首页下一场、探索余座、地图、当前/历史与详情在进入或版本变化时重新读取；写后列表读取失败只重试 GET，写前旧读晚到被版本校验丢弃。我的预约桌面使用横向铺满内容宽度的票卡、主题插画、操作区与独立时间线面板，移动端保持紧凑票卡与底部导航布局；移动端进入待核对状态时收起无实际提交价值的吸附预约确认栏，保留待核对提示与核对预约入口，避免遮挡地图图例、缩放控件与底部导航；再次选座只生成合法查询条件或提示时段失效，不自动创建预约。

## 管理端界面与真实数据口径（M6.3）

M6.3 在 `frontend/src/views/admin/`、`frontend/src/layouts/AdminLayout.vue`、`frontend/src/api/admin.ts` 与 `frontend/src/lib/admin*.ts` 实现管理端，路由为 `/admin`（工作台）、`/admin/rooms`、`/admin/rooms/:id`、`/admin/reservations`、`/admin/users`、`/admin/violations`、`/admin/audit-logs`；旧 `/pending` 仅重定向至 `/admin`，ADMIN 登录后默认进入 `/admin`，学生端路由、角色校验与返回地址安全白名单保持不变。管理端全部读取与写入均走真实 M6.1/M6.2 `/api/admin/*` 接口，不包含原型固定日期、演练时钟、预置身份、内存预约/审计或固定数量；未新增 dashboard、heatmap 或其他后端契约，复杂统计与热力图由 M7.3 另行接入。

- 布局与视觉：复用 M5 tokens（松绿 #126349、暖白 #F6F7F2、深墨 #19382E、陶土 #B55834）、宋体标题/系统无衬线正文/等宽数字、BrandMark、AppIcon、AppDialog、StatePanel、RoomScene、CampusHero 与 8px 间距体系；桌面 220px 侧栏与顶部面包屑，移动端抽屉、自然流式内容与安全区；移动端工作台问候区采用文字列与插画列分离的网格布局（390px 使用 88px 插画、320px 使用 72px 插画），日期眉题在窄屏单行显示，避免长文案与校园钟楼插画重叠；座位地图复用 seatLayout/SeatMap 几何、旋转、键盘与缩放核心，扩展管理员模式使维修、停用及存在有效预约的座位均可被选中并明确标识，不沿用学生端禁止选择不可预约座位的语义，不硬编码示例布局、座号或用户。
- 工作台真实口径：已启用空间为 rooms status=ACTIVE 总数与全部空间总数之比，仅表示启用状态，不代表当前开放或可预约；今日待签到预约为 `/api/admin/reservations?date=上海今日&status=BOOKED` 的 total，可能包含尚未完成过期结算的记录；维修座位通过一致性分页读取全部房间并汇总 `maintenance_count`；受限学生为 `/api/admin/users?restricted=true` 的 total；最近操作为真实 `audit-logs` 前 3 条或空态。每项指标独立加载/错误/重试，单指标失败不伪造 0 且不影响其他指标与列表；全量分页检查重复 id、缺页与 total 漂移，持续不一致显示可恢复错误；下钻与真实筛选能力匹配（维修座位进入完整房间列表按 `maintenance_count` 客户端筛选并标注）。
- 统一错误结构：`api/client.ts` 的 ApiError 保留 `status`、`code`、`message`，白名单解析 `conflict_count`、`conflicts`（reservation_id、seat_number、status、start_time、end_time，最多 10 条）、`current`（允许管理字段旧值）、`existing_id`、`field`；忽略未知键与非法类型，非 JSON 错误回退 `HTTP_<status>`；保留 401 全局未登录处理与学生端已有异常行为。
- 冲突与取消：有效预约冲突按 `conflict_count` 显示总数，超过 10 条时明确“共 N 条，当前仅展示前 10 条”，保留原操作草稿并提供查看相关预约、返回维护页、重新读取与再次确认路径；`GET /api/admin/reservations` 的 `q` 仅检索学生姓名/学号，不用于预约编号精确查找，核对目标预约使用现有筛选与必要分页；管理取消仅 BOOKED 且由服务端按截止规则判定，已签到/终态只读说明，取消后重新确认原维护，若期间其他学生重新抢座则服务端再次拒绝；不自动执行维护或批量取消。
- 回执未知与意图恢复：新建空间、临时闭馆、管理取消、座位/房间状态、七日计划与学生限制写入前将最小非敏感操作意图（版本 2、唯一意图标识、账号 id、操作类型、目标 id/旧值与目标值/必要时间，绝不保存凭据、姓名、完整原因或敏感响应）按账号 id 存入 sessionStorage 并回读校验；写入前先按该操作范围读取已有审计记录，记录最大审计编号与服务器时间作为基线，排除此前历史审计；存在未决意图时所有写入口统一拒绝新写入，直到完成只读核对或用户在明确说明后果的确认弹窗中放弃；清除必须同时匹配账号与发起时的意图标识，异步回调捕获发起时账号和意图身份，旧账号晚到响应不能继续写入、清理其他账号意图或污染新账号页面、缓存与核对结果。强刷、切页、重登与账号切换后仅允许 GET 只读核对，禁止自动重发 POST/PATCH/PUT；恢复时要求目标资源唯一匹配且当前状态满足，同时本次写入后（审计编号大于基线、时间不早于服务器基线时间）仅有一条候选审计满足操作者 ADMIN、业务表、记录键、事件类型与精确的前后值方向变化（UPDATE 仅比较实际变化字段），旧值等于目标值、字段缺失、反向变化、历史记录、其他操作者、多条候选或多资源匹配均不能确认成功；新建空间还必须以真实管理房间列表返回的 seat_count 核对持久化意图中的座位数量（16/16 才继续确认，数量不一致、缺失或非法值均不得确认），其他恢复类型的已持久化目标业务字段均参与核对（学生限制的 expected_updated_at 为写入并发前置条件，不是成功后的状态校验字段）；缺少服务端幂等键时目标已满足但无唯一可归属审计返回“当前状态已满足但本次提交无法确认”，其余保持待核对；审计归属不以客户端时间单独判断。时间比较对闭馆与学生限制等带时区绝对时间按时间点比较（支持 UTC、上海偏移、秒与小数秒及 null），周计划本地时间统一为 HH:MM，无效时间不匹配。
- 提交快照与异步窗口：全部管理写入口在确认操作时生成不可变业务请求快照（包含提交时校验后的字段、布局/计划/设施/旧值、账号与目标标识；原因全文仅保存在内存快照中，不进入持久化意图）；输入校验、审计基线查询、非敏感意图与实际 HTTP 写入共用同一快照，提交期间弹窗内所有可编辑表单控件显式禁用，账号切换检查与重复提交锁保持不变，不自动重发写请求。
- 页面偏差：房间列表不显示每日开放时间与推断的“开放中/闭馆中”（列表接口不返回计划/闭馆）；审计操作者显示角色与编号（或系统），无管理员姓名接口；审计无自由文本搜索，按操作者、表白名单、记录键、操作、日期筛选；违约只读且按 user_id/reservation_id/日期筛选（学生经真实学生搜索解析）；闭馆仅查询与新增；预约详情使用列表行真实字段，无单预约查询接口；新建空间使用布局预设生成真实 seats[] 坐标与 schedules[]，提交前展示座位数量、编号、设施、开放计划与初始停用状态，不写 layout_config/image_url。审计差异详情按白名单字段展示字段标签、变更前/后、空值与缺失、复合键（`room_id:weekday`）、长中文与日期，纯文本转义，不将大段原始 JSON 作为主界面。
- 本地联调代理：`frontend/vite.config.ts` 的 `/api` 代理保留浏览器 Host（`changeOrigin: false`），使管理端写请求的同源 Origin 校验在 Vite 开发代理下与生产同源行为一致，不绕过服务端防护。
- 测试与联调：`frontend/package.json` test 脚本显式纳入新增 `adminClient.test.ts`、`adminLogic.test.ts` 与 `adminRecovery.test.ts`，既有 20 套件 101 项基线保留，管理员默认目标断言按批准由 `/pending` 更新为 `/admin` 并保留学生端安全规则；`adminRecovery.test.ts` 通过真实恢复控制器与受控 HTTP Response 覆盖基线与历史审计排除、反向变化、缺失字段、多候选/多资源、其他管理员、各写操作正向核对、新建房间 seat_count 16/16、16/8、缺失与非法值的独立正反用例、时区/可空/无效时间、意图覆盖保护、按身份清理与旧账号晚到响应作用域；真实联调仅在 `quietseat_test` 使用唯一标记临时管理员/学生/会话/空间/座位/计划/闭馆/预约/违约/审计夹具、独立连接、受控传输故障注入、临时回环 uvicorn 测试档案与 Vite、真实 ego-browser；清理仅按临时业务对象、临时操作者、精确审计主键与表名+record_id 精确键，不按最大 ID、时间范围、全表或宽泛原因删除，不修改演示数据、后端契约、数据库结构或正式审计触发器。面向管理员的工作台指标说明、最近操作对象名与各页提示使用业务中文表述（如“已启用空间占全部空间的比例”“今日待签到预约，含尚待结算记录”“所有空间中正在维修的座位”“当前处于预约限制期的学生”及学生账户、预约记录、违约记录等），接口参数与实现细节保留在本文与验收证据中。

## 统计可视化界面（M7.3）

M7.3 在 `frontend/src/views/student/StudyStatistics.vue`、`frontend/src/views/admin/AdminStatistics.vue`、`frontend/src/components/statistics/`、`frontend/src/api/statistics.ts`、`frontend/src/lib/statistics*.ts`、`frontend/src/stores/statistics.ts` 与 `frontend/src/styles/statistics.css` 交付学生学习足迹 `/statistics` 与管理员运营分析 `/admin/statistics`；`AppHeader`、`BottomNav`、`AdminLayout`、`router/index.ts` 与 `sessionGuard.ts` 仅做导航、路由、标题与重定向白名单扩展。未修改后端、SQL、视图、表、触发器或索引，未新增前端依赖或锁文件变化；`frontend/package.json` 仅在 test 脚本显式加入 `statisticsLogic.test.ts` 与 `statisticsRequest.test.ts`。

- 学生端：复用 `StudentLayout`/`AppHeader`/`BottomNav`/`CampusHero`/`StatePanel`/`AppDialog` 与现有松绿/暖白/陶土 tokens；范围固定为单个月份：历史月使用完整自然月，当前月使用上海当月首日至今天；跨月、部分月份、无效/越界 `day` 或未来月份在解析时规范化为对应自然月并重写 URL（跨月按结束日期所在月），页面标题、请求参数、月历网格、选中日、摘要与常去空间始终来自同一规范化月份；显示累计完成分钟、学习日、完成场次、日均分钟（学习日为 0 时为 0 分钟，不产生 NaN/Infinity）及 `no_show_count` 违约场次读数（原型仅展示完成场次，为核对 API 在摘要与选中日明细增加违约读数）；周一起始月历前导/末尾空白不可点、零分钟为点、未来或范围外日期置灰、选中日陶土描边，支持月份前后切换（未来月禁用）、日历方向键移动与移动端前后日大按钮；右侧/下方明细按当前选中日显示已完成空间、座号、计划区间与分钟，常去空间按完整所选区间 `sessions` 的完成分钟降序、同值按 room_id 排序且不随选中日变化；URL `/statistics?from&to&day` 同步筛选与选中日；用户点击日期或切换月份使用 push 写入历史，规范化与自动补全日期使用 replace，浏览器刷新/前进/后退可恢复对应月份与选中日，非法、跨月、部分月份或越界参数规范化为自然月并重写 URL。
- 管理端：挂载于 `AdminLayout` 下，侧栏“预约管理”后新增“运营分析”；默认近 7 天，支持空间选择、7/30 天快捷、自定义起止日期与历史查询（跨度 1–31 天、不得倒序或晚于上海今天，前端先校验并提示；URL `/admin/statistics?from&to&room_id&day`，用户筛选与选中日操作 push 进入浏览器历史，规范化与自动补全使用 replace，前进/后退恢复对应筛选与选中日；管理端自定义跨月或部分日期区间保持原样，不套用学生自然月规则）；同屏仅通过单个 `GET /api/admin/dashboard?include_heatmap=true` 获取 current/summary/days/top_seats/unused_seats/heatmap，不拼接独立 heatmap 请求；页头显示区间与 API `meta.as_of` 采样时间，当前上座率松绿卡始终表示此刻“此刻”而不随历史区间回放，其余三卡显示区间计数、原始分子分母与百分比。`TrendBarChart` 使用 CSS 柱图与坐标刻度，支持预约量/分钟/签到率切换并保留选中日，选中日陶土色并在下拉条展示同日预约数、分钟、签到率与原始分子分母；`TopSeatsPanel` 保留 API dense_rank 并列名次、最多五行与“前 5 席”明示，座位身份使用 room_id + seat_id；`HeatmapGrid` 为 7×24 CSS Grid（168 格），0 单独档、其余按当前结果最大值五档，显示单位/日期类型/时间边界/最大值与点选读数，桌面完整展示，移动端容器内横滚、首列 sticky 固定、默认滚动至约 08 时教学时段，提供方向键与移动端大号步进按钮；`UnusedSeatsDialog` 复用 `AppDialog` 按空间分组并注明含停用/维修；指标说明与未预约弹窗均支持 Esc 与焦点归还。
- 请求协调与响应守卫：`api/statistics.ts` 仅请求同源相对 `/api`，统计请求统一 `suppressUnauthorized: true`，不修改 `api/client.ts` 的 M5/M6 全局认证行为；`StatisticsRequestController` 以账号键（角色:id）、递增请求序号、冻结查询上下文与 `AbortController` 隔离迟到成功、普通错误与迟到 401，账号切换/退出/页面卸载立即使旧请求失效；仅当前有效账号与当前请求版本的 401 调用 `handleUnauthorized()` 并沿用登录过期跳转，迟到 401 不得清除新会话或触发错误跳转。管理端房间下拉列表与 `fetchAllAdminRooms` 全部分页请求使用同一统计隔离策略：`fetchAdminRooms`/`fetchAllAdminRooms` 增加可选 `suppressUnauthorized`（默认 false 保持 M6 既有调用方行为），统计页通过 `StatisticsAuxiliaryRequestController` 绑定账号键、请求序号、AbortSignal 与卸载生命周期；迟到成功、普通错误与迟到 401 均丢弃，仅当前有效房间请求的真实 401 触发现有会话失效，旧账号的分页迟到 401 不会在切换后的新账号上调用全局 unauthorizedHandler。应用数据前校验 `meta.room_id/from/to/timezone` 与冻结上下文一致、日期完整覆盖无重复、汇总与逐日一致、signed≤eligible、occupied≤capacity、零分母比率为 null、168 个唯一合法热力格、学生 sessions 与逐日/累计一致；`include_heatmap=true` 缺 heatmap 或内部不一致时最多以同一冻结上下文完整重读一次，仍异常则进入明确错误态（`STATISTICS_INCONSISTENT` 脱敏提示）并保留筛选，不修正、不补零、不展示部分数据；后端 500 `STATISTICS_INCONSISTENT` 直接映射明确错误不自动重读。筛选/空间切换时隐藏旧数据并重置失效选中日、热力格与未预约弹窗；用户显式点选 0 值热力格保留其选择与真实读数。403 显示无权限且不提供重试，404 未知空间提供返回全部空间，422/本地日期非法给出参数提示，失败保留筛选并可手动重试。前端结构守卫只证明响应自洽，完整合法但业务语义错误的数据依靠独立 SQL/API/UI 三方对账识别。
- 实现与原型差异：原型离线演练栏、固定样本、角色切换、模拟时间与演练重试均未进入生产；生产保留真实导航、真实认证、服务端时钟与可复现 URL 状态。学生端新增月份切换、违约场次读数、`meta.as_of` 数据截至时间与移动端前后日按钮；管理端以原生日期输入替代原型固定样本筛选，新增热力图移动端步进大按钮、指标说明弹窗与无/错/权限状态文案。窄屏热力格仍为密集小格，但提供 44px 步进按钮与键盘方向键等价路径；其余关键控件在移动端不小于 44px。移动端 320/390、平板 768、1024 与桌面 1440 均验证页面无横向溢出、文字/插画不重叠与长房间名换行。
- 测试与验收：`frontend/tests/statisticsLogic.test.ts` 与 `statisticsRequest.test.ts` 覆盖默认日期/月历/闰日/未来日、URL 解析与规范化、百分比与零分母、热力分档/168 格/等量换格、旧选中失效、A16 与 S2 响应校验、缺失 heatmap、账号切换迟到成功/错误/401、当前有效 401、筛选切换、卸载、403/404/422/500 分流、最多一次完整重读、常去空间与未预约分组、会话重定向白名单；浏览器中再以真实页面与受控 fetch 替身验证网络失败与恢复、缺 heatmap 一次/持续、403、当前 401 跳转、跨账号迟到 401 丢弃、迟到成功丢弃、404 返回全部、本地日期校验与零数据/跨月/闰日。A16 三方对账固定 `2026-12-30T15:30:00+08:00`，管理端七天 `2026-12-24..2026-12-30`（夹具空间过滤）与学生端 `2026-12-01..2026-12-30`，分别以 `database/examples/statistics.sql`、真实回环 API JSON 与真实浏览器 DOM/截图独立核对 current 1/2=0.5、预约 3、学习 90 分钟、签到 2/3=66.7%、热门 A01=2/A02=1、热力 09/10/11/14/15 时 30/60/60/60/60 共 270 与其余 163 格 0、S1 1 天/1 场/90 分钟、S2 0 场/0 分钟/0 天且 `no_show_count=1`、常去空间整月汇总不随选中日变化。
## 并发竞争实验与验证边界（M8.1）

M8.1 新增 `scripts/test_concurrency.py`、纯函数判定器 `scripts/concurrency_checks.py` 与错误候选单元测试 `scripts/test_concurrency_checks.py`，只验证现有并发控制，不修改预约服务、锁策略、隔离级别、索引或约束。

- **现有并发机制核对（按源码）**：`POST /api/reservations` 路由先经 `get_current_user` 在独立只读事务校验会话，再由路由依赖 `current_time()` 单次采样 UTC 当前时间，调用服务后先经独立事务按用户按需处理过期记录，再开启预约主事务。主事务未显式设置隔离级别，使用 PostgreSQL 默认 READ COMMITTED（语句级快照，等待后新语句重读最新已提交数据）。主事务固定锁序为 `users FOR UPDATE` → `study_rooms FOR SHARE` → `seats FOR SHARE`，随后重查开放、闭馆与日额度并插入；管理维护先锁房间 `FOR UPDATE` 再按 id 升序锁座位，管理取消仅锁目标预约行，限制仅锁用户行，不反向申请学生锁。每日额度无数据库约束，其并发保护依赖用户行 `FOR UPDATE` 串行化与锁后新语句重读；同座与同用户重叠由两条部分 GiST 排斥约束（仅 BOOKED/CHECKED_IN，左闭右开）保证。排斥约束异常按 `diag.constraint_name` 映射为 409 `SEAT_TIME_CONFLICT` 或 `USER_TIME_CONFLICT`，额度超限返回 409 `DAILY_QUOTA_EXCEEDED`；异常时主事务整体回滚后返回错误，201 仅在提交成功后返回。审计触发器与业务同事务，学生创建预约审计原因固定为 `学生创建预约`；失败请求不产生审计。服务端 `now` 等待锁后不重新采样，实验日期取上海今天加 2 天与白天时段避免边界。成功响应字段不含 `user_id`，归属只能通过已认证会话身份、参与者映射、预约 id 与数据库行建立。
- **三层证据区分**：客户端并发由屏障全部到达与释放、发送跨度、最大同时在途数与请求对重叠比例度量（阈值实施前固定，不按结果调整）；服务端请求重叠由客户端在途区间覆盖服务端处理并以受限 `pg_stat_activity` 观测辅助；数据库真实锁竞争仅由受控机制实验的精确 waiter/blocker PID、`pg_blocking_pids()`、`wait_event_type`、`wait_event` 与 `pg_locks` 的锁类型/事务/可空关系证明，不将客户端重叠直接当作锁竞争证据。
- **黑盒场景 C01～C06（每类至少 5 轮）**：C01 20 名独立学生同座同段（预先固定有效性阈值：最大在途至少 10、重叠比例至少 0.5、发送跨度不超过 2000ms、屏障全部到达、全部实际发送）；C02 同用户两独立会话不同座同时段；C03 学生已有合法 7 小时前置记录（3+3+1 小时）再并发两条 1 小时不重叠预约，需 1 个 201、1 个 409 `DAILY_QUOTA_EXCEEDED` 且当日累计恰 480 分钟；C04 5 用户同房不同座正向对照；C05 同座相邻时段均成功；C06 同用户同座同段重复提交仅允许 `SEAT_TIME_CONFLICT` 或 `USER_TIME_CONFLICT` 且顺序重复请求被 409 拒绝，不宣称幂等键语义。每轮使用唯一标记临时学生、会话、房间、7 日计划与座位，登录前置、独立连接、屏障统一释放一次写请求，不自动重试、不固定休眠、不使用 Mock。
- **受控机制 B01～B05（每子场景至少 3 轮）**：B01 座位排斥索引等待（提交→409、回滚→201）；B02 用户行锁与锁后 8 小时额度重读（提交→409、回滚→201）；B03 显式 `SELECT users ... FOR UPDATE` 后插入的同用户冲突路径；B04 相邻区间不阻塞；B05-A 与 B05-B 分别证明同房不同座与同座行共享锁兼容；B04/B05 以持有事务仍处于打开状态时竞争请求实际返回 201 为核心依据。锁证据精确匹配 waiter/blocker PID，允许 `transactionid` 等待的关系为空，不混淆普通行锁、外键检查与排斥约束等待，不修改生产代码或增加延迟。
- **独立判定与审计核算**：每轮结束后新开 `REPEATABLE READ READ ONLY` 独立连接仅以基础表核验新增预约数、同座/同用户有效重叠、日额度（不调用被测服务函数）、201 与库行逐字段映射、失败请求无部分提交与状态副作用；三类审计分别核算：夹具创建、竞争新增（`operation=INSERT`、`table_name=reservations`、精确预约 record_id、`operator_id` 为学生、固定原因）与清理触发（DELETE 行，精确识别并随清理移除），审计归属不写入 `run_id`。判定器纯函数接受受控错误候选输入，覆盖成功数对但多条有效、错误业务码、超 8 小时、审计缺失重复或混算、顺序执行、少量重叠、屏障未全部到达、未实际发送、超时计为冲突、响应契约或映射不一致、依赖不存在的 `user_id`、残留写入、摘要未恢复、他会话误删等，正例通过。
- **数据隔离、归属核验、清理与异常恢复**：任何写入前核验目标仅为 `127.0.0.1:5432/quietseat_test`（复用 `resolve_database_url("test")` 并核对实际库、回环地址与端口）；运行前记录实际合法基线（保护用户人工体验产生的数据与会话，不强行匹配历史固定行数）；非敏感归属清单保存于 `.cache/m81/<run_id>/manifest.json`，显式区分本次夹具创建对象、本次请求/受控事务产生对象与外部关联对象，记录夹具与生成审计主键、预期会话数、承接提交结果、未知请求、清理进度与保留现场依据，不保存口令、登录密码、Cookie、Token。统一清理前置条件要求：无连接归属不明、`settle` 确认完成、工作线程全部结束、目标后端不存在或已证明写请求结束，且未设置保留原因；任一不满足即阻止业务数据清理并将清单记录标为 `preserved`（保留归属、未知请求、异常原因与恢复依据，不标 cleaned）；允许关闭本次自有的回环测试服务、回滚释放自有事务连接，无法证明归属时不得扩大终止或删除范围。清理事务先锁定本次用户、房间、座位与预约，再分别核验关联预约、违约、座位、周计划、闭馆、会话数与审计主键均属于本清单（不得仅凭临时座位、房间、用户关联或宽泛 `operator_id` 认领外部记录），发现未登记或无法证明归属的外部关联记录立即回滚并返回非零；仅按精确归属主键删除，删除触发的 DELETE 审计精确计数并清除，提交前再次检查并发窗口内无关联残留。每次运行以独立临时身份在共享临时座位生成外部会话预约反例，验证主清理被阻止且外部记录未删、由外部自身归属流程清理后主夹具再正常清理；普通断言失败在满足前置条件时仍完成精确清理。稳定摘要复用 `database/tests/views_digest.sql`，清理后稳定段需与运行前一致、序列仅允许前进不重置，出现非本次实验导致的变化时如实报告并保留现场，不删除其他合法数据。超时或结果未知时先停止派发、等待线程与服务事务收尾、必要时停止本次回环测试档案服务，再由独立连接核对提交状态后清理；不凭 `PGAPPNAME` 批量终止连接，确需定向终止须核对目标数据库、唯一运行标识、精确 backend PID、`backend_start` 与连接归属，无法证明时停止保留。建议与漏洞以单元测试和运行报告为准；结果仅用于验证并发正确性，不宣称生产吞吐量、最大并发容量或性能 SLA。

## 事务原子性与故障注入实验边界（M8.2）

M8.2 新增 `backend/tests/test_transactions.py`，只验证现有预约创建、审计触发器与事务提交的原子性，不改生产业务、正式 DDL、异常处理或 API 契约。

- **事务边界**：`POST /api/reservations` 经鉴权只读事务（独立连接）与路由单次时间采样后，服务先执行按需过期结算独立事务（SYSTEM 上下文，成功即提交；未来时段夹具无写入），再进入 `with database.transaction(profile)` 主预约事务：绑定学生审计上下文、锁用户/房间/座位、校验规则与日额度、INSERT 预约（AFTER INSERT 审计触发器在同一事务写入 `audit_logs`），正常退出提交、异常回滚并关闭连接。登录会话与夹具/清理事务属于独立提交副作用；身份/违约序列前进不回滚且属于允许项，不得据此误判回滚失败。
- **故障注入与分层契约**：T02 包装仓储在 INSERT 前抛 `InjectedTransactionFailure`，分别验证服务层原样异常传播与 ASGI HTTP 500；T03 在 INSERT 与审计已生成后、COMMIT 前于同一未提交主事务内核对预约与审计基础表字段（record_id、operator_id、固定原因 `学生创建预约`、old_data/new_data 白名单），另一独立连接提交前不可见，记录不同 backend PID、隔离级别与阶段，注入异常回滚后以全新连接/新事务快照确认两表零新增（不复用旧快照）；T04 在同一主事务内用生产连接与唯一名称创建测试函数与 `BEFORE INSERT ON audit_logs` 触发器（WHEN 严格限定目标表/操作/operator_id/原因/夹具用户与座位，先核验 `127.0.0.1:5432/quietseat_test` 与名称不存在，设置事务局部 `lock_timeout`/`statement_timeout`，不提交、不覆盖正式对象），包装器捕获原始 `CheckViolation`（SQLSTATE 23514、唯一标记与目标来源）记录非敏感命中信息后原样重抛；生产服务按既有契约转换为 `ReservationValidationError`，API 返回 HTTP 422 `INVALID_RESERVATION` 与通用消息，不泄漏 SQLSTATE、数据库异常文本、测试对象名称或故障标记；触发器未命中而 INSERT 成功时包装器抛 `FaultNotTriggered` 明确失败并阻止意外提交。每项失败后 T05 分别以相同用户、座位与时段重新预约成功。
- **独立对账与错误候选**：终局使用新建独立连接/新事务快照核验预约数量与字段、创建审计数量与归属字段、违约/用户状态/多余审计，区分夹具审计与新增审计；受控判定器拒绝预约残留、审计残留、故障未命中或注入点未命中却意外提交、异常吞掉/错误转换、T04 非目标故障、同连接错误对账、旧快照零新增误判、序列重置、审计归属混算、认证/过期货边界副作用、回滚后测试 DDL 残留或正式触发器/函数/视图清单变化等候选，正例通过。回滚后全新连接确认测试函数/触发器不存在、正式触发器仍 10 个、正式函数与 4 统计视图及对象稳定摘要不变、主事务 backend PID 无残留事务/锁；夹具与观察/清理/psql 摘要连接均执行严格目标守卫：配置目标与所有实际连接及 psql 连接均核对为 `quietseat_test/127.0.0.1/5432`（端口 5433、其他库、非回环或缺失目标拒绝，受控正反例覆盖 8 类非法值与 7 类非法 URL 且不连接非法目标）；夹具创建记录精确归属清单（用户、房间、座位、周计划、夹具审计主键、预期会话数），测试产生的预约与创建审计按精确主键和业务字段登记；清理前置条件要求目标核验通过、已跟踪主事务 PID 结束且无锁、无保留标记，意外测试 DDL 残留须以唯一函数体标记/触发器定义证明归属后精确删除否则拒绝；清理事务锁定本次对象并逐项核验关联预约、违约、座位、周计划、闭馆、会话数与审计字段（夹具审计 operator 为空/原因/对象键，生成审计 operator 为本次学生/原因学生创建预约/record_id 属于本次预约），未登记或无法证明归属的外部关联记录（如另一临时用户在本次临时房间座位上的合法预约及审计）回滚并保留现场，由外部夹具自身归属清理后再恢复主夹具清理；普通失败在安全前提满足时仍精确清理。保留既有独立房间跨会话保护并新增共享座位外部预约反例；运行前后九表计数、允许前进的序列与 `views_digest.sql` 稳定摘要核对，保护用户已有数据与会话。
- **证据边界**：自动化 API 层证据使用 `httpx.ASGITransport(raise_app_exceptions=False)` 进程内调用真实 FastAPI 与真实 PostgreSQL，仅证明响应层而非真实 TCP 网络联调；正常 T01/T05 可在临时回环测试档案服务上记录真实 HTTP 201 作为补充；不宣称性能或生产故障注入能力。
