# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

第 1 轮证据已由用户驳回与 reject 封存保留，以下为按修订计划返工后的第 2 轮实施与复测记录。

- [x] S01 核对 A05 与 quietseat_test 演示数据：5 房、35 条周计划、216 座（212 ACTIVE、4 MAINTENANCE）、302 账号（300 学生、2 管理员）、10000 条预约、800 条违约、60 名受限用户，闭馆/审计/会话为 0；确认 baseline.sql 仅只读汇总与检查，不改动数据
- [x] S02 维护 database/examples/baseline.sql：按房间输出 5 行（座位 48/44/44/40/40，预约 2203/2021/2016/1922/1838，合计 10000），输出 9 张表行数、账号与座位状态、五状态分布（COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100）及预约/违约总数
- [x] S03 补齐 8 类孤儿引用检查并确认第 6 节与第 8 节一致：reservations.user_id、reservations.seat_id、violations.reservation_id、seats.room_id、room_schedules.room_id、room_closures.room_id、sessions.user_id、audit_logs.operator_id（非空时）真实数据均为 0；模拟 orphan_reference 场景 orphan_total=3 覆盖 reservations/sessions/audit，normal 场景 nullable operator NULL 不计孤儿
- [x] S04 有效重叠自连接检查 user_overlaps=0、seat_overlaps=0（BOOKED 与 CHECKED_IN，左闭右开）；grep 扫描 baseline.sql 无 INSERT/UPDATE/DELETE/TRUNCATE/DROP/ALTER/CREATE/COPY 写库或清库关键字（无命中，readonly_scan=no_write_statements）
- [x] S05 第 5 节与第 8 节违约一致性口径统一并纳入最终 PASS：no_show_reservations=violations=unique_refs=800，non_no_show_links、wrong_type、missing_violations、duplicate_violations、orphan_violations 均为 0；a05=PASS
- [x] S06 新增第 9 节只读 CTE 模拟验证（不访问或修改真实表、不关闭约束）：normal PASS；violation_count_mismatch FAIL（violations=799、missing=1）；violation_link_error FAIL（unique=799、missing=2、duplicate=1、non_no_show=1、wrong_type=1）；orphan_reference FAIL（orphan_total=3）；effective_overlap FAIL（effective_overlap_total=2）；5 个场景 matches_expected 全部为 t
- [x] S07 更新 database/README.md：同步 baseline.sql 只读用法、第 5/8 节最终 A05 判定口径（违约一致性与 8 类孤儿及可空语义）、第 9 节模拟异常预期、生成参数与 student001、student002、admin01 演示身份，不写真实凭据
- [x] S08 连续两次执行 baseline.sql 退出码 0、diff 一致 baseline_runs_identical=ok、sha256 一致，a05=PASS 与第 9 节全部 matches_expected=true；执行前后 12 项快照一致 after_baseline_unchanged=ok
- [x] S09 重复生成器 --apply 退出码 2 拒绝且快照一致 after_repeat_unchanged=ok；运行 python scripts/check_project.py 输出 OK: 238 files, 10 stages, 20 cases；git diff --check 通过；git status 仅 database/README.md、database/examples/ 与 docs/tasks/active/M2.3/ 本项材料；扫描 baseline.sql、README 与 db 原始日志凭据残留 0 处；已清理临时文件
