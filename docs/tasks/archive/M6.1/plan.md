# M6.1 · 管理端服务端与并发互斥

## 建设背景
M5.4 已验收并归档，develop 同步于 ac5f467，学生端登录、选座、预约、签到与过期结算已有 76 项后端测试和 20 套件 101 项前端测试。当前后端只有学生 API 与只读房间 API，`require_admin` 仅由 M3.2 的测试路由验证，尚无 `/api/admin/*` 业务实现；数据库已有 `reservations_state_guard`、`reservations_updated_at`、`users_updated_at` 与两条排斥约束，但管理员维护房间、座位、周计划或闭馆时没有与预约创建共享的锁定协议。已用 ego-browser 实际走查 M6 原型：静思 A18 维修被拒、管理取消后重新确认、A23 已签到保护、周三计划缩短至 15:00 与 14–16 闭馆仅命中 A18、16–17 闭馆允许、新建空间初始停用并启用、陈野解除限制与审计差异均能展示预期操作意图；原型中的固定演练时钟、示例学号、A18/A23 主键、内存审计与规则网格布局仅作交互参考，不写入正式契约或测试数据。M6 交接文档与当前代码存在差异：实际房间与座位表没有 `updated_at`，现有全局错误处理器只返回 `code` 与 `message`，`sessions`/`reservations` 无管理接口；本项按实际情况冻结 M6.1 契约，审计触发器留到 M6.2，管理界面留到 M6.3，统计留到 M7。

## 建设目标
在不改学生契约与数据库结构的前提下交付管理员鉴权、空间维护、限制与预约管理 API，并保证维护与预约并发互斥。

## 预期成果
新增 `/api/admin/*` 后端服务：管理员通过有效会话访问房间列表与详情、空间创建（初始配置整体事务）、房间与座位 PATCH、周计划 PUT、临时闭馆查询与创建、学生列表与限制/解除、预约查询及管理取消；所有写操作要求服务端会话管理员身份、非空白原因与严格字段白名单，匿名/过期/停用返回 401，学生与受限学生返回 403，越权请求不产生任何写入。空间创建以事务写入初始停用房间、真实坐标座位与周计划；重复楼宇楼层名称、座号、坐标、非法旋转、非法星期或结束早于开始整笔回滚并返回可定位错误；停用房间仍可查询和配置。管理维护（座位维修/停用、座位恢复、房间停用、计划缩短/移除、闭馆）与既有学生创建按房间粒度互斥：学生已提交则维护等待后返回含受限冲突明细的 409，维护已提交则学生按既有拒绝语义失败，维护回滚则学生重新读取后成功；座位状态修改和周计划修改使用 expected 并发时一方成功另一方 STALE_WRITE，完全相同闭馆新增返回 DUPLICATE_RESOURCE，不同且合法闭馆新增允许分别成功并按并集检查重叠；管理员取消学生甲预约后若学生乙重新抢座，重新确认维修必须再次被拒；管理取消在截止前发起但等待锁跨过截止、学生签到或预约进入终态时须按锁后新时间和状态重新判定。学生限制与创建按目标用户行串行化，限制不删除已有预约和违约，解除不删除违约且重复扫描旧违约不再次处罚。服务层预留事务内操作者与原因传递点，不创建审计触发器、不写 `audit_logs`、不修改数据库结构、前端或依赖；为 A14 提供管理取消入口，已签到不可强制取消，超过签到截止的待结算记录返回明确冲突，不执行全库扫描。新增真实 PostgreSQL 接口与独立连接屏障并发测试，保留 M5 后端 76 项与前端 101 项基线可追溯性。

## 实施方案
影响范围限于后端管理 API、服务、数据访问与测试，以及必要的设计文档；兼容现有学生认证、房间查询、预约创建/取消/签到/签退、过期结算、触发器与 201/401/403/404/409/422 契约，复用 `require_admin`、`database.transaction` 与既有错误体；涉及管理路由挂载、admin 服务与仓储、真实数据库测试、并发屏障测试、接口与并发文档；不修改 `database/`、DDL、触发器、前端页面、`scripts/`、Harness、Hooks、依赖或历史证据。按路线图切分，M6.1 只交付后端与测试，M6.2 再做审计触发器与日志查询，M6.3 再接管理界面与 A14/A15 端到端，M7 再写统计/热力图。

