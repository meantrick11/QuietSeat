# 系统设计与接口约定

已实现的 API 为 GET /api/health、认证接口 POST /api/auth/login、POST /api/auth/logout、GET /api/auth/me，房间只读接口 GET /api/rooms、GET /api/rooms/{id}、GET /api/rooms/{id}/schedule、GET /api/rooms/{id}/seats、GET /api/rooms/{id}/availability，以及预约接口 POST /api/reservations、GET /api/reservations、GET /api/reservations/{id}、POST /api/reservations/{id}/cancel、POST /api/reservations/{id}/check-in、POST /api/reservations/{id}/check-out。其余为后续开发契约。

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
- POST /api/reservations/{id}/cancel、check-in、check-out 复用 M4.1 条件更新服务，成功返回 200 与更新后的预约表示；同一动作重复调用返回 200 当前记录且不改变终态与首次时间戳，跨状态动作返回 409 RESERVATION_STATE_CONFLICT，他人记录返回 404；管理取消、到期结算与限制触发分别属于后续任务。

## 过期结算与学习时长

database/05_functions.sql 提供 calculate_study_minutes 与 process_expired_reservations。calculate_study_minutes 对空值返回 0，其余按签到与计划开始较晚者至签退与计划结束较早者的区间向下取整分钟并最小为 0；R05 已完成分钟与后续统计共用该函数。

process_expired_reservations(p_now, p_user_id DEFAULT NULL) 返回 no_show_count、completed_count、restricted_count：BOOKED 预约在开始后 15 分钟截止时刻仍无签到时置 NO_SHOW、updated_at 为 p_now，并写入 created_at 为截止时刻的唯一违约；按违约时间在 (违约时间减 30 天, 违约时间] 内达到第 3 次且 restricted_until 为空或不晚于该违约时间时设置 restricted_until 为违约时间加 7 天；CHECKED_IN 预约到计划结束时间结算为 COMPLETED 且 check_out_time 为计划结束时间。函数在调用方事务内执行，重复扫描幂等。p_user_id 为空时处理全部用户，用于周期任务；提供时只处理该用户，用于创建预约前的按需处理。应用层默认不启动周期任务，仅当 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 为正整数时随生命周期周期调用，避免对演示或测试库按真实时间自动改写数据。A12 的管理员解除限制与原因审计由 M6 提供。

## 状态机与更新时间触发器

database/06_triggers.sql 在数据库层守卫预约状态机：reservations_state_guard 只允许 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED 以及非终态同状态更新；COMPLETED、CANCELLED、NO_SHOW 终态行拒绝任何 UPDATE，非法转换与终态回退抛出 check_violation 且不改变原行。reservations_updated_at 与 users_updated_at 触发器在 UPDATE 未显式改变 updated_at 时赋值为 now()，显式指定 updated_at 时保留该值，确保服务注入时钟、过期处理受控时钟与既有测试断言一致。M6.2 的审计触发器将在同一文件扩展。

## 界面验收基线

以 #176B52 松绿、#F6F8F6 暖白、#172B25 正文为基础。学生端按登录、首页、空间探索、选座、我的预约、个人统计组织，管理端使用侧栏加工作区。Vue Router、Tailwind CSS、Lucide 和 ECharts 在对应阶段确认后引入。

选座页桌面采用 SVG 平面图加右侧确认栏，手机采用可缩放平面图加底部确认区。区分可用、已选、他人预约、维修和本人预约，使用文字或形状辅助颜色。切换时段清除失效选择，忽略过期请求结果。提交中防重复，409 后刷新并保留时段。每页涵盖加载、空数据、错误和重试。
