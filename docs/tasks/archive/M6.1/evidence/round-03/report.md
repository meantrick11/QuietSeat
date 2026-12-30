# 本轮验收

## 环境与变更
本轮为 M6.1 限定返工（round-03），沿用分支 `feat/m6.1-admin-backend` 与基线 `ac5f4677092dc2908fc5e98d85d87d7a68f12229`，未扩大业务范围。round-01 全部历史证据、`task.json` 封存哈希与 `acceptance.md` 原记录均未改写。round-02 证据采集后预检发现测试文件末尾多余空行，删除空行导致源码哈希变化，按 Harness 将 round-02 记为失败轮次并保留其材料；修正空白后在 round-03 重新完整采集全部证据。修改：
- `backend/app/services/admin.py`：统一上海日区间边界，无法构造合法上界时返回 422 `VALIDATION_ERROR`；座位坐标增加数据库 `integer` 非负范围（0–2147483647）校验。
- `backend/app/api/admin.py`：管理写 JSON 模型改用 `StrictStr`、`StrictInt`、`StrictBool` 与范围约束；楼层限定 smallint，设施仅接受布尔，坐标限定数据库 integer，星期严格整数，闭馆与学生限制的日期时间字段仅接受带偏移 ISO 8601 字符串并拒绝数字/无偏移输入。
- `backend/tests/test_admin.py`：保留既有 9 项管理 API 测试，新增日期边界与严格 JSON 类型正反测试 2 项。
- `backend/tests/test_admin_concurrency.py`：保留既有 20 项并发测试，改用目标 backend PID、`pg_stat_activity` 与 `pg_blocking_pids()` 证明指定等待/持锁关系，并新增 1 项无关锁等待反例。
- `docs/design.md`：同步严格 JSON 类型与日期边界 422 说明。未修改前端、数据库结构/DDL/触发器、Harness、Git Hooks、依赖或历史证据。

测试使用已批准的 `127.0.0.1:5432/quietseat_test` 与唯一标记 `M61`/`m61` 临时夹具；受控时钟、测试专用同步钩子与独立连接仅存在于测试代码。临时 UI 使用回环测试档案 uvicorn 与 Vite，结束后账号、会话、进程与辅助脚本全部清理，九表基线恢复。测试凭据仅运行时传入，不落盘、不打印、不进入截图/证据。

## 实测结果
- 失败反例先行：修复前复现 `GET /api/admin/reservations?date=9999-12-31` 与闭馆 `from=2026-01-01&to=9999-12-31` 的 OverflowError；复现 `position_x=true` 被自动转换为 1 并创建房间、`position_x=2147483648` 绕过业务范围、数字时间戳闭馆与学生限制被 Pydantic 自动转换。上述复现日志保存在本机临时缓存，随后实施最小修复。
- 日期边界（AC02/AC06）：`tests/test_admin.py` 中 reservations 正常日、跨年 `2026-12-31`/`2027-01-01`、闰日 `2028-02-29`、最大可构造上界 `9999-12-30` 返回 200；`date=9999-12-31`、`2027-02-29`、`2026-13-01`、`2027-01-32`、非日期字符串返回 422 `VALIDATION_ERROR` 且无 500。闭馆列表正常月、跨年、闰日与 `to=9999-12-30` 返回正确总数；`to=9999-12-31`、`from=9999-12-31`、非法日期、from>to、缺对/多给参数均返回 422 `VALIDATION_ERROR`。实现未使用全局 `except Exception`，仅对不可构造区间显式返回校验错误。
- 严格 JSON 类型与数据库边界（AC02/AC05/AC06）：非法的布尔/字符串/上溢/负坐标、旋转 90 字符串、设施 1 与 "false"、楼层 32768/-32769/true、星期 true/"1"、开放时间数字均返回 422 且数据库无新建房间/座位/计划残余；合法边界 `position_x=2147483647`、`floor=-32768` 与 `floor=32767` 可成功创建/修改。PATCH 房间楼层布尔/越界、PATCH 座位设施数字/字符串、PUT 周计划数字时段、PATCH 学生与 POST 闭馆的数字时间戳及无偏移 ISO 均返回 422 且 `room_closures` 与用户行无变化；带偏移 ISO 字符串闭馆成功创建。既有学生接口契约未改。
- 真并发锁关系（AC04/AC05/AC06/AC07）：`tests/test_admin_concurrency.py` 21 项通过（29.41s）。保留独立连接、同步屏障、有限等待超时、HTTP 结果与终局对账；所有锁等待测试记录目标等待 backend PID 与目标持锁 backend PID，通过 `pg_stat_activity.wait_event_type='Lock'` 与 `pg_blocking_pids(waiter_pid)` 断言 blocker 属于实际阻塞集合，替代原全库计数。`LOCK_HELPER` 反例在数据库存在 1 条无关 Lock 等待时，正确 blocker 关系通过而替换为无关 blocker 时 `_wait_target_lock` 按限时抛出 AssertionError，证明旧全局计数不会误判。
- 统计口径（round-03 实测）：`logs/admin-db.txt` 中 21 项并发测试产生 **23 条结构化 CONCURRENCY 事件**，其中 23 条均含 `lock_wait=1` 且 `blocking_pids` 包含目标 `blocker_pid`（均带 waiter/blocker PID 与关系类别），**11 条包含 `anomalies=0`**：同座维修/计划缩短/临时闭馆三类各自的“学生先提交、维护先提交、维护强制回滚”共 9 条，以及“限制与创建双向竞争”2 条，均通过 `_reconcile` 断言有效预约无误配、座位/房间启用、计划覆盖且不碰闭馆。其余 **12 条** 不套用 `anomalies=0`，按各自数据库终局断言：两管理员 `expected` 并发 2 条核对配置终值与 loser `current`；相同闭馆 1 条核对闭馆仅 1 行且 `existing_id` 匹配、不同合法闭馆 1 条核对 2 行且 id 不同；同学生两管理员限制 1 条核对最终 `restricted_until`；管理取消等待 4 条核对预约最终状态（BOOKED/CHECKED_IN/NO_SHOW/CANCELLED 且首次原因时间保留）；用户限制等待 2 条核对用户行未变或 `STALE_WRITE current`；签到与管理取消竞态 1 条核对唯一合法迁移与 check_in/cancelled 时间戳。另有 1 条 `LOCK_HELPER` 反例不属于 CONCURRENCY 事件。round-01 原始日志中用户指出的 20 项并发测试/23 条事件/22 条 lock_wait/11 条 anomalies=0 未被改写或覆盖，保留为历史轮次。
- 事务上下文与审计边界（AC07）：保留 `set_write_context` 事务局部 `quietseat.operator_id`/`quietseat.audit_reason` 提交与回滚不泄漏断言；未创建审计触发器、`audit_logs=0`、未修改 database/。
- 清理与基线（AC11）：API 与并发测试全部通过后查询九表：`users=302`（学生 300、管理员 2、受限 60）、`study_rooms=5`、`seats=216`（维修 4）、`room_schedules=35`、`room_closures=0`、`reservations=10000`（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、`violations=800`、`audit_logs=0`、`sessions=0`；触发器仅既有三个；序列未回退未重置；round-01 封存文件未改动。

