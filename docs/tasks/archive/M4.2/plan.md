# M4.2 · 预约接口与幂等状态响应

## 建设背景
M4.1 已交付预约核心服务与数据访问：规则校验、固定锁序、额度核算、排斥约束映射与重复动作幂等均经服务层测试验证，但尚无 HTTP 路由，前端与契约测试无法调用。设计已约定 POST /api/reservations 创建、GET /api/reservations 与详情、cancel、check-in、check-out 动作接口，以及 401、403、404、409、422 与 code、message 错误体；M4.2 需要把服务层安全暴露为认证接口并证明重复请求不改变终态。

## 建设目标
为认证用户提供预约创建、本人列表与详情、取消、签到和签退接口，重复请求不改变终态。

## 预期成果
新增 backend/app/api/reservations.py 与 backend/tests/test_reservations_api.py，并在 backend/app/main.py 挂载预约路由与预约错误处理：未登录 401；POST /api/reservations 成功 201 返回预约表示，规则不符 422、账号停用或受限 403、冲突与额度 409；GET /api/reservations 分页返回本人 items 与 total，详情与动作仅允许本人记录，他人统一 404；取消、签到、签退调用带状态与时间条件的服务更新，重复动作返回 200 当前记录且不改变终态与首次时间戳，跨状态动作 409。补充列表分页能力且保持 M4.1 服务行为与测试不变；同步设计与 README 接口说明。

## 实施方案
影响范围限于后端预约接口、最小分页访问补充、对应测试与文档说明；不修改数据库表结构、约束、函数、触发器、M4.1 规则与锁序语义、现有认证与房间接口、前端、依赖或 Harness。
- 路由与身份：app/api/reservations.py 全部接口要求已登录会话，操作人取自当前用户依赖，路由不接收客户端传入的用户标识；数据库配置档复用现有依赖；服务端当前时间通过可覆盖依赖提供，默认取真实 UTC 时间，客户端不能指定签到、签退或取消时间。
- 创建接口：POST /api/reservations 请求体包含 seat_id、start_time、end_time，禁止额外字段，时间解析为带偏移 ISO 8601 后交服务校验，不带偏移由服务按规则拒绝；成功返回 201 与预约表示（id、seat_id、start_time、end_time、status、check_in_time、check_out_time、cancelled_at、cancel_reason、created_at、updated_at，不返回 user_id 等内部字段）；规则错误 422 INVALID_RESERVATION，停用或限制 403 ACCOUNT_DISABLED 或 ACCOUNT_RESTRICTED，座位冲突、用户冲突与额度 409 SEAT_TIME_CONFLICT、USER_TIME_CONFLICT、DAILY_QUOTA_EXCEEDED。
- 列表与详情：GET /api/reservations 支持 page、page_size，默认第 1 页每页 20 条且上限 100，返回 items 与 total，仅含当前用户记录并按服务既有排序；GET /api/reservations/{id} 仅返回本人记录，他人或不存在统一 404 NOT_FOUND，不区分记录是否存在。
- 动作接口：POST /api/reservations/{id}/cancel、check-in、check-out 只调用 M4.1 条件更新服务并返回 200 预约表示；同一动作重复调用返回当前记录且不改状态与首次时间戳，跨状态动作返回 409 RESERVATION_STATE_CONFLICT，他人记录 404，未登录 401；不增加管理取消或到期结算。
- 错误处理与分页补充：在入口注册 ReservationError 处理器输出 code 与 message，不返回原始 SQL 或回溯；在预约数据访问与服务补充计数与 limit、offset 分页查询函数，保持 M4.1 既有函数签名与行为不变。
- 测试分层：backend/tests/test_reservations_api.py 以真实 quietseat_test 临时房间、座位、计划、闭馆、账号与预约数据，经 ASGI 客户端覆盖创建正反用例、错误码映射、分页、归属隐藏、取消与签到与签退全流程、重复动作幂等与跨状态冲突、他人操作 404、响应字段白名单与无敏感信息；通过覆盖服务端时间依赖验证签到窗口与提前签退边界，测试结束清理临时行并核对基线与序列不重置；M4.1 既有服务测试保持通过。