### 鉴权、权限白名单与请求边界
所有管理路由统一挂在 `/api/admin`，每个路由依赖 `require_admin`，鉴权在资源存在性检查前执行；匿名、过期、停用、学生与受限学生均不得写入或读取管理数据。操作者只从服务端会话取得；Pydantic 模型使用 `extra="forbid"`，拒绝客户端传入 `operator_id`、`role`、审计时间、未知字段与不允许更新的字段；不支持修改角色、密码、账号状态或其他管理员，不提供删除历史接口。管理写请求要求非空白 `reason`（去除首尾空白后 1–200 字），原因仅用于审计交接与错误信息，不返回 SQL、堆栈、密码摘要、会话令牌或完整请求体。管理写方法核对同源 `Origin`（存在时必须与请求 Host 同源），结合现有 HttpOnly、SameSite=Lax 会话 Cookie，不引入新依赖；无 Origin 的同源测试客户端允许。管理读取与写入均不回传其他用户敏感字段，预约查询只返回最小学生标识；日志与证据脱敏。

### 拟新增接口与字段
所有列表支持 `page`（从 1 起）与 `page_size`（默认 20，最大 100），返回 `{items,total,page,page_size}`；同一响应的 items 与 total 在同一快照读取（多查询使用只读 REPEATABLE READ 或单语句窗口计数），排序以 `id` 作为最终稳定键。创建成功 201，更新成功 200，响应时间使用带偏移 ISO 8601，日期与星期按 Asia/Shanghai。

| 方法与路径 | 输入、输出与关键约束 |
|---|---|
| GET /api/admin/rooms、GET /api/admin/rooms/{id} | q、status、page/page_size；列表含停用房间，返回 id、name、building、floor、status、seat_count、maintenance_count；详情含 layout_config、7 天 schedules 表示（未配置日 open_time/close_time 为 null）、完整座位列表与统计，停用房间可查 |
| POST /api/admin/rooms | name、building、floor、description、reason、seats[]（至少 1，seat_number、非负整数 position_x/position_y、rotation∈0/90/180/270、设施布尔）、schedules[]（0–7 条，weekday 1–7 且不重复，open_time<close_time）；同一事务创建 DISABLED 房间与初始配置，不接收 status/layout_config，重复资源整笔回滚，返回 201 与详情 |
| PATCH /api/admin/rooms/{id} | changes 仅允许 name、building、floor、description、status，expected 必须给出每个变更字段旧值；锁房间后比较，停用检查整间房所有 BOOKED/CHECKED_IN 预约；返回最新房间 |
| PUT /api/admin/rooms/{id}/schedules/{weekday} | weekday 1–7；expected 为原 {open_time,close_time} 或 null；schedule 为 {open_time,close_time} 或 null（整天不开）；reason 必填；锁房间后校验旧值、跨全部受影响上海星期日期检查有效预约、边界相等可接受，返回该日结果 |
| GET /api/admin/rooms/{id}/closures、POST /api/admin/rooms/{id}/closures | GET 按可选成对 from/to（上海日期，闭区间）分页查询；POST start_time、end_time、reason（start<end），锁房间后按新闭馆与已有闭馆并集检查有效预约；完全相同房间与起止的重复请求返回 409 DUPLICATE_RESOURCE 与 existing_id，不同且合法的闭馆请求允许分别成功，重叠区间按并集规则判断，返回 id、room_id 与区间 |
| PATCH /api/admin/seats/{id} | changes 白名单 status、has_power、is_window、is_quiet；expected 提供对应旧值，reason 必填；先按座位读 room_id，锁房间 FOR UPDATE 后锁座位 FOR UPDATE 并复核归属；目标非 ACTIVE 时检查该座所有有效预约，返回最新座位 |
| GET /api/admin/users、PATCH /api/admin/users&#47;{id} | 列表仅 STUDENT，q、restricted、分页，返回 id、username、real_name、status、restricted_until、updated_at；PATCH 仅允许 restricted_until（未来时刻或 null）、expected_updated_at、reason，锁目标用户行比较时间戳，目标为管理员或不存在统一 404，不修改角色/密码/状态，不删除预约或违约 |
| GET /api/admin/reservations | date（上海日区间相交）、room_id、seat_id、status、user_id、q、分页；返回 id、user_id、username、real_name、room_id、room_name、seat_id、seat_number、start_time、end_time、status、updated_at、cancelled_at、cancel_reason；总数与行同一快照，空结果 total=0 |
| POST /api/admin/reservations/{id}/cancel | reason、expected_status=BOOKED；锁目标预约后重新取得服务端当前时间并条件更新为 CANCELLED、写 cancel_reason 和 cancelled_at；仅 BOOKED 且锁后当前时间早于开始后 15 分钟可取消，CHECKED_IN 不可强制取消，已 CANCELLED 重复请求返回已有记录且不覆盖首次原因与时间，其他状态与超过截止的 BOOKED 返回明确 409，不执行全库过期扫描 |