## UI 联调
round-03 重新执行既有页面真实浏览器回归烟测（本项不改前端）：临时管理员登录进入 `/pending` 既有占位页，显示“管理端即将开放”，1440×900、scrollWidth=1440、无横向溢出；退出后临时学生登录 `/home`，真实房间“静思自习室/求知自习室”加载完成，1440×900 与 390×844 均无横向溢出，390 底部导航显示“首页探索空间我的预约”，重新加载错误监听 `homeErrors=[]`。新采集三张真实 PNG 并读取 IHDR：`admin-pending-1440.png` 1440×900、`student-home-1440.png` 1440×900、`student-home-390.png` 390×844，与采集时 `innerWidth/innerHeight` 一致（见 `logs/admin-ui.txt` 与 PNG）。管理界面交互仍明确留待 M6.3。

## 回归与风险
- Harness 自动证据（round-03）：`static` PASS（519 文件、10 阶段、20 组用例、链接与 SQL 引入通过，174ms）；`build` PASS（vue-tsc 与 Vite 生产构建，4615ms）；`regression` PASS（工程检查、backend pytest **108 passed in 169.35s**、vue-tsc 与 Vite 构建，174168ms）。后端 108 项 = M5 基线 76 项 + 管理 API 11 项 + 并发 21 项，无跳过、旧测试未删除不弱化；前端独立基线 20 套件 **101 项**全部通过；无新依赖、`package-lock.json` 未变化。
- 风险与边界：房间/座位无版本列，expected 只比较锁内当前字段、不能检测值改回原值历史；跨表互斥依赖写入口遵守房间锁序，直接 SQL 不在服务保护范围；管理取消等待时间边界已验证，既有学生创建服务请求入口取时语义未改动；日期上界 `9999-12-31` 因无法在 Python 表示次日上界按批准要求返回 422 而非 200；审计触发器/日志查询属 M6.2，管理界面与 A14/A15 端到端属 M6.3，统计属 M7；真实数据库测试需临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD`，未提供时不跳过而是明确失败。
- 证据完整性：round-01 目录保持拒收时封存内容；本轮仅新增 round-03 结果与日志；无全局异常兜底掩盖数据库错误；临时辅助脚本、UI 截图缓存、测试账号、回环服务已清理，PostgreSQL 临时进程已停止。

## 用户复验
查看 `docs/tasks/active/M6.1/evidence/round-03/report.md`、`results.json`、`logs/admin-api.txt`、`logs/admin-db.txt`、`logs/admin-ui.txt`、`logs/static.txt`、`logs/build.txt`、`logs/regression.txt` 与三张 PNG。复跑时临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD`，在 `backend/` 下执行 `.venv` 的 `pytest -q tests/test_admin.py tests/test_admin_concurrency.py` 与完整 pytest；可核对 `logs/admin-db.txt` 中 23 条 CONCURRENCY 事件的 waiter/blocker PID 与 blocking_pids 关系、11 条 anomalies=0 与其余 12 条各自 `db_check` 依据，以及 LOCK_HELPER 反例；前端执行 `npm.cmd --cache .cache/npm --prefix frontend run test` 与构建；临时夹具清理后 `quietseat_test` 基线与本轮报告一致。
