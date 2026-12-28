# 本轮验收

## 环境与变更
沿用既有依赖，未新增包。新增 database/06_triggers.sql 与 backend/tests/test_triggers.py；修改 database/init.sql 在 05_functions.sql 后引入 06_triggers.sql，更新 database/README.md、docs/design.md、README.md 与本项任务材料；未修改既有表结构、CHECK 与排斥约束、05_functions.sql、业务服务、认证、房间、预约接口响应、前端、Harness 与旧证据。数据库仅在 127.0.0.1:5432 的 quietseat_test 应用 06_triggers.sql 创建三个触发器与两个函数，并创建清理本轮带唯一标记的临时用户、房间、座位与预约测试行，未改动演示数据、未重置序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：合法转换 BOOKED→CHECKED_IN、BOOKED→CANCELLED、BOOKED→NO_SHOW、CHECKED_IN→COMPLETED 与非终态同状态更新成功；BOOKED→COMPLETED、CHECKED_IN→BOOKED、CHECKED_IN→CANCELLED、CHECKED_IN→NO_SHOW 以及 COMPLETED、CANCELLED、NO_SHOW 终态回退均被 check_violation 拒绝且原行状态与时间戳不变；终态行修改 cancel_reason 或 updated_at 同样被拒绝，覆盖 A11 的终态回退要求（见 logs/triggers-db.txt、logs/regression.txt）。
- AC02：reservations 在 UPDATE 未显式改变 updated_at 时自动更新为当前时间并大于原值，显式指定 updated_at 的取消更新保留受控时间值；users 的 UPDATE 未显式指定时自动更新、显式指定时保留；合法业务更新结果不受影响（见 logs/triggers-db.txt）。
- AC03：database/06_triggers.sql 定义 guard_reservation_transition、set_updated_at 与三个触发器并已应用于 quietseat_test，init.sql 在 05_functions.sql 后引入 06_triggers.sql；数据库说明、设计与 README 已同步且无真实凭据，工程检查 355 个文件通过（见 logs/triggers-db.txt、logs/static.txt）。
- AC04：完整后端 pytest 76 passed，M4.1～M4.3 的创建、取消、签到、签退、重复请求幂等、到期结算与违约限制测试以及既有认证、房间、健康测试在触发器启用后全部通过（见 logs/regression.txt）。
- AC05：回环 uvicorn 经 Vite 代理复核健康 200、登录 200、创建 201、取消 200、重复取消 200 响应不变、第二张创建 201、13:50 签到 200、14:30 签退 200、已完成取消 409 RESERVATION_STATE_CONFLICT，数据库终态为 CANCELLED 与 COMPLETED；清理后 users=302、reservations=10000，进程停止且端口释放（见 logs/trigger-api.txt）。
- AC06：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、violations=800、restricted_users=60、audit_logs=0、sessions=0，序列正常增长未重置；static 与 regression 通过，改动限于计划允许文件（见 logs/triggers-db.txt、logs/static.txt、logs/regression.txt）。

## UI 联调
本项仅涉及数据库触发器、测试与文档，无前端或接口响应变化，未做真实浏览器业务流程联调；按计划以回环 uvicorn 与 Vite 代理复核既有预约接口主流程在触发器启用后符合契约。

## 回归与风险
static 通过（工程检查 355 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 76 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD；终态行拒绝任何 UPDATE，后续如需修正终态数据只能在明确授权的运维流程中处理，M6 审计触发器将在同一文件扩展；完整回归耗时约 128 秒；触发器只应用于 quietseat_test，其他已有库需按 database/README 单独执行 06_triggers.sql。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_triggers.py 与完整 pytest；查看本轮 logs/triggers-db.txt、logs/trigger-api.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中三个触发器存在、演示状态分布、violations=800、受限用户 60 与临时标记为 0。