明确不实现 `GET /api/admin/violations`、`GET /api/admin/audit-logs`、`/api/admin/dashboard`、`/api/admin/heatmap`；违约与审计只读接口按 M6.2/M6.3 处理，不提前扩大范围。房间或座位不存在、学生目标不可见统一 404；参数格式与业务校验失败统一 422 `VALIDATION_ERROR`；资源重复 409 `DUPLICATE_RESOURCE`（尽量附 `existing_id`/`field`）；旧值不匹配 409 `STALE_WRITE`（附白名单 `current` 字段）；有效预约冲突 409 `ACTIVE_RESERVATION_CONFLICT`（`conflict_count` 为总数，`conflicts` 最多 10 条，字段 reservation_id、seat_number、status、start_time、end_time，按 start_time、id 排序）；状态冲突沿用 `RESERVATION_STATE_CONFLICT`。保留现有 `{code,message}`，仅新增管理错误类在顶层附加上述白名单字段；学生错误体与状态码不变。

### 锁顺序、重读与并发协议
学生创建沿用现有代码顺序，不修改学生契约：先按用户范围处理过期，再在创建事务内锁用户 `FOR UPDATE` → 房间 `FOR SHARE` → 座位 `FOR SHARE` → 重查资格、计划、闭馆与日额度 → 插入预约；两条排斥约束继续兜底座位与用户时间重叠。管理写统一以房间行排他锁作为串行化锚点：房间/计划/闭馆/座位写先取得目标房间 `FOR UPDATE`，座位写在取得房间锁后按 id 升序取得目标座位 `FOR UPDATE` 并复核 `room_id`，然后用新语句查询有效预约；管理取消只锁目标预约行，不申请房间锁或用户锁；限制/解除只锁目标用户行。任何路径不得先锁房间再反向申请学生锁，事务内不等待人工确认、不调用外部服务。所有管理写服务在取得目标锁后重新采样受控服务端时钟与当前行状态，不把请求入口或锁等待前的截止、过期和资格结论当作锁后结论。

```text
学生创建事务：用户 FOR UPDATE → 房间 FOR SHARE → 座位 FOR SHARE → 重查计划/闭馆/额度 → INSERT → COMMIT
管理维护事务：房间 FOR UPDATE →（座位写时座位 FOR UPDATE 并复核 room_id）→ 新语句查询 BOOKED/CHECKED_IN → UPDATE/回滚
管理取消事务：目标预约 FOR UPDATE → 条件 UPDATE（不申请房间/用户锁）
限制/解除事务：目标用户 FOR UPDATE → 条件 UPDATE
```

