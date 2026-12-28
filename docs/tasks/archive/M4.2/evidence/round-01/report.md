# 本轮验收

## 环境与变更
沿用既有 FastAPI、httpx、pytest、psycopg 与 python-dotenv，未新增依赖。新增 backend/app/api/reservations.py 与 backend/tests/test_reservations_api.py，修改 backend/app/main.py 挂载预约路由与 ReservationError 错误处理，在 backend/app/services/reservations.py 与 backend/app/repositories/reservations.py 仅补充分页计数与 limit、offset 查询，更新 docs/design.md 与 README.md 的预约接口说明及本项任务材料；未修改数据库表结构、排斥约束、函数、M4.1 规则与锁序、认证与房间实现、前端、Harness 与旧证据。数据库仅在 127.0.0.1:5432 的 quietseat_test 创建并清理本轮带唯一标记的临时房间、座位、周计划、预约、账号与会话，未改动演示数据、未重置序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：未登录访问预约接口返回 401 UNAUTHENTICATED；创建成功返回 201 与约定预约表示，字段为 id、seat_id、start_time、end_time、status、check_in_time、check_out_time、cancelled_at、cancel_reason、created_at、updated_at 且无 user_id；额外 user_id 字段返回 422 VALIDATION_ERROR；无偏移时间、第 7 天、4.5 小时、闭馆重叠与维修座位返回 422 INVALID_RESERVATION；受限账号登录后创建返回 403 ACCOUNT_RESTRICTED（停用账号由认证层返回 401，ACCOUNT_DISABLED 由 M4.1 服务测试覆盖）；座位冲突、用户冲突与额度分别返回 409 SEAT_TIME_CONFLICT、USER_TIME_CONFLICT、DAILY_QUOTA_EXCEEDED（见 logs/reservation-api-db.txt、logs/reservation-api.txt、logs/regression.txt）。
- AC02：GET /api/reservations 返回 items 与 total，默认分页、page=1/2/3 与 page_size=2 切片与排序符合约定且仅含当前用户记录；page=0 与 page_size=101 返回 422 VALIDATION_ERROR；本人详情 200，他人与不存在详情均返回 404 NOT_FOUND 且不泄露存在（见 logs/reservation-api-db.txt、logs/reservation-api.txt）。
- AC03：取消、签到、签退均只调用 M4.1 条件更新服务；重复取消、重复签到与重复签退均返回 200 且响应及数据库终态与首次时间戳不变；跨状态动作（已取消签到、已签到取消、已完成取消与签到）返回 409 RESERVATION_STATE_CONFLICT；他人取消与签退返回 404；服务端当前时间由依赖提供，客户端无法指定（见 logs/reservation-api-db.txt、logs/reservation-api.txt）。
- AC04：创建到取消、签到 13:49:59 拒绝与 13:50 成功、14:30 提前签退与完成后余段被他人重订的全流程状态码、字段与状态转换符合设计；响应与日志不含原始 SQL、回溯、密码摘要、会话令牌或内部归属字段；M4.1 服务测试 6 项保持通过（见 logs/reservation-api-db.txt、logs/reservation-api.txt、logs/regression.txt）。
- AC05：回环 uvicorn 经 Vite 代理完成未登录 401、双账号登录、创建 201、列表与详情、取消与重复取消 200、已取消签到 409、他人 404、13:49:59 签到 409、13:50 签到 200、重复签到 200、14:30 签退 200、重复签退 200、已完成取消 409、他人重订余段 201，最终 actor total=2、other total=1，清理后 users=302、sessions=0，进程与端口释放（见 logs/reservation-api.txt）。
- AC06：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，序列正常增长未重置；设计与 README 预约接口说明已同步；static 与 regression 通过且 M4.1 服务测试保持通过（见 logs/reservation-api-db.txt、logs/static.txt、logs/regression.txt）。

## UI 联调
前端预约页面属于 M5，本项没有用户可见前端改动，未做真实浏览器业务流程联调；按计划以回环 uvicorn（test 配置档与时间依赖覆盖）经 Vite 代理复核完整预约接口流程与幂等响应。

## 回归与风险
static 通过（工程检查 330 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 65 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；回环证据使用 test 配置档与可覆盖时间依赖，生产默认使用真实 UTC 时间与 app 配置档；停用账号无法登录与建立会话，因此 ACCOUNT_DISABLED 只在服务层测试覆盖；管理取消、到期结算与终态触发器分别属于 M6、M4.3、M4.4；回归耗时因房间矩阵与接口用例约 112 秒；测试中修正了冲突用例的日期与配额选择及文档措辞，未放宽断言。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_reservations_api.py、tests/test_reservations.py 与完整 pytest；查看本轮 logs/reservation-api.txt、logs/reservation-api-db.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中临时用户与临时房间标记为 0 且 9 表行数与演示基线一致。
