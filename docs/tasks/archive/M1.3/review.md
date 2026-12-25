# 代码审查

记录差异范围、风险等级、处置结果和未覆盖情形。

差异范围：新增 database/tests/integrity.sql，更新 database/README.md 测试说明，新增本项材料与 round-01 证据；无 DDL、源码、依赖或旧证据改动。风险等级：低。处置结果：A03、A04 在 quietseat_test 实测通过并回滚，未清库、未连接其他数据库，凭据未落盘；自动证据由 Harness 采集，db 为人工复核后记录。

- AC01：脚本对 A03 五类非法分别断言 SQLSTATE 为 23505、23505、23503、23514、23514，合法对照甲 A01 08-10 插入成功，日志 NOTICE 与约束校验一致。
- AC02：A04 依次断言 23P01 且约束名为 exclude_seat_time_overlap 与 exclude_user_time_overlap；乙 A01 10-12 相邻时段成功，取消首条后乙重订原段 08-10 成功，日志可核对。
- AC03：integrity.sql 以 ON_ERROR_STOP=1 退出码 0，结尾 ROLLBACK 后 DO 与 SELECT 残留计数均为 0；意外成功、SQLSTATE 或约束名不符会 RAISE 使脚本非零退出。
- AC04：database/README.md 新增测试说明与脚本行为一致；Harness 采集 static 与 regression 均 PASS，改动仅限计划文件。