## 验收标准
成功条件为预约创建、本人列表与详情、取消、签到与签退接口在正反用例下状态码、响应字段与错误码符合设计，未登录 401、越权与不存在统一 404、规则错误 422、账号资格 403、冲突与状态 409；重复取消、签到、签退返回相同记录且数据库终态与首次时间戳不变；列表分页与归属过滤正确；测试后 quietseat_test 基线与序列符合口径；文档同步且静态、完整 pytest、前端构建与回环接口证据通过。具体判据见 AC01 至 AC06。前端预约页面属于 M5，本项不做真实浏览器业务流程联调，API 证据以回环服务经 Vite 代理复核完整接口流程。

## 风险与应对措施
- 状态被重复请求或并发改写：动作接口只调用带状态与时间条件的服务更新，测试断言重复动作返回相同记录且数据库状态与首次时间戳不变，跨状态动作返回 409。
- 身份或他人记录泄露：操作人只取自会话，请求禁止 user_id 等额外字段，列表与详情按本人过滤，越权统一 404，响应字段白名单并检查不含内部归属或敏感字段。
- 错误码与错误体不一致：服务领域异常集中映射为状态码与 code、message，参数解析错误沿用 VALIDATION_ERROR，响应与日志不出现原始 SQL 或回溯。
- 时间由客户端伪造或时区错误：接口不接受客户端时间作为服务端时钟，服务端时间依赖默认真实时钟并可被测试覆盖，时间参数必须带偏移。
- 分页补充破坏既有服务行为：只新增分页查询函数，不修改既有服务函数签名与排序，保留 M4.1 全部测试并在回归中验证。
- 临时数据残留污染演示库：临时房间、座位、计划、闭馆、预约、账号与会话带唯一标记，finally 按依赖顺序清理，结束核对 9 表行数与 M2 基线一致，允许自增序列正常增长且禁止重置；禁止改表结构、清库、改演示数据。
- 环境缺失：真实数据库用例需要临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；不修改持久环境配置。

## 待决策事项
确认预约接口响应与幂等口径：创建成功返回 201 与预约表示且不返回 user_id 等内部字段；列表默认 page 1、page_size 20、上限 100 并返回 items 与 total；重复取消、签到、签退返回 200 当前记录且不改变终态与首次时间戳，跨状态动作返回 409 RESERVATION_STATE_CONFLICT，他人记录与不存在统一 404 NOT_FOUND。

---

