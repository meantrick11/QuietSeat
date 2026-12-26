# 本轮验收

## 环境与变更
分支 feat/m2.2-history-reservations，基线 develop b9bc4bd。使用项目 .venv（Python 3.13、psycopg 3.3.5）与本机 PostgreSQL 18.4 的 quietseat_test；基准种子 20261225、基准日期 2026-12-25、基准时刻 14:00（Asia/Shanghai）。修改 scripts/generate_demo_data.py（新增 --stage reservations、--base-time、--inject-failure，R05/R06/R09 生成与自检、基准日样例、回滚快照）与 database/README.md 的 reservations 阶段说明；未修改 DDL、后端、前端、依赖、Harness 或旧证据。凭据仅在本轮命令环境变量中临时传入，生成器、README 与原始日志扫描凭据残留 0 处。

## 实测结果
db 为人工类证据，脱敏原始日志经 Harness collect 导入，见 logs/db.txt。

- 拒绝规则：无 --apply 的 --inject-failure、非法 --stage、未对齐或越界 --base-time、缺 --database、目标 postgres、主机 10.0.0.1 均退出码 2 且未连接/未写入；重复 --apply 因 reservations 已有 10000 行退出码 2 且数据不变；base 阶段预览保持 M2.1 输出。
- 数据规模与分布：两次 reservations 预览完全一致（deterministic=ok）。写入 quietseat_test 后 reservations=10000、violations=800；COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100；窗口 2026-09-27 至 2026-12-25 共 90 天（历史 89 天）；基准日仅 BOOKED/CHECKED_IN，历史日仅 COMPLETED/CANCELLED/NO_SHOW。每条 NO_SHOW 唯一违约，created_at 等于预约开始后 15 分钟（800/800，异常 0）。
- 一致性：同座位任意状态重叠 0、同用户任意状态重叠 0；reservations 对 users/seats 与 violations 对 reservations 的孤儿引用均为 0；签到窗口、CHECK 字段与取消时间异常均 0。
- R05：按上海日期独立 SQL 重算 300 用户、8476 用户日，每日有效时长最大 480 分钟，超限 0 行；COMPLETED 按 max(0, min(check_out,end)-max(check_in,start)) 计，CANCELLED/NO_SHOW 为 0。
- R09：库内受限用户 60 与独立 SQL 重算 60 一致，mismatches=0，trigger_count=601，基准时刻仍受限 55、已过期 5，未触发用户 restricted_until 为空（如最新值 2026-12-31 21:15+08）。
- R06 联动：限制区间共 601 个，created_at 落入限制期内的预约 0 条；created_at 晚于基准时刻 0 条、不早于 start_time 0 条（初次 Q9/Q10 缺 WITH RECURSIVE 报错，修正重跑通过并保留原输出）。
- 样例：可签到 BOOKED student180 求知自习室/A21 14:00–17:00（签到窗口 13:50–14:15）；待违约 BOOKED student020 晨光自习室/A02 08:00–09:00（截止 08:15 已过）；CHECKED_IN student065 阅览自习室/A16 13:55 签到、14:00–17:00；基准时刻空闲 ACTIVE 座位 111 个；4 个 MAINTENANCE 座位为阅览自习室 A37–A40，基准日有效预约 0。
- 回滚：注入失败退出码 1；staged 快照 reservations=10000、violations=800、MAINTENANCE=4、restricted_users=60；回滚后 before_equals_after=true、restored=true、staged_changed=true；psql 复核 reservations/violations/维修座位/受限用户均为 0，users=302。正式写入后基础数据保持 302 用户（300 STUDENT、2 ADMIN、302 scrypt 哈希）、5 房、216 座、35 条周计划，闭馆/审计/会话仍为 0。

static 与 regression 由 Harness 采集：static 输出 OK: 224 files, 10 stages, 20 cases；regression 依次通过工程检查（225 files）、项目 .venv pytest（1 passed）、vue-tsc --noEmit 与 vite build（11 modules），全部 exit=0，见 logs/static.txt 与 logs/regression.txt。

## UI 联调
本任务仅扩展演示数据生成脚本与数据库种子数据，不涉及页面、API、权限或跨层交互；未启动前后端服务或浏览器联调。

## 回归与风险
回归覆盖工程静态检查、后端 pytest、前端类型检查与生产构建；数据库侧已核验完整性、重叠、孤儿、R05、R06、R09、样例与回滚。风险：M2.1 基础账号的 created_at 为 2026-12-25 写入时刻，早于部分历史预约的 created_at，属演示数据构造局限，本轮按权限未改动基础表时间戳；4 个 MAINTENANCE 座位仅保证基准日无有效预约，历史终态预约仍可能落在这些座位；R09 在限制期结束后再次违约会按滚动 30 天重新触发（trigger_count=601），库内 restricted_until 保存最后一次触发结果；R05 有用户达到 480 分钟上限，未超限。未覆盖范围：未实现 M2.3 的 baseline.sql/A05，未接入 API/认证/统计。

## 用户复验
在仓库根目录执行 .\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 --stage reservations --base-time 14:00 可复现相同预览；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json 与 external.json。quietseat_test 当前包含 5 房、216 座（4 个 MAINTENANCE）、302 账号（60 名受限）、35 条周计划、10000 条预约、800 条违约；如需人工核对可对 reservations/violations/users.restricted_until/seats.status 执行只读查询。