- 锁等待后重新读取：admin 在获得房间锁、座位锁或预约锁后必须用新的 SELECT/UPDATE 重新读取当前状态、旧值、有效预约并重新取得业务时间，不信任请求入口或等待前查询；学生等待管理提交或回滚释放锁后同样重读房间、座位、计划、闭馆与资格，因此维护先提交时学生收到既有业务拒绝，维护回滚时学生重新读取原配置并可成功。管理取消请求在截止前发起时，若等待锁期间跨过签到截止、学生完成签到或预约进入取消/完成/违约等终态，获得锁后必须按新时间和新状态判定：截止后待结算与 CHECKED_IN/COMPLETED/NO_SHOW 拒绝，已 CANCELLED 幂等返回原记录且不改首次字段；用户限制写入等待锁期间若 restricted_until 到期或行被更新，也在锁后重新验证未来时间与 expected_updated_at。READ COMMITTED 下每条语句取得新快照，需验证等待结束后新语句可见性；多查询管理读取使用稳定快照。
- 无计划行：管理员修改/删除计划或登记闭馆即使目标星期没有 `room_schedules` 行，也先锁父行 `study_rooms`；学生创建同样持有房间共享锁后再查计划，因此不会在无计划行或插入新计划行的间隙漏检，计划行增删改由父行锁串行化。
- 周计划跨日期：`PUT schedules/{weekday}` 按上海本地 `isoweekday` 检查全部受影响星期的有效预约，包含未来其他周的同星期预约，不只查当前演示日、当前页或下一周；新增未来同星期冲突必须拒绝，不同星期、其他房间及恰好相邻边界不受影响。新计划为 null 删除整天开放段并视为整天停开，缩短时本地开始早于新开或结束晚于新关即冲突，起止恰好等于边界可接受；延长或平移后的检查结果按新边界判定。
- 相邻与重叠边界：预约、闭馆和计划均按左闭右开 `[start,end)`；闭馆或预约满足 `reservation.start < closure.end AND reservation.end > closure.start` 才冲突，结束恰好等于闭馆开始或开始恰好等于闭馆结束可接受；周计划要求 `open_time <= local_start` 且 `local_end <= close_time`；闭馆冲突按新闭馆与已有闭馆并集判断。
- 取消后又被预订：自动化反例必须覆盖学生甲预约成功 → 管理员维修被拒（409）→ 管理员取消甲预约 → 学生乙重新预约成功 → 管理员重新确认维修仍被拒，独立查询确认学生乙预约完整保留、座位状态仍为正常且无错误维护写入；首次维护因 BOOKED 返回 409 并保留冲突明细，管理员独立取消后若期间学生或管理员新增同座同段预约，重新提交维护会再次锁房间、重新查询到新预约并再次拒绝；不得复用取消前的旧冲突检查或先查后改。闭馆新增完全相同请求不盲重放并返回 DUPLICATE_RESOURCE，不同且合法的闭馆请求允许分别成功并按并集检查。
- 限制与创建竞争：限制与创建都锁目标用户行 `FOR UPDATE`。限制先提交时学生等待后重读 `restricted_until > now` 返回 403 `ACCOUNT_RESTRICTED`；创建先提交时学生预约保留，限制随后只更新 `restricted_until` 而不取消预约或删除违约。解除限制只将 `restricted_until` 置空，既有 NO_SHOW 违约保留；`process_expired_reservations` 只处理待结算 BOOKED/CHECKED_IN，不重复扫描旧违约，因此解除后重复结算不重新加限。
- 终态与旧写保护：管理取消只把 BOOKED 改为 CANCELLED，CHECKED_IN 拒绝管理取消，COMPLETED/CANCELLED/NO_SHOW 由既有触发器拒绝回退和任何修改；管理取消与签到在同一预约行上竞争，条件 UPDATE 只允许一个合法转换成功。房间与座位没有 `updated_at`，在持锁状态下逐字段比较 `expected`：座位状态修改和周计划修改并发时一方成功、另一方得到 `STALE_WRITE` 并返回白名单当前值；闭馆新增不套用 `expected`，完全相同请求返回 `DUPLICATE_RESOURCE`，不同且合法的闭馆请求允许分别成功；该方案不检测值改回原值的历史，不新增数据库字段。座位停用/维修（ACTIVE→非 ACTIVE）检查有效预约并拒绝冲突；座位恢复（非 ACTIVE→ACTIVE）不因有效预约误拒，保留历史记录，恢复后按新状态可预约。
- 管理取消截止规则：仅对 BOOKED 且取得预约锁后重新取得的服务端 `now < start_time + 15 分钟` 允许；已签到记录任何时间都不可取消；`now >= start_time + 15 分钟` 的 BOOKED 已超过签到窗口、属于待结算，返回明确 409 `RESERVATION_STATE_CONFLICT`，消息说明待结算且不执行全库扫描，由既有按用户过期路径处理；请求在截止前发起但等待锁期间跨过截止、学生签到或预约进入终态时必须使用锁后新时间和新状态，不能依赖锁前过期判定。重复取消 CANCELLED 返回已有记录，不更新首次 `cancel_reason`/`cancelled_at`，不在响应中宣称本次操作取消，也不产生成功审计。既有学生服务时间语义保持不变，若发现必须修改学生服务语义先报告，不扩大范围。
- 事务内操作者与原因：所有 admin 写服务接收服务端注入的 `operator_id`（来自会话）与校验后的 `reason`，在同一连接同一事务内通过统一写入口设置事务局部上下文（如 `set_config` 事务局部参数），不创建审计触发器、不写 `audit_logs`；测试验证上下文在提交/回滚后不泄漏到复用连接。M6.2 直接在该事务内读取上下文写入审计，不把后台结算归给旧管理员。

### 基数、初始座位与验收边界
创建空间不提供默认规则网格或可伪造 `layout_config`，必须提交每个座位的真实 `position_x`、`position_y`、`rotation`、座号与设施；初始房间固定 DISABLED，配置完成后另行启用。房间/座位初始数据、周计划和闭馆在同一房间锁下写入，任一重复或约束失败整笔回滚，无残余房间、座位、计划或闭馆。停用房间、停用座位和维修座位仍可查询与配置；房间启用状态与当前是否开放分别由计划、闭馆、座位状态计算，不新增状态字段。M6.1 不改前端，但因任务处于 M6 阶段，Harness 必测项包含 `ui`；本项 `ui` 只做真实浏览器只读回归烟测（既有登录/首页/管理员占位页与构建产物可访问、无控制台错误、真实 PNG 截图），不实现管理界面，管理界面交互归 M6.3。

