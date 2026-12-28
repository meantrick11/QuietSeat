# 本轮验收

## 环境与变更
沿用既有 psycopg、fastapi、httpx、pytest、python-dotenv，未新增依赖。新增 backend/app/services/reservations.py、backend/app/repositories/reservations.py 与 backend/tests/test_reservations.py，更新 docs/design.md 的预约服务约定与本项任务材料；未修改任何 HTTP 路由、数据库表结构、排斥约束、函数实现、认证与房间功能、前端、Harness 与旧证据。数据库仅在 127.0.0.1:5432 的 quietseat_test 创建并清理本轮带唯一标记的临时房间、座位、周计划、闭馆、预约与账号测试行，未改动演示数据、未重置自增序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：A08 正反用例通过：当天 11:00-12:00 与第 6 天 10:00-11:00、30 分钟、4 小时与闭馆相邻时段创建成功；当天过去时段、第 7 天、跨日、4.5 小时、零时长、未对齐、超出开放时间、未开放周末、闭馆重叠、维修座位、停用房间与停用或受限账号均拒绝且不写入；非法请求后预约行数仅等于合法创建数（见 logs/reservations-db.txt、logs/regression.txt）。
- AC02：A09 与 R05 用例通过：创建依次对用户 FOR UPDATE、房间与座位 FOR SHARE 加锁；4+4 小时后再加 30 分钟返回 DAILY_QUOTA_EXCEEDED，取消一条后重试成功；同座冲突映射 SEAT_TIME_CONFLICT、同用户冲突映射 USER_TIME_CONFLICT，冲突后无部分提交、行数不变；已完成按实际 60 分钟计、已取消与违约不计入额度（见 logs/reservations-db.txt）。
- AC03：A10 通过：14:00-17:00 预约在 13:49:59 拒绝、13:50 成功、14:14:59 成功、14:15 拒绝；重复签到返回相同记录，状态与 check_in_time 保持首次值不变（见 logs/reservations-db.txt）。
- AC04：A11 通过：13:55 签到后 15:00 提前结束为 COMPLETED，按实际到离场与计划区间计算为 60 分钟，重复结束与已完成后取消均不改变终态与首次时间戳；完成后 15:30-16:30 座位可用，他人重订成功且再次查询不可用；到期结算与非法回退由 M4.3 与 M4.4 覆盖（见 logs/reservations-db.txt）。
- AC05：归属与状态冲突通过：本人列表与详情可见，他人查看、取消、签到与结束均返回 404 NOT_FOUND 且原记录不变；BOOKED 取消过晚、已完成取消、BOOKED 直接结束、已取消签到均返回 409 RESERVATION_STATE_CONFLICT，错误不含原始 SQL（见 logs/reservations-db.txt、logs/regression.txt）。
- AC06：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，序列正常增长未重置；设计文档预约服务约定已同步；static 与 regression 通过；本项未新增路由，api 证据确认健康、认证与房间接口行为不变且 /api/reservations 仍为 404（见 logs/reservations-db.txt、logs/api-regression.txt、logs/static.txt、logs/regression.txt）。

## UI 联调
本项为后端预约服务与数据访问层任务，不新增 HTTP 路由，没有用户可见前端改动，未做真实浏览器业务流程联调；按计划仅以回环 uvicorn 与 Vite 代理复核既有健康、认证与房间接口无回归。

## 回归与风险
static 通过（工程检查 318 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 61 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；预约 HTTP 路由、到期自动结算与限制触发、终态非法回退触发器分别属于 M4.2、M4.3、M4.4，本项未覆盖；配额计算以浮点分钟累计，后续 M4.3 的 calculate_study_minutes 将与统计口径统一对账；测试过程中仅修正测试自身的闭馆时段与用户冲突座位选择，未放宽服务断言。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_reservations.py 与完整 pytest；查看本轮 logs/reservations-db.txt、logs/api-regression.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中临时用户与临时房间标记为 0 且 9 表行数与演示基线一致。