## 基线与依赖
分支 feat/m4.2-reservation-api，由已同步的 develop 提交 d654542 经 task.py create 创建；M4.1 已验收、合入、发布并归档，M4.3 与 M4.4 尚未开始。quietseat_test 含 9 张表、两条命名排斥约束、get_available_seats 函数、5 间房、35 条周计划、216 座、302 账号、10000 条预约与 800 条违约，sessions 为空；后端已有认证当前用户依赖、预约服务与数据访问（tests/test_reservations.py 6 项）及房间接口。项目 .venv 已有 fastapi、httpx、pytest、psycopg、python-dotenv，无需新依赖。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
本计划阶段未连接数据库、未写入数据、未修改环境配置。实施阶段仅允许新增 backend/app/api/reservations.py、backend/tests/test_reservations_api.py，修改 backend/app/main.py 挂载预约路由与错误处理、backend/app/services/reservations.py 与 backend/app/repositories/reservations.py 仅补充分页查询、更新 docs/design.md 与 README.md 的预约接口说明，以及写入 docs/tasks/active/M4.2/ 本项材料与 evidence/round-NN 证据。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：创建并清理本轮带唯一标记的临时房间、座位、周计划、闭馆、预约、账号与会话测试行；结束时核对业务数据与 9 表行数同基线一致，允许自增序列正常增长且不重置；禁止修改既有表结构、排斥约束、函数、清库、修改或删除演示数据、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不安装或升级依赖，不修改 Harness、scripts、前端、数据库脚本与旧证据。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对设计接口契约、M4.1 服务错误码与重复幂等语义，确定路由、请求响应字段、分页与状态码口径。
2. 先编写 backend/tests/test_reservations_api.py 的未登录、创建、列表与详情失败用例，确认未实现前失败。
3. 在预约数据访问与服务补充计数与 limit、offset 分页查询函数，保持 M4.1 既有服务函数与测试不变。
4. 实现 app/api/reservations.py 的创建、本人列表与详情路由、请求模型与服务端时间依赖，并在入口挂载与注册预约错误处理。
5. 实现取消、签到与签退动作路由，复用带状态与时间条件的服务更新并返回统一预约表示。
6. 补充接口用例覆盖错误映射、分页、归属隐藏、重复动作幂等、跨状态冲突、他人操作 404 与响应无敏感字段。
7. 在 quietseat_test 运行预约服务与接口测试，核对全生命周期状态、数据库行与首次时间戳一致。
8. 核对测试前后 9 表行数与演示快照一致、临时数据清理且序列未重置。
9. 更新 docs/design.md 与 README 的预约接口说明，复核既有认证、房间与健康接口无回归。
10. 以回环服务经 Vite 代理复核完整预约接口流程与幂等响应，并复查改动范围与敏感信息残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 未登录访问预约接口返回 401；创建接口禁止额外字段，带偏移时间成功 201 返回预约表示且不含 user_id 等内部字段；规则错误 422 INVALID_RESERVATION，停用或受限 403 ACCOUNT_DISABLED 或 ACCOUNT_RESTRICTED，座位与用户冲突及额度 409 SEAT_TIME_CONFLICT、USER_TIME_CONFLICT、DAILY_QUOTA_EXCEEDED | db、api、regression、人工复核 |
| AC02 | 本人列表按 page、page_size 分页返回 items 与 total 且仅含当前用户记录，非法分页参数 422；详情仅本人可见，他人或不存在统一 404 NOT_FOUND | db、api、regression、人工复核 |
| AC03 | 取消、签到、签退以带状态与时间条件更新执行，重复相同动作返回 200 相同记录且数据库状态与首次时间戳不变，跨状态动作 409 RESERVATION_STATE_CONFLICT，他人操作 404，客户端不能指定服务端时间 | db、api、regression、人工复核 |
| AC04 | 创建到取消、签到、提前签退全流程状态码、响应字段与状态转换符合设计，完成后的余段可被他人重订；响应与日志不含原始 SQL、回溯、密码摘要或会话令牌 | db、api、regression、人工复核 |
| AC05 | 回环服务经 Vite 代理完成登录、创建 201、列表、详情、取消、重复取消 200、非法动作 409、签到与签退 200 及重复 200、他人 404、未登录 401，响应与数据库状态一致且进程与临时数据清理 | api、人工复核 |
| AC06 | 真实数据库用例仅创建并清理本轮临时行，执行前后 9 表行数与演示快照一致且无残留，自增序列正常增长且未重置；设计与 README 预约接口说明同步；工程检查、完整 pytest 与前端构建回归通过，M4.1 服务测试保持通过 | static、regression、db、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实际数据库操作仅在 quietseat_test 进行，若出现错误码或状态码不符、重复动作改动终态或时间戳、越权可访问、响应泄露内部字段或 SQL、分页或序列异常、临时数据残留或需要修改表结构与演示数据，立即保留现场并 block 或 fail，不放宽断言。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；前端预约页面属于 M5，本项不做真实浏览器业务流程联调，API 层以回环服务与 Vite 代理复核。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M4.3 或启动 Harness 改造。