## 验收标准
成功条件为：管理接口鉴权、字段白名单与同源防护在真实数据库上通过；空间、计划、闭馆、座位、学生限制与预约查询/管理取消按契约实现；A14 同座维修、缩短计划、临时闭馆三类场景均用真实 PostgreSQL 独立连接与同步屏障覆盖学生先提交、维护先提交、维护回滚与按操作区分的两管理员并发语义，独立连接对账无非法有效预约；覆盖管理取消后学生乙重新抢座被再次拒绝、锁等待跨越签到截止/签到/终态/限制失效的时间边界反例。M5 后端 76 项、前端 101 项与既有回归保持通过，新增测试数、跳过数与真实/模拟边界在证据中写明。具体判据见 AC01 至 AC11，所有测试均使用 `quietseat_test` 临时夹具并清理核对基线，不用顺序请求、sleep 猜测或仅 HTTP 状态代替并发与数据库断言。

## 风险与应对措施
- 并发锁顺序错误或死锁：学生未按要求保持用户→房间→座位顺序，或管理先锁房间再锁用户可能形成环；统一锁协议、并发测试对三类维护各跑正反时序并设置有限等待超时，死锁/超时即失败，禁止用 sleep 推断提交顺序。
- 无计划行、跨周或相邻边界漏检：只查演示日/当前页/当天计划或只查下一周会放过未来同星期预约；锁父房间行并对全部上海匹配日期查询，使用半开区间边界断言，覆盖未来其他周同星期必须拒绝、不同星期/其他房间/相邻边界不受影响，并区分座位恢复与停用语义。
- 管理取消绕过违约或竞态：允许 CHECKED_IN 取消、超过截止仍取消或在取消后重新抢座时复用旧检查会破坏 R06/R08；只允许 BOOKED 且锁后 `now < start+15min`，与签到在同一预约行条件竞争，锁等待跨截止/签到/终态必须重判，重复取消不覆盖首次字段，过期待结算不做全库扫描。
- `expected` 无版本列：房间/座位无 `updated_at`，不持锁比较会产生旧写覆盖；锁内逐字段比较并在 `STALE_WRITE` 返回白名单当前值，不新增列；限制用户使用 `expected_updated_at` 并在锁内防覆盖自动限制；闭馆新增按重复/合法/并集规则区分，不机械套用 STALE_WRITE。
- 错误体与信息泄露：新增冲突明细或旧值字段可能泄露 SQL、其他学生身份、密码摘要或会话；统一 AdminError 白名单，学生错误处理器不变，测试用虚构敏感哨兵检查响应、日志与截图。
- 临时夹具污染演示库：测试创建临时管理员/学生/房间/座位/预约/闭馆/会话会改变计数；用唯一标记、逆依赖清理并核对九表基线，禁止改演示数据、全库扫描过期、清库、重置序列或执行 DDL。
- 范围蔓延与 Harness 必测 `ui`：不修改前端、数据库结构、Harness、依赖或历史证据；M6.1 的 `ui` 仅为既有页面只读烟测，管理界面实现、审计触发器与统计分别留给 M6.3/M6.2/M7，若发现需要扩大契约或结构立即停止报告。
- 前端与既有学生回归：管理锁协议或共享代码可能影响学生创建/签到；保持学生服务调用与错误语义不变，完整后端 76 项、前端 20 套件 101 项与构建均实测，不用 M5 历史结果冒充本轮执行。

## 待决策事项
本计划已按用户明确批准及限定修订落实以下五项决策：
1. 管理取消 API 纳入 M6.1：仅 BOOKED 且锁后服务端当前时间早于开始后 15 分钟；CHECKED_IN 不可取消；超过截止复用 409 `RESERVATION_STATE_CONFLICT` 并明确提示待结算、不执行全库扫描；重复取消返回已有记录且保留首次原因、时间和已有记录。
2. 空间创建采用 `POST /api/admin/rooms` 嵌套 `seats[]` 与 `schedules[]` 单事务，初始房间固定 DISABLED，拒绝客户端 `status`/`layout_config` 与默认规则布局。
3. 批准独立周计划 PUT、闭馆 GET/POST、统一分页与 `DUPLICATE_RESOURCE`/`STALE_WRITE`/`ACTIVE_RESERVATION_CONFLICT` 白名单扩展，冲突明细最多 10 条并返回完整冲突总数。
4. 房间/座位锁内逐字段 `expected` 比较且不增加版本列；学生限制仅目标 STUDENT、`restricted_until` 严格晚于锁后当前时间或为 null，使用 `expected_updated_at`；管理写预留事务局部操作者与原因，不建审计触发器、不写 `audit_logs`。
5. M6.1 的 `ui` 必测仅执行既有页面真实浏览器回归烟测，保留真实截图和视口信息，不建设管理端页面。
本次修订仅落实用户四项限定要求，不新增范围或待决策事项。

