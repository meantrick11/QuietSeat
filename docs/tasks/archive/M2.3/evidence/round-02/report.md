# 本轮验收

## 环境与变更
分支 feat/m2.3-baseline-sql，基线 develop 6fa4580；本轮为第一轮被驳回后的返工第 2 轮，第一轮证据保留在 evidence/round-01。使用本机 PostgreSQL 18.4 的 quietseat_test；修改 database/examples/baseline.sql（第 5/8/9 节：违约一致性纳入最终判定、第 8 节 orphans CTE 补齐 sessions.user_id 与 audit_logs.operator_id 共 8 类、新增只读 CTE 异常模拟验证），更新 database/README.md 的最终判定与模拟验证口径；未修改 DDL、生成器、后端、前端、依赖、Harness 或旧证据，未写入或清空数据库、未关闭约束。凭据仅临时环境变量，baseline.sql、README 与原始日志残留 0。

## 实测结果
db 为人工类证据，脱敏原始日志经 Harness collect 导入，见 logs/db.txt。

- 只读性：grep 扫描 baseline.sql 无 INSERT/UPDATE/DELETE/TRUNCATE/DROP/ALTER/CREATE/COPY 写库或清库语句（无命中，readonly_scan=no_write_statements）。
- 第 5 节违约一致性：no_show_reservations=800、violations=800、unique_reservation_refs=800；non_no_show_links=0、wrong_type=0、missing_violations=0、duplicate_violations=0、orphan_violations=0。
- 第 6 节孤儿引用：reservations.user_id、reservations.seat_id、violations.reservation_id、seats.room_id、room_schedules.room_id、room_closures.room_id、sessions.user_id、audit_logs.operator_id 共 8 类均为 0，可空外键仅在非空时检查。
- 第 7 节有效重叠自连接：user_overlaps=0、seat_overlaps=0（BOOKED 与 CHECKED_IN，左闭右开）。
- 第 8 节最终判定：5 房、216 座（4 MAINTENANCE）、302 账号（300 学生、2 管理员）、10000 预约（8000/800/800/300/100）、800 违约；no_show_reservations=unique_refs=800、missing/duplicate/non_no_show/wrong_type/orphan_violations 均为 0、orphan_total=0、effective_overlap_total=0，输出 a05=PASS。
- 第 9 节只读 CTE 模拟（不访问或修改真实表、不关闭约束）：normal 期望/实际均为 PASS（800/800/800，孤儿 0，重叠 0）；violation_count_mismatch 均为 FAIL（violations=799、missing=1）；violation_link_error 均为 FAIL（unique_refs=799、missing=2、duplicate=1、non_no_show_links=1、wrong_type=1）；orphan_reference 均为 FAIL（orphan_total=3，覆盖 reservations/sessions/audit 且 normal 中 nullable operator_id 空值不计孤儿）；effective_overlap 均为 FAIL（effective_overlap_total=2）；5 个场景 matches_expected 全部为 t。
- 幂等与不改库：连续两次执行 baseline.sql 退出码 0，diff 一致 baseline_runs_identical=ok、sha256 相同，第 8 节 PASS 与第 9 节全部匹配；执行前后 12 项快照一致 after_baseline_unchanged=ok；重复生成器 --apply 退出码 2（reservations 应为 0 行实际 10000 行），快照一致 after_repeat_unchanged=ok。
- static 与 regression 由 Harness 采集：static 输出 OK: 240 files, 10 stages, 20 cases；regression 通过工程检查（241 files）、项目 .venv pytest（1 passed）、vue-tsc --noEmit 与 vite build（11 modules），全部 exit=0，见 logs/static.txt 与 logs/regression.txt。

## UI 联调
本任务仅修改只读查询脚本与文档说明，不涉及页面、API、权限或跨层交互；未启动前后端服务或浏览器联调。

## 回归与风险
回归覆盖工程检查、后端 pytest、前端类型检查与生产构建；数据库侧已核验最终判定对违约一致性、8 类孤儿（含可空语义）与有效重叠的实际结果及异常模拟判定。风险：baseline.sql 的最终判定写死当前演示数据预期计数（5 房、216 座、302 账号、10000 预约等），后续若调整演示规模需同步脚本、模拟基线与 README；A05 有效重叠仅按 BOOKED 与 CHECKED_IN 口径自连接；本脚本不校验演示口令，M3.2 认证需沿用 scrypt 格式。未覆盖范围：未接入 API、认证与统计，未实现 M3 及后续阶段。

## 用户复验
在仓库根目录执行 psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/examples/baseline.sql（按本机认证补充用户参数）可复现第 5–9 节输出：违约一致性全部一致、8 类孤儿为 0、有效重叠为 0、a05=PASS、第 9 节 5 个模拟场景 matches_expected 全为 t；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json、external.json 与保留的 round-01 证据。数据库保持 5 房、216 座（4 MAINTENANCE）、302 账号、10000 预约、800 违约、60 受限用户，无写入变化。
