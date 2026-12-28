# 本轮验收

## 环境与变更
沿用既有 psycopg、fastapi、httpx、pytest、python-dotenv，未新增依赖。新增 database/05_functions.sql、backend/app/api/rooms.py、backend/app/services/rooms.py、backend/app/repositories/rooms.py、backend/tests/test_rooms.py，修改 database/init.sql 引入 05_functions.sql、backend/app/main.py 挂载房间路由与房间错误处理、database/README.md、README.md、docs/design.md 及本项任务材料。数据库仅在 127.0.0.1:5432 的 quietseat_test 执行 05_functions.sql 创建 get_available_seats，并写入清理本轮带唯一标记的临时房间、座位、周计划、闭馆、预约、账号与会话测试行；未修改既有表结构与排斥约束、未清库、未改动演示数据、未重置自增序列；凭据仅经临时进程环境变量传入，未落盘、未打印。本轮开始时本地 PostgreSQL 服务未运行，已使用既有安装的 pg_ctl 启动同一数据目录后完成验证，未修改系统服务配置。

## 实测结果
- AC01：get_available_seats 已由 05_functions.sql 定义并纳入 init.sql 顺序；返回 seat_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet 且按 seat_number 排序；临时场景验证 BOOKED 与 CHECKED_IN 预约、维修、停用、闭馆、未开放、跨日、逆序与停用房间均不可选，相邻时段释放；演示房间 2026-12-28 14:00-15:00 可用 48，开放外、跨日与逆序为 0（见 logs/rooms-db.txt、logs/regression.txt）。
- AC02：未登录访问房间接口返回 401；登录后 GET /api/rooms 返回 items 与 total、周计划与可选时间可用数量；详情含 layout_config 与开放计划；/schedule 返回房间周开放计划；缺少或非法时间参数返回 422 VALIDATION_ERROR，不存在或停用房间返回 404 NOT_FOUND（见 logs/rooms-api.txt、logs/regression.txt）。
- AC03：布局接口返回座位布局字段、status、available 与 available_count，可用集合与 get_available_seats 一致；临时场景 14:00-15:00 仅 A03 可选、相邻 15:00-16:00 释放 A01 与 A02 与 A03、电源与靠窗与安静筛选数量与 SQL 一致且闭馆和未开放为 0；回环演示房间列表、布局与可用数量均为 48，筛选 has_power、is_window、is_quiet 分别为 23、7、16 与 SQL 一致（见 logs/rooms-db.txt、logs/rooms-api.txt）。
- AC04：接口响应与日志仅含房间、座位与可用字段，测试断言座位字段白名单并确认临时预约账号不在任何响应中，无 user_id、会话令牌或原始 SQL 异常（见 logs/regression.txt、logs/rooms-api.txt）。
- AC05：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；临时数据无残留，自增序列正常增长未重置，未改动既有表结构与约束（见 logs/rooms-db.txt）。
- AC06：05_functions.sql 纳入 init.sql 顺序，database/README、README 与设计文档的函数和房间接口说明已同步且无真实凭据；static 与 regression 通过（见 logs/static.txt、logs/regression.txt）。

## UI 联调
本项为数据库函数与后端房间只读接口，前端空间探索与选座交互属于 M5，本项没有用户可见前端改动，未做真实浏览器业务流程联调；按计划仅以回环 uvicorn 与 Vite 代理复核房间接口。

## 回归与风险
static 通过（工程检查 295 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 52 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；init.sql 新增引入顺序经静态检查与已有库实际应用验证，未新建空库完整重跑初始化（属于 M1.2 与 M9.2 覆盖范围）；函数仅应用于 quietseat_test，其他已有库需按 database/README 单独应用 05_functions.sql；房间只读接口要求已登录会话，设施筛选为精确匹配布尔条件；本轮开始时本地 PostgreSQL 服务未运行，验证前用既有 pg_ctl 启动后保持运行。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_rooms.py 与完整 pytest；查看本轮 logs/rooms-db.txt、logs/rooms-api.txt、logs/static.txt 与 logs/regression.txt，并可只读查询 quietseat_test 中 get_available_seats 存在、演示计数与临时标记为 0。