---

## 基线与依赖
分支 `feat/m6.1-admin-backend` 由已同步的 develop 提交 `ac5f4677092dc2908fc5e98d85d87d7a68f12229` 经 `task.py create` 创建；M5.1～M5.4 已验收归档，无其他活动任务。后端基线为 `backend/tests` 76 项真实数据库/接口测试；前端为 Vue 3.5.43、vue-router 4.6.5、Vite 7.3.6、TypeScript 5.9.3，20 个测试套件 101 项（round-02 原有 89 项加 M5.3 新增 12 项），`package-lock.json` 不变。测试库基线为 9 张表：`users=302`（学生 300、管理员 2、受限 60）、`study_rooms=5`、`seats=216`（维修 4）、`room_schedules=35`、`room_closures=0`、`reservations=10000`（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、`violations=800`、`audit_logs=0`、`sessions=0`；既有约束为两条 GiST 排斥约束与 06_triggers 状态/更新时间触发器，无审计触发器。依据为 `docs/requirements.md` R03–R10、`docs/acceptance.md` A14/A15、路线图 `docs/superpowers/plans/2026-12-21-quietseat.md`、`docs/design.md`、M6 交接 README/Contract/Acceptance 与实际走查的 QuietSeat-M6 原型；实施技能按执行手册路由：计划 writing-plans，业务代码 tdd/test-driven-development，故障 systematic-debugging，真实浏览器烟测 ego-browser（先读 SKILL.md），交付前 code-review；不新增或升级依赖。

