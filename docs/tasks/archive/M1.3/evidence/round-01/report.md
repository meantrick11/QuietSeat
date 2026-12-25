# 本轮验收

## 环境与变更
分支 feat/m1.3-integrity-tests，基线 develop 34548aa。使用本机 psql 18.4 与 PostgreSQL 18.4（quietseat_test，M1.2 已初始化的专用库）。新增 database/tests/integrity.sql，并更新 database/README.md 增加“完整性与冲突测试”说明；未修改 DDL、约束、源码、依赖或旧证据。脚本在单个事务内构造测试数据，结尾 ROLLBACK，未持久化写入。

## 实测结果
db 为人工类证据，原始脱敏日志经 Harness collect 导入，见 logs/db.txt。脚本以 ON_ERROR_STOP=1 退出码 0：A03 重复学号与同房重复座号均返回 23505（unique_violation），无效外键返回 23503（foreign_key_violation），结束早于开始与 08:15 起始均返回 23514（check_violation），合法对照（甲 A01 08-10）插入成功；A04 乙 A01 09-11 触发 23P01 且约束名 exclude_seat_time_overlap，甲 A02 09-11 触发 23P01 且约束名 exclude_user_time_overlap，乙 A01 10-12 相邻时段插入成功，取消首条后乙重订原段 08-10 成功；ROLLBACK 后只读核对 test_users=0、test_rooms=0、test_reservations=0。static 由 Harness 采集，check_project.py 输出“OK: 187 files, 10 stages, 20 cases, local links and SQL includes”，见 logs/static.txt。regression 执行工程检查（188 files）、项目 .venv pytest（1 passed in 0.84s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 394ms），全部 exit=0，见 logs/regression.txt。

## UI 联调
本任务不涉及页面、API 或浏览器交互，未启动服务与浏览器联调。

## 回归与风险
A03、A04 均实测通过并完整回滚；工程检查、后端 pytest、前端类型检查与生产构建回归通过。风险：脚本仅覆盖 A03、A04 与数据库层 R02、R04 约束，未覆盖 R03、R05、R06、R08、R10 等业务规则；测试固定日期为 2030-01-01，不依赖当前时间；脚本可重复执行，回滚后专用库保持 M1.2 初始化的空表状态。未覆盖范围：未测试 API、认证、预约业务与数据生成，未连接其他数据库。

## 用户复验
在仓库根目录执行 psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/integrity.sql，预期退出码 0，输出包含 A03、A04 各用例 NOTICE、ROLLBACK、残留计数 0 0 0 与 A03 A04 integrity checks passed；可查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt 与 results.json。
