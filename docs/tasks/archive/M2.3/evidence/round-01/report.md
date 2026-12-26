# 本轮验收

## 环境与变更
分支 feat/m2.3-baseline-sql，基线 develop 6fa4580。使用本机 PostgreSQL 18.4 的 quietseat_test；新增 database/examples/baseline.sql（只读汇总与 A05 检查），更新 database/README.md（查询基线与 A05、生成参数、演示身份说明）；未修改 DDL、生成器、后端、前端、依赖、Harness 或旧证据。凭据仅通过临时环境变量传入，baseline.sql、README 与原始日志扫描凭据残留 0 处。

## 实测结果
db 为人工类证据，脱敏原始日志经 Harness collect 导入，见 logs/db.txt。

- 只读性：grep 扫描 baseline.sql 无 INSERT/UPDATE/DELETE/TRUNCATE/DROP/ALTER/CREATE/COPY 等写库或清库语句（无命中，readonly_scan=no_write_statements）。
- 按房间统计：静思自习室 48 座 2203 预约（1741/177/188/75/22）、求知自习室 44 座 2021（1607/162/165/67/20）、研读自习室 44 座 2016（1635/165/145/53/18）、晨光自习室 40 座 1922（1533/159/155/53/22）、阅览自习室 40 座 1838（1484/137/147/52/18，36 ACTIVE + 4 MAINTENANCE）；合计 5 房、216 座、10000 预约。
- 表行数：users=302、study_rooms=5、seats=216、room_schedules=35、reservations=10000、violations=800，room_closures/audit_logs/sessions=0。
- 账号与状态：302 账号（300 学生、2 管理员、300 活跃学生）、受限用户 60、座位 212 ACTIVE、4 MAINTENANCE、0 DISABLED；预约状态 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100；违约一致性 no_show=800、violations=800、唯一引用 800、状态与类型失配 0。
- 孤儿引用 8 类均为 0：reservations.user_id、reservations.seat_id、violations.reservation_id、seats.room_id、room_schedules.room_id、room_closures.room_id、sessions.user_id、audit_logs.operator_id。
- 有效重叠自连接（BOOKED 与 CHECKED_IN，左闭右开）：user_overlaps=0、seat_overlaps=0。
- 幂等与不改库：baseline.sql 连续两次执行退出码 0，diff 一致 baseline_runs_identical=ok、sha256 相同，末尾 a05=PASS；执行前后 12 项快照一致 after_baseline_unchanged=ok；重复生成器 --apply 退出码 2（reservations 应为 0 行实际 10000 行），快照一致 after_repeat_unchanged=ok。
- static 与 regression 由 Harness 采集：static 输出 OK: 235 files, 10 stages, 20 cases；regression 通过工程检查（236 files）、项目 .venv pytest（1 passed）、vue-tsc --noEmit 与 vite build（11 modules），全部 exit=0，见 logs/static.txt 与 logs/regression.txt。

## UI 联调
本任务仅新增只读查询脚本与文档说明，不涉及页面、API、权限或跨层交互；未启动前后端服务或浏览器联调。

## 回归与风险
回归覆盖工程检查、后端 pytest、前端类型检查与生产构建；数据库侧已核验只读、汇总、孤儿、有效重叠、重复执行与重复导入拒绝，执行前后数据不变。风险：baseline.sql 的 A05 判定写死了当前演示数据预期计数（5 房、216 座、302 账号、10000 预约等），后续若调整演示规模需同步脚本与 README；A05 有效重叠仅按 BOOKED 与 CHECKED_IN 口径自连接，其他终态不纳入 R04 有效重叠检查；本脚本不校验演示口令，M3.2 认证需沿用 scrypt 格式。未覆盖范围：未接入 API、认证与统计，未实现 M3 及后续阶段。

## 用户复验
在仓库根目录执行 psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/examples/baseline.sql（按本机认证补充用户参数）可复现相同输出并看到 a05=PASS；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json 与 external.json。数据库保持 5 房、216 座（4 MAINTENANCE）、302 账号、10000 预约、800 违约、60 受限用户，无写入变化。