## 文件与权限
本计划阶段只创建任务材料 `docs/tasks/active/M6.1/` 与计划文件，未修改业务源码、DDL、Harness、Hooks 或历史证据，未启动服务、连接或写入数据库、安装依赖、提交或推送。用户已批准后续实施阶段的数据库与测试授权，范围严格限于 `127.0.0.1:5432/quietseat_test`：允许使用带唯一标记的临时管理员、学生、会话、房间、周计划、座位、闭馆、预约、违约及限制夹具执行真实写入、并发验证、完整回归与清理；允许独立数据库连接、同步屏障、受控测试时钟、测试专用同步钩子（仅测试代码）及按临时用户范围的过期处理；允许临时启动仅监听回环地址的 PostgreSQL、测试档案 uvicorn、Vite 与真实浏览器回归烟测。实施阶段允许新增 `backend/app/api/admin.py`、`backend/app/services/admin.py`、`backend/app/repositories/admin.py`、`backend/tests/test_admin.py`、`backend/tests/test_admin_concurrency.py`，有限修改 `backend/app/main.py`（挂载管理路由与 AdminError 处理器）、`docs/design.md`、`README.md`、`docs/README.md` 中管理接口、错误码与并发说明，以及 `docs/tasks/active/M6.1/` 任务材料与证据；除经授权的最小兼容修正外不修改学生预约/房间/认证业务语义，不改 `database/`、DDL、`backend/app/services/expiry.py、backend/app/repositories/expiry.py 与过期函数、`frontend/`、`scripts/`、`AGENTS.md`、`docs/harness.md`、`docs/tasks/archive/`、`docs/evidence/`、`config/`、`package-lock.json`、Git 配置或项目 Hooks。

实施结束后停止临时进程、删除临时脚本并逆依赖清理临时数据，核对 9 表基线与序列未回退。严格禁止修改既有演示账号、房间、座位、预约、违约、受限用户或演示快照，禁止全库 `process_expired_reservations` 扫描、启用周期任务、清库、TRUNCATE、重置序列、执行 DDL/触发器/结构变更、修改系统时间、访问其他数据库、修改前端/Harness/Git Hooks/历史封存材料、新增或升级依赖，或把临时凭据、会话和令牌写入文件、日志、截图或证据；若权限不足或发现需要数据库结构/前端契约变更，立即停止报告，不自行扩大权限。

## 顺序步骤
1. 核对 `require_admin`、学生预约锁序、数据库约束/触发器、现有 76 项后端与 101 项前端基线及 M6 交接契约，冻结接口字段、错误码与批准决策。
2. 先编写管理鉴权失败反例：路由枚举的匿名/过期/停用/学生/受限学生 401/403、伪造 operator_id/role、未知字段与越权无写入。
3. 先编写空间与冲突失败反例：重复位置/座号/坐标、负坐标、非法旋转、重复星期、结束早于开始、旧值不匹配、未来同星期计划冲突、座位恢复与停用语义。
4. 先编写真实数据库并发失败反例：独立连接加同步屏障覆盖同座维修、计划缩短、闭馆的学生先提交、维护先提交、维护回滚、expected 竞争、重复闭馆与并行合法闭馆。
5. 先编写管理取消后重新抢座及锁等待时间边界失败反例：取消前维修被拒、取消后乙重订再拒绝、等待跨截止/签到/终态/限制失效重判。
6. 挂载 `/api/admin/*` 路由与 `AdminError` 处理，复用 `require_admin` 并实现管理鉴权、字段白名单、同源写防护与非空白原因校验。
7. 实现房间/座位读取、空间嵌套创建、房间 PATCH、座位 PATCH，落实座位停用/维修冲突检查与恢复语义、expected 锁内比较与错误映射。
8. 实现周计划 PUT、闭馆查询与创建，按房间锁、全部未来同星期日期检查、并集闭馆冲突、相同闭馆重复与不同合法闭馆更新。
9. 实现学生列表、限制/解除锁用户行与锁后当前时间/expected_updated_at 校验，以及预约查询稳定分页。
10. 实现管理取消短事务：锁预约后重新取当前时间，落实截止/已签到/终态/重复幂等与拒绝语义，并在服务入口统一采样锁后时间。
11. 在统一管理写事务入口设置事务局部操作者与原因上下文，确认不创建审计触发器、不写 audit_logs、不改 database/ 结构。
12. 运行新增目标 pytest、真实数据库并发与反例测试，断言等待/提交顺序/HTTP 结果与独立连接对账，确认失败反例转为通过且无死锁挂起。
13. 运行完整后端 76 项加新增回归、静态检查、前端 101 项与类型/生产构建，并用真实浏览器对既有页面做只读烟测截图。
14. 核对临时夹具逆依赖清理、九表基线与序列未回退，检查差异、敏感信息、文档与权限范围，确认无越界文件。
## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 枚举全部 `/api/admin/*` 路由与方法，匿名、过期、停用、学生、受限学生分别返回 401/403 且无写入；有效管理员按矩阵成功；伪造 operator_id/role、未知字段、越权更新角色或密码被拒绝；鉴权先于对象存在性检查，响应不含密码摘要、令牌、SQL、堆栈或他人敏感数据；同源写防护拒绝跨站 Origin | api、db、人工复核 |
| AC02 | POST rooms 事务创建 DISABLED 房间、真实坐标初始座位与周计划，201 后可查询、可配置、可启用；重复楼宇楼层名称、座号、坐标、负坐标、非法旋转、重复星期、结束早于开始、非法字段整笔回滚无残余；停用房间仍可管理；PATCH rooms/seats 字段白名单与 expected 锁内比较正确，STALE_WRITE 返回白名单 current 值 | api、db、人工复核 |
| AC03 | A14 非并发：对 BOOKED 与 CHECKED_IN 分别验证座位维修/停用（受影响者 409 ACTIVE_RESERVATION_CONFLICT，total 与最多 10 条明细，原值完整）、座位恢复（从 MAINTENANCE/DISABLED 恢复 ACTIVE 不误拒且保留历史记录，恢复后按新状态可预约）、房间停用、周计划缩短/移除（检查全部受影响上海星期的未来其他周同星期预约，新增未来同星期冲突必须拒绝；不同星期、其他房间及恰好相邻边界不受影响）、闭馆（仅按其区间相交检查，单次闭馆不影响下一周同星期，并集冲突与边界相等通过）；待签到经管理取消后重试成功，已签到不可管理取消 | api、db、人工复核 |
| AC04 | A14 并发：真实 PostgreSQL 独立连接加同步屏障，对同座维修、缩短计划、临时闭馆分别覆盖学生先提交（维护等待后 409，1 条有效预约，配置不变）、维护先提交（学生等待后收到既有业务拒绝，配置生效且无冲突有效预约）、维护回滚（学生重新读取后合法成功，原配置保留且无成功审计）；两管理员并发按操作语义断言：座位状态/周计划修改使用 expected 时一方成功另一方 STALE_WRITE 且首值保留，完全相同闭馆新增一方成功另一方 DUPLICATE_RESOURCE，不同且合法闭馆新增允许分别成功且重叠区间按并集检查；记录锁等待、提交顺序、HTTP 结果与独立连接对账，座位异常/房间停用/缺计划/越开放边界/命中闭馆行数均为 0，无死锁挂起 | db、api、人工复核 |
| AC05 | 学生限制/解除：仅目标 STUDENT 可操作，管理员/不存在目标隐藏；restricted_until 未来或 null、过去/当前时间被拒；expected_updated_at 旧值返回 STALE_WRITE；等待锁期间 restricted_until 到期或行更新时锁后重新取得当前时间与行值，未来时间校验和 expected_updated_at 不使用请求前快照；并发限制与创建屏障中学生先提交则预约保留、限制先提交则创建 403 ACCOUNT_RESTRICTED；同一学生并发两次限制仅一个成功；解除不删除违约，重复过期扫描旧违约不再次限制，未授权字段不变 | api、db、人工复核 |
| AC06 | 预约查询按 date/room_id/seat_id/status/user_id/q 过滤，空结果 total=0，行与总数同快照，按 id 稳定分页；管理取消必须非空白 reason、expected_status=BOOKED，仅 BOOKED 且锁后 now<start+15min 可取消，已签到/终态/过期待结算返回明确 409，重复取消返回原记录且不覆盖首次 cancel_reason/cancelled_at，签到与管理取消并发屏障仅一个合法转换生效，不触发全库扫描；自动化反例覆盖学生甲预约成功→管理员维修被拒→管理员取消甲→学生乙重新预约成功→管理员再次确认维修仍被拒，独立查询确认乙预约完整保留、座位 ACTIVE、无错误维护写入；管理取消在截止前发起但等待锁跨截止/等待期签到/终态必须按锁后时间和状态重新判定拒绝 | api、db、人工复核 |
| AC07 | 管理写服务统一预留事务内服务端 operator_id 与 reason 上下文并把事务作用域隔离，写判定在取得目标锁后重新采样当前时间与行状态，不依赖锁前的过期或截止结论；管理操作不创建审计触发器、不写 audit_logs、不修改 database/ 结构；M6.2 可直接在该入口接入触发器 | static、db、人工复核 |
| AC08 | 管理接口、错误码、冲突明细、锁顺序、权限白名单、事务上下文与 M6.1/M6.2/M6.3 切分同步到设计文档；改动仅限计划允许文件，无 DDL、前端、Harness、Hooks、依赖锁文件、历史证据或凭据残留 | static、人工复核 |
| AC09 | 既有后端 76 项测试、新增管理/并发测试、静态检查、前端 20 套件 101 项测试、类型检查与生产构建全部通过；报告写明 M5 基线 76/101 来源、新增数、跳过数与真实/模拟边界，未删除旧测试、package-lock 不变 | regression、static、build、人工复核 |
| AC10 | M6.1 不改前端；用真实浏览器打开既有登录/首页/管理员占位页面完成只读回归烟测，页面可访问、无未处理控制台错误、既有接口响应正常并保存真实 PNG 截图与视口指标，M6 管理界面交互明确留到 M6.3 | ui、人工复核 |
| AC11 | 真实数据库测试仅使用 quietseat_test 带唯一标记的临时管理员/学生/房间/座位/计划/闭馆/预约/会话夹具；结束后逆依赖清理，九表计数与演示快照一致、序列未回退未重置、audit_logs 保持基线 0，未修改演示数据或执行清库/DDL | db、regression、人工复核 |

## 停止条件
本任务必测项为 api、build、db、regression、static、ui。static、build、regression 由 Harness 固定入口采集；api、db 为人工类证据，须将真实数据库断言、独立连接屏障并发日志、HTTP 状态与对账查询、脱敏请求记录、回归和清理结果放入本轮缓存原始目录后经 `task.py collect` 导入；ui 证据须为当前既有页面的真实 PNG/JPEG 截图并记录视口和实际尺寸。按 testing 开轮次，依次完成固定项与人工联调、collect、preflight、verify、review 后停在 ACCEPTANCE；review.md 为每条含人工复核的 AC 写独立依据行。未获用户明确批准不得 start 或实施，未获明确验收不得 accept、commit、push、archive，也不得进入 M6.2 或 M6.3。若出现鉴权绕过或敏感泄露、锁协议需要改变学生/数据库契约、真实并发出现非法重叠或死锁挂起、已有 76/101 回归失败、临时夹具或基线污染、需要 DDL/前端/Harness/依赖变更或证据不可复现，立即保留现场并 fail 或 block，不放宽断言、不将顺序请求或历史结果冒充本轮并发实测。
