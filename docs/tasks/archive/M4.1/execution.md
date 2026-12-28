# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 已核对 R01～R09、设计预约事务与现有排斥约束，确定用户排他锁、房间与座位共享锁的固定锁序、R05 额度按状态口径、签到与提前结束边界、错误码与重复动作幂等语义。
- [x] S02 已先编写 backend/tests/test_reservations.py，运行 pytest 确认因缺少 app.services.reservations 报 ImportError 失败，未实现前为红。
- [x] S03 已实现 app/repositories/reservations.py：用户 FOR UPDATE、房间与座位 FOR SHARE 顺序加锁，开放计划与闭馆查询，当日额度累计，插入与取消、签到、结束的条件 UPDATE RETURNING，全部参数化 SQL。
- [x] S04 已实现 app/services/reservations.py：可注入时钟、Asia/Shanghai 日期与 R01～R03 校验、停用与受限账号校验、R05 额度核算、排斥约束按名映射 SEAT_TIME_CONFLICT 与 USER_TIME_CONFLICT 并回滚，规则与状态错误携带明确 code。
- [x] S05 已实现创建、本人列表与详情、取消、签到与提前结束：取消限本人 BOOKED 且早于开始，签到窗口含左不含右，提前结束限已签到且不早于开始不晚于结束；重复动作返回当前记录且不改终态与时间戳，他人记录统一返回 NOT_FOUND。
- [x] S06 已在 quietseat_test 运行 A08～A11 正反用例通过（tests/test_reservations.py 6 passed，完整后端 pytest 61 passed）：修正测试中闭馆时段与重订时段重叠及用户冲突座位选择后全部通过，未放宽服务断言。
- [x] S07 已补充并验证冲突回滚与重复动作：座位与用户冲突及额度拒绝后预约行数不变且无部分提交；重复签到、取消、结束返回相同记录，首次时间戳与终态不变；跨状态动作返回 409 RESERVATION_STATE_CONFLICT，他人操作各返回 404 NOT_FOUND。
- [x] S08 已核对测试前后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；临时数据无残留，自增序列正常增长未重置。
- [x] S09 已更新 docs/design.md 的预约服务约定与错误码；以回环 uvicorn 与 Vite 代理复核既有 GET /api/health、POST /api/auth/login、GET /api/auth/me、GET /api/rooms 均为 200 且行为不变，/api/reservations 仍为 404 确认未提前新增路由，临时账号已清理。
- [x] S10 已复查改动仅涉及计划允许的预约服务、预约数据访问、预约测试、设计文档与本项材料，工程检查与敏感模式扫描通过，无敏感信息或临时文件残留。
