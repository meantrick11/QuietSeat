# 代码审查

差异范围：返工修改 database/examples/baseline.sql（第 5 节违约一致性口径、第 8 节 orphans CTE 补齐 sessions.user_id 与 audit_logs.operator_id 并纳入违约一致性、第 9 节只读 CTE 模拟异常验证）、database/README.md（最终判定与模拟验证口径）与 docs/tasks/active/M2.3/ 本项材料及 evidence/round-02；第一轮 evidence/round-01 已由 reject 封存保留未改；未修改 DDL、生成器、后端、前端、依赖、Harness 或其他文件，未写入或清空数据库、未关闭约束。风险等级：低（全部为只读 SELECT、只读 CTE 模拟与文档）。处置结果：复核指出的最终判定漏检（sessions/audit 孤儿未计入、违约一致性未纳入 PASS）已修复；实现阶段修正第 9 节空模拟表列名引用与 sim_room_schedules 定义后重跑通过；5 个模拟场景均命中预期。风险：最终判定与模拟基线写死当前演示数据规模，后续调整需同步维护；A05 有效重叠仅覆盖 BOOKED 与 CHECKED_IN 口径。未覆盖情形：未验证 API、认证与统计，未启动服务或浏览器。

- AC01：独立执行 baseline.sql 输出 5 间房（座位 48/44/44/40/40 合计 216，预约 2203/2021/2016/1922/1838 合计 10000）、9 张表行数、302 账号、4 个 MAINTENANCE 座位与五状态 8000/800/800/300/100，见 logs/db.txt 第 1–4 节与第 8 节。
- AC02：8 类孤儿引用（含 sessions.user_id 与 audit_logs.operator_id 非空语义）真实数据均为 0，第 8 节 orphan_total=0 与第 6 节一致，模拟 orphan_reference 场景 orphan_total=3 且 normal 的 NULL operator_id 不计孤儿；有效重叠 user_overlaps=0、seat_overlaps=0，见 logs/db.txt 第 6–9 节。
- AC03：第 5 节与第 8 节违约一致性均为 no_show_reservations=violations=unique_refs=800，non_no_show_links、wrong_type、missing_violations、duplicate_violations、orphan_violations 均为 0，并纳入最终 PASS 条件，见 logs/db.txt 第 5 节与第 8 节。
- AC04：第 9 节只读 CTE 模拟输出 normal PASS、violation_count_mismatch FAIL（799/1）、violation_link_error FAIL（unique=799/missing=2/duplicate=1/non_no_show=1/wrong_type=1）、orphan_reference FAIL（orphan_total=3）、effective_overlap FAIL（2），matches_expected 全为 t；不访问或修改真实表、不关闭约束，见 logs/db.txt 第 9 节。
- AC05：只读扫描无写库或清库语句（readonly_scan=no_write_statements）；连续两次执行退出码 0、输出 diff 与 sha256 一致且 a05=PASS；前后 12 项快照一致；重复生成器 --apply 退出码 2 且快照一致（after_repeat_unchanged=ok），见 logs/db.txt。
- AC06：database/README.md 已同步最终 A05 判定口径（违约一致性、8 类孤儿与可空语义、第 9 节模拟预期）、生成参数与 student001/student002/admin01 演示身份且无真实凭据；static 与 regression 由 Harness 采集通过，见 logs/static.txt、logs/regression.txt 与 results.json。
