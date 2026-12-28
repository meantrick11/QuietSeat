# 本轮验收

## 环境与变更
沿用既有依赖，未新增或升级任何包；未修改业务代码、数据库函数、表结构、约束、前端与 Harness。仅扩展 backend/tests/test_rooms.py 并写入本项任务材料；临时数据库操作仅限 quietseat_test 内带唯一标记的临时房间、座位、周计划、闭馆、预约、账号与会话，测试后已清理，未改动演示数据、未重置自增序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：7 个时间场景（有效、相邻、开放上午、闭馆相邻、闭馆重叠、开放外、未开放周末）与 12 组设施筛选组合共 84 组结果中，布局 available=true 座位号集合、列表 available_count、布局 available_count、可用接口数量与 get_available_seats 及筛选 SQL 和手工期望集合完全一致；BOOKED 与 CHECKED_IN 预约座位在重叠时段不可选、相邻时段释放，维修与停用座位在所有场景恒为不可选（见 logs/a07-db.txt、logs/a07-api.txt、logs/regression.txt）。
- AC02：列表 total 等于数据库启用房间数，page 与 page_size 切片与启用房间顺序一致；对全部启用房间与三组筛选，列表 available_count、布局 available_count 与 available=true 计数、可用接口数量及 SQL 计数一致，布局 total 等于筛选座位数（见 logs/a07-db.txt、logs/regression.txt）。
- AC03：房间列表、详情、开放计划、布局与可用数量响应顶层与嵌套字段满足白名单，无 user、student、session、token、password、hash、owner 等字段，响应不含预约学生用户名、姓名、会话令牌、原始 SQL 异常或回溯；错误响应仅含 code 与 message（见 logs/a07-db.txt、logs/regression.txt）。
- AC04：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；无临时数据残留，自增序列正常增长未重置（见 logs/a07-db.txt）。
- AC05：回环 uvicorn 经 Vite 代理完成登录与 3 时段乘 5 组设施切换，列表、布局、可用数量与 SQL 一致（有效与相邻 48，电源 23、靠窗 7、安静 16、电源+安静 8，开放外均为 0 且布局保留筛选座位总数），不存在房间 404 与错误体正确，进程停止并清理临时账号（见 logs/a07-api.txt）。
- AC06：未发现实现缺陷，无需修复业务代码；static 与 regression 通过（见 logs/static.txt、logs/regression.txt）。

## UI 联调
本项为验证任务，无用户可见前端改动，未做真实浏览器业务流程联调；仅以回环 uvicorn 与 Vite 代理复核房间接口的列表、布局、可用数量与 SQL 对账。

## 回归与风险
static 通过（工程检查 305 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 55 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；扩展后的矩阵测试耗时约 80 秒，完整回归与集成回归耗时相应增加；演示房间在所选时段无预约数据，预约与邻接的座位级差异由临时场景覆盖；本地 PostgreSQL 由上一轮启动后保持运行。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_rooms.py 与完整 pytest；查看本轮 logs/a07-db.txt、logs/a07-api.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中临时用户与临时房间标记为 0 且 9 表行数与演示基线一致。
