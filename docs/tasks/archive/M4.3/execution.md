# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 已核对 R05、R07～R09、设计与 A10、A12，确定学习分钟向下取整、违约时间取开始后 15 分钟截止时刻、滚动 30 天窗口 (违约时间减 30 天, 违约时间] 第 3 次设置 7 天限制与已有期内不提前重置口径。
- [x] S02 已先编写 backend/tests/test_expiry.py，运行 pytest 确认因缺少 app.services.expiry 报 ImportError 失败，未实现前为红。
- [x] S03 已在 database/05_functions.sql 增加 calculate_study_minutes 与 process_expired_reservations，并在 quietseat_test 应用函数定义且确认三个函数存在；后因隔离需要为过期函数增加可选 p_user_id 范围参数并重新应用。
- [x] S04 已实现 app/repositories/expiry.py 与 app/services/expiry.py 的按需处理、带时区时钟校验、可选用户范围、periodic_expiry 停止事件与异常日志后继续、configured_interval 环境变量解析。
- [x] S05 已将 R05 已完成分钟口径改为调用 calculate_study_minutes，并在创建预约前按当前用户调用过期处理。
- [x] S06 已在入口 lifespan 接入按 QUIETSEAT_EXPIRY_INTERVAL_SECONDS 正整数启用的周期任务，未配置或非正整数不启动；回环与测试环境均未启用周期任务。
- [x] S07 已使用受控时钟在 quietseat_test 运行 test_expiry.py 7 passed：学习分钟边界、A10 14:14:59 仍 BOOKED 与 14:15 NO_SHOW 及违约与重复扫描幂等、已签到到期按计划结束时间结算、A12 第 3 次违约限制 7 天与窗口外旧违约不计及限制期内不提前重置与重复扫描幂等、限制期拒绝与过期后恢复、创建前按需处理、周期循环停止与异常日志、环境变量解析。
- [x] S08 已核对测试前后 9 表行数与演示快照一致：users=302、study_rooms=5、seats=216、reservations=10000（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、violations=800、受限用户 60、room_closures=0、audit_logs=0、sessions=0，演示数据 updated_at 组一致，临时标记为 0 且自增序列未重置；A05 基线判定 PASS。
- [x] S09 已更新 database/README.md、docs/design.md 与 README.md 的函数、按需与周期启用及限制口径说明；工程检查 343 个文件通过且敏感模式扫描干净。
- [x] S10 已以回环 uvicorn（test 配置档与受控时钟、周期任务未启用）经 Vite 代理复核 GET /api/health 200、登录 200、受控时钟创建预约 201 并触发按需过期处理、原过期预约详情为 NO_SHOW 且违约 created_at 为 08:15、列表 total=2；临时数据清理后 users=302、reservations=10000、violations=800，端口释放。

事故与修复：首轮测试时 process_expired_reservations 以全量范围在受控未来时间执行，误将 quietseat_test 演示基线中 2026-12-25 的 300 条 BOOKED 置为 NO_SHOW 并新增 300 条违约、100 条 CHECKED_IN 置为 COMPLETED，且改动 23 个用户 restricted_until 与 400 条预约及 23 个用户的 updated_at。发现后立即只读评估影响范围，备份受影响编号与原值至项目缓存，按 M2.2 确定性计划（种子 20261225、基准日期 2026-12-25、基准时刻 14:00）在单事务中精确恢复状态、check_out_time、restricted_until 与原始 updated_at 公共值并删除多余 300 条违约；恢复后状态分布、违约 800、受限 60、updated_at 分组与 A05 PASS 均与基线一致。随后为过期函数增加可选 p_user_id 参数：按需处理仅处理当前用户，试验与测试只使用受限范围，周期全量扫描默认不启用；重新应用函数并重跑 test_expiry.py 与完整 pytest 72 passed，确认演示基线保持不变。测试另修正按需违约时间断言为截止时刻 08:15 与违约计数按当前预约隔离，未放宽任何业务断言。
