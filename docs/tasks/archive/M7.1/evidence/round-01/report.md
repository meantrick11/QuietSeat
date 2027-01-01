# 本轮验收

## 环境与变更

本任务在 `feat/m7.1-statistics-views` 分支（基线 `f042643a105c42744a813298c8b2a044864d3fbe`）实施 M7.1，用户批准原话记录于 `acceptance.md`。本轮新增 `database/04_views.sql`、`database/tests/views.sql`，调整 `database/init.sql` 依赖顺序为 `01_schema.sql → 02_constraints.sql → 05_functions.sql → 04_views.sql → 06_triggers.sql`，同步 `database/README.md`、`docs/design.md`、`docs/data-dictionary.md`、`README.md` 与任务材料。

未修改 `database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`06_triggers.sql` 的既有定义，未修改后端、前端、Harness、Git Hooks、依赖或历史封存材料；未新建或重建数据库、清库、`TRUNCATE`、重置序列、修改演示数据、全库过期扫描；数据库写入仅限授权 `127.0.0.1:5432/quietseat_test` 的四个视图、事务内回滚夹具及唯一标记临时烟测账号/会话。凭据仅通过临时进程环境使用，未写入仓库、日志、截图、执行记录或测试证据。

## 实测结果

- **安装、重复执行与失败回滚**：`quietseat_test` 前置基线为九表 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，正式触发器 10，无既有视图；单事务安装 `04_views.sql` 退出码 0；重复执行退出码 0，四视图 OID 与列签名前后完全一致；故意失败事务 `views-db-red` 与 `fail-rollback` 均非零退出、`m71v_fail_probe=0`、四个正式视图保留，无半安装对象。
- **独立反例与对账**：`database/tests/views.sql` 退出码 0，输出 `M71 views checks passed` 与残留计数 0 0 0 0。四视图目录签名正确且 `v_reservation_details` 依赖 `calculate_study_minutes`；A16 四条固定明细得到 1 条容量（2 启用座位）、2 条学生日（S1：非取消 2、完成 1、分钟 90；S2：非取消 1、违约 1、分钟 0）、1 条房间日（非取消 3、取消 1、完成 1、违约 1、分钟 90）。独立手算下游可推导性为当前上座 1/2、签到 2/3、完成 90 分钟、预约覆盖 270 座分钟；该结果明确只是下游推导，不代表 M7.2 查询/API 或 M7.3 页面通过。
- **边界、空组与时区**：空房容量保留一行且所有计数 0；无预约日不生成学生日/房间日行；仅取消日保留行且非取消计数与完成分钟为 0；同日跨房合并为一条 150 分钟学生日且两房间日分别 60/90；提前签到 13:55、14:00–16:00、15:00 完成计 60；14:02:40–14:03:39 计 0 但完成场次仍为 1；当前座位改维修后历史完成 90 分钟保留而容量 active=0/maintenance=1；UTC 前一日时间戳在上海归入次日；切换会话时区到 UTC 与 `America/New_York` 后 `study_date` 与 deadline Epoch 不变。
- **错误候选证明断言有效**：事务内创建 `m71v_probe` 错误候选 schema 并在结尾随事务回滚，不触碰正式视图：关联放大候选返回 4（期望 2）、空房漏计候选返回 0（期望 1）、按计划时长误算完成分钟候选返回 120（期望 60），三项均被同一判据捕获并记录 NOTICE；回滚后错误候选 schema/视图无残留。
- **清理边界与跨会话**：跨会话验证由独立连接预置合法房间/座位与两条审计记录；清理本夹具后另一会话房间、座位与两条审计记录逐字段保持，之后仅按自身精确主键清理；`preserved_other_session=true`、`baseline_restored=true`，九表恢复到 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，无 `m71v`/`m71c` 标记残留。
- **既有数据库脚本回归**：`database/tests/integrity.sql` 退出码 0、`A03 A04 integrity checks passed`、残留 0 0 0；`database/examples/baseline.sql` 输出 `a05 = PASS`，5 类异常模拟 `matches_expected=t`；最终正式视图 4、正式触发器 10 保留。
- **G09 专项建议落实**：计划阶段摘要提示“统计口径”“初始化兼容”并另查“清理边界”；已据此在计划中补充空组无预约日判据并区分存量升级与空库未实测。本轮把三类建议转为实际测试：空组/重复关联/跨日手算对账与错误候选、存量库安装/重复/失败回滚与空库未授权未实测分开记录、跨会话合法记录逐字段保留；未以关键词命中、文件存在或测试数量代替业务正确性，建议不参与审批。
- **空库初始化**：未获授权新建或重建数据库，本轮未执行真实全新空库初始化；该项明确标为未实测，不用存量库结果替代。

## UI 联调

本轮未修改或新增统计页面，仅按 Harness 必测 `ui` 对既有页面做真实只读烟测。临时启动仅监听回环的测试档案 uvicorn（8000）与 Vite（5173），使用唯一标记临时管理员/学生账号：

1. 管理员登录进入既有 `/admin` 工作台，1440×900 下“空间一览”“今日预约”与真实空间“静思自习室”加载完成，`scrollWidth=1425`，无横向溢出，页面错误事件 0；真实 PNG 为 `manual/views-ui-admin-1440.png`（IHDR 1440×900）。
2. 学生登录进入既有 `/home`，390×844 下真实空间加载完成，`scrollWidth=390`，无横向溢出，底部导航文字“首页探索空间我的预约”，页面错误事件 0；真实 PNG 为 `manual/views-ui-student-390.png`（IHDR 390×844）。
3. 既有 API 只读烟测经回环服务验证健康 200、匿名管理 401、管理员/学生登录与只读接口 200、学生越权 403、退出 200；未输出 Cookie、令牌或口令，详见 `manual/views-api.txt`。
4. 验证结束停止本次回环 uvicorn 与 Vite（8000/5173 均关闭），清理临时账号 2 个、会话 1 个并核对基线，详见 `manual/views-final.txt`。

## 回归与风险

- Harness 原生 `static` PASS、`build` PASS、`regression` PASS；`regression` 日志显示前端 28 套件 134 项 134 pass、后端 118 passed、`vue-tsc --noEmit` 与 Vite 生产构建通过；无新增依赖、锁文件变化、跳过或删除测试。
- 证据：自动项 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt` 与 `manifest.json` 由 Harness 生成；人工项为 `manual/views-db.txt`、`manual/views-db-cleanup.txt`、`manual/views-db-precheck.txt`、`manual/views-db-install-first.txt`、`manual/views-db-red.txt`、`manual/views-final.txt`、`manual/views-api.txt`、`manual/views-ui.txt` 与两张 PNG，均由 `collect` 导入并记录在 `manual/external.json`。
- 剩余风险与边界：A16 仅验证视图层下游可推导性，M7.2 的 Q1–Q7 查询、日期补零、时段交集、排名/未预约与 HTTP 接口和 M7.3 页面/完整 A16 三方对账尚未实施；空库全新初始化未授权未实测；原型和候选 SQL 仅作设计输入，未作为实现证据。
- 未修改 Harness、Hooks、历史证据；未进入 M7.2，未自行 accept、commit、push 或 merge。审查记录见 `review.md`。

## 用户复验

1. 在项目根目录临时提供数据库运行凭据后执行 `psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/views.sql`，预期退出码 0、`M71 views checks passed`、残留计数 0 0 0 0。
2. 重复执行 `psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/04_views.sql` 应退出码 0 且四视图签名稳定；执行 `database/tests/integrity.sql` 与 `database/examples/baseline.sql` 应分别得到 A03/A04 通过与 `a05 = PASS`。
3. 核对 `docs/tasks/active/M7.1/evidence/round-01/` 的 `results.json`、`report.md`、自动 `manifest.json`、人工 `manual/external.json`、`manual/views-db*.txt`、`manual/views-api.txt`、`manual/views-ui.txt`、`manual/views-final.txt` 与两张 PNG；确认九表基线、4 个正式视图与 10 个触发器保留且无临时对象/服务残留。
4. 如需复验回归：在 `backend/` 临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD` 后运行项目 `.venv` 内 `pytest -q`，预期 118 passed；在 `frontend/` 运行 `npm.cmd --cache ../.cache/npm test` 预期 28 suites、134 pass、0 fail、0 skipped，再运行构建。
