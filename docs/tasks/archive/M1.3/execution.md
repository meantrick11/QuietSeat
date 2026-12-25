# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 只读核对 quietseat_test 初始数据 users/study_rooms/seats/reservations 均为 0 行，reservations 存在两条命名排斥约束与 CHECK，固定测试日期 2030-01-01 与时段，仅操作 quietseat_test
- [x] S02 新建 database/tests/integrity.sql：单事务构造 it_user_a、it_user_b、integrity-room、A01/A02，用独立异常 assert 验证 A03 五类非法与合法对照，以及 A04 座位冲突、用户冲突、相邻成功、取消后重订，明确断言 SQLSTATE 与约束名
- [x] S03 脚本末尾 ROLLBACK 并在事务外只读核对 it_user_a/it_user_b、integrity-room、2030-01-01 预约残留为 0，任何残留或断言不符都会 RAISE 使 psql 非零退出
- [x] S04 更新 database/README.md 增加“完整性与冲突测试”章节，写入执行命令、覆盖场景、期望输出与失败判定
- [x] S05 在 quietseat_test 以 ON_ERROR_STOP=1 试运行 integrity.sql 两次（首轮与消息语言确认），均退出码 0 且回滚，取首轮完整输出为证据：A03 五类拒绝依次为 23505、23505、23503、23514、23514，A04 为 23P01 exclude_seat_time_overlap 与 exclude_user_time_overlap、相邻成功、取消后重订成功，残留计数 0 0 0；check_project.py 通过（185 files），git diff --check 通过，无凭据残留
