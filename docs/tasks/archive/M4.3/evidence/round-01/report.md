# 本轮验收

## 环境与变更
沿用既有依赖，未新增包。修改 database/05_functions.sql 增加 calculate_study_minutes 与 process_expired_reservations 并应用于 quietseat_test；新增 backend/app/repositories/expiry.py、backend/app/services/expiry.py 与 backend/tests/test_expiry.py；修改 backend/app/services/reservations.py 在创建前按当前用户按需处理、backend/app/repositories/reservations.py 的 R05 已完成分钟改为调用 calculate_study_minutes、backend/app/main.py 的 lifespan 按 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 正整数启用周期任务；更新 database/README.md、docs/design.md、README.md 与本项任务材料；未修改既有表结构、排斥约束、认证、房间与预约接口响应、前端、Harness 与旧证据。凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：calculate_study_minutes 对提前签到、计划开始后签到、提前签退、超过计划结束、空值、负区间与秒级取整均返回预期整数分钟（13:55 签到 15:00 签退得 60）；R05 已完成分钟口径已改为调用该函数，M4.1 与 M4.2 既有测试在完整回归 72 passed 中保持通过（见 logs/expiry-db.txt、logs/regression.txt）。
- AC02：A10 过期结算通过：14:14:59 调用不计违约且预约仍 BOOKED；14:15:00 置 NO_SHOW、updated_at 为当前处理时间、违约 created_at 为开始后 15 分钟截止时刻、type 为 NO_SHOW 且每预约仅一条，14:16 重复扫描计数为 0 且时间戳不变；CHECKED_IN 在 16:59:59 不变，17:00 结算 COMPLETED 且 check_out_time 为计划结束时间、学习分钟为 180，重复扫描无新增（见 logs/expiry-db.txt）。
- AC03：A12 通过：35 天前窗口外旧违约不计入；第 3 次窗口内违约设置 restricted_until 为违约时间加 7 天；重复扫描不重复写入或变更限制；限制期内新增违约不提前重置限制；限制期内创建预约返回 ACCOUNT_RESTRICTED，限制过期后预约成功。管理员解除与原因审计明确由 M6 与 A15 覆盖（见 logs/expiry-db.txt、logs/regression.txt）。
- AC04：创建预约前按当前用户范围处理过期记录并影响额度与限制判断；periodic_expiry 按注入时钟调用两次后由停止事件退出，处理异常记录日志后继续并在第二次正常停止；configured_interval 对未配置、空值、0、负数与非数字返回空，对正整数返回解析值；回环验证未启用周期任务（见 logs/expiry-db.txt、logs/expiry-api.txt、logs/regression.txt）。
- AC05：05_functions.sql 已包含三个函数并应用于 quietseat_test，数据库说明、设计与 README 已同步且无真实凭据；回环 uvicorn 经 Vite 代理复核健康 200、登录 200、受控时钟创建 201 触发按需过期处理、原过期预约详情 NO_SHOW 且违约时间为 08:15、列表 total=2，清理后 users=302、reservations=10000、violations=800（见 logs/expiry-db.txt、logs/expiry-api.txt、logs/static.txt）。
- AC06：执行后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、violations=800、restricted_users=60、audit_logs=0、sessions=0，序列正常增长未重置；static 与 regression 通过，改动限于计划允许文件及下述函数范围参数扩展（见 logs/expiry-db.txt、logs/static.txt、logs/regression.txt）。

## 事故披露与修复
首轮测试直接以全量范围在受控未来时间调用过期函数，误改 quietseat_test 演示基线：2026-12-25 的 300 条 BOOKED 被置为 NO_SHOW 并新增 300 条违约、100 条 CHECKED_IN 被结算为 COMPLETED，23 个用户 restricted_until 及对应 updated_at 被改写。发现后立即只读评估，备份受影响行，按 M2.2 确定性计划在单事务中恢复状态、check_out_time、restricted_until 与原始 updated_at 公共值并删除多余 300 条违约；恢复后状态分布、违约 800、受限 60、updated_at 分组与 A05 PASS 均与基线一致。随后为 process_expired_reservations 增加可选 p_user_id 范围参数（默认 NULL 保持全量扫描）：按需处理只处理当前用户，测试只使用该用户范围，周期全量扫描默认关闭。重新应用函数并重跑完整 pytest 72 passed，演示基线保持不变。该参数是对计划中函数签名的向后兼容扩展，请验收时一并审阅。

## UI 联调
本项为数据库函数与过期服务任务，无用户可见前端改动，未做真实浏览器业务流程联调；按计划以回环 uvicorn 与 Vite 代理复核既有 API 与受控时钟下按需过期处理。

## 回归与风险
static 通过（工程检查 343 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 72 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD；周期任务默认关闭，只有显式配置正整数环境变量时启用，生产启用前需确认目标库不是需保留的演示快照；演示数据日期固定，对演示库执行全量过期扫描会按当前时间改写记录；A12 管理员解除与审计属于 M6/A15；R05 已完成分钟由原来的精确分钟改为整数向下取整，在秒级非整分钟完成时会产生至多 1 分钟差异，已按决策口径统一并保留全部既有测试；本轮发生演示数据误改并按确定性计划恢复，详见事故披露。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_expiry.py 与完整 pytest；查看本轮 logs/expiry-db.txt、logs/expiry-api.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中演示状态分布、violations=800、受限用户 60、临时标记为 0 与 A05 基线 PASS。
