# 本轮验收

## 环境与变更

本任务在 `feat/m7.2-statistics-api` 分支（基线 `f36bc30704f842240270d89fa2336c0445f525af`）实施 M7.2，用户批准及三项限定修订记录于 `acceptance.md`。新增 `database/examples/statistics.sql`、`backend/app/api/statistics.py`、`backend/app/services/statistics.py`、`backend/app/repositories/statistics.py`、`backend/tests/test_statistics.py`，修改 `backend/app/main.py`（仅注册统计路由与统计错误处理）并同步 `docs/design.md`、`database/README.md`、`README.md` 与任务材料。

未修改 M7.1 四个正式视图、表结构、索引、触发器、既有业务/认证/管理接口、前端、scripts、Harness、Hooks、历史封存证据或依赖；未新增索引、表、列或依赖。真实数据库操作仅限授权 `127.0.0.1:5432/quietseat_test` 的只读统计 SQL、唯一标记临时夹具与精确清理、受控时钟和真实多连接快照验证；凭据仅通过临时进程环境使用，未进入仓库、日志、截图、执行记录或测试证据。本任务停在 `ACCEPTANCE` 等待独立复核与用户验收；未执行 accept、commit、push 或 merge，未进入 M7.3。

## 实测结果

- **A16 SQL/API 对账**：唯一标记夹具固定 T=`2026-12-30T15:30:00+08:00`；`database/examples/statistics.sql` 与实时回环 HTTP API 分别断言：`current` 1/2=0.5、`summary` 预约 3/学习 90 分钟/违约 1/签到 2/分母 3/签到率 2/3、`days` 单日与 7 天补零、`top_seats` A01=2(rank1)/A02=1(rank2)、`unused_seats=[]`、热力图 168 格中 09/10/11/14/15 点分别 30/60/60/60/60 且总和 270；独立手算与 SQL/API 一致，未用同一实现反向生成期望。
- **S2 修正预期**：S2 的 `study_minutes=0`、`study_days=0`、`completed_count=0`、`no_show_count=1`、`sessions=[]`；对应日期 `days[].no_show_count=1`。测试、API 证据与报告一致，未修改视图或业务口径。
- **S01–S04 边界与异常**：S1 仅返回本人 1 条 A02 完成明细（90 分钟）且不泄露 S2；A16 房间 Q6/Q7 均为空；仅取消房间 Q6 含 Q01 而 Q7 为空。开门计入/关门排除、缺周计划/停用/维修/重叠闭馆不重复扣减、13:55 提前签到前不占用/开始占用/结束释放、截止前 1 秒不入分母/恰好截止计入/逾期 BOOKED 入分母不入 `no_show_count`、09:30–11:00 仅进 09/10 桶、跨月/跨年/闰日与 31 天端点、同名座号跨房、并列第 5 截断、空日与零分母 `null` 均通过；匿名/失效/停用 401、角色越权 403、未知/重复/越权参数、`user_id`、`as_of`、`room_id=0`、非法布尔、未来/逆序/32 天 422、合法不存在房间 404 均通过，错误体仅 `{code,message}`。
- **真实连接屏障快照**：`stats-concurrency.txt` 记录 `timeline=["snapshot_established_after_first_actual_read","other_connection_committed","stats_continues_after_other_commit"]`，统计连接后端 PID `3524` 与另一连接 PID `23680` 不同；首次实际读取建立 `REPEATABLE READ READ ONLY` 快照后，另一连接取消并提交，当前请求的 `reservations_count=1`、`eligible=1`、`top_seats=1`、热力图 10 点 60、`unused_seats=[]` 仍保持旧快照一致；下一次请求读到 `reservations_count=0`、`eligible=0`、`attendance_rate=null`、`top_seats=[]`、热力图全 0、未预约含该座位。dashboard `include_heatmap=true` 的 current/summary/days/top_seats/unused_seats/heatmap 使用同一统计连接、同一快照与同一 T；独立 heatmap 请求拥有自己的快照，不承诺跨请求并发一致。
- **错误候选与只读验证**：测试内受控候选查询显示“含取消记录”返回 4（期望 3）、“座位关联放大”返回 6（期望 3），断言按预期失败，证明判据能捕获语义错误；真实只读 GET 前后九表计数、10 个正式触发器与 4 个正式视图摘要不变，管理员响应不含 `user_id`/学生身份/密码/令牌，学生响应只含本人记录。
- **性能基线（现有演示数据 5 房、216 座、10000 预约，2026-12-01..2026-12-30 全部空间）**：`EXPLAIN (ANALYZE, BUFFERS)` 记录于 `manual/stats-perf.txt`：
  - Q2 趋势聚合：Execution Time 13.035 ms，Buffers shared hit=603；`reservations` 经两个视图分支各做一次 Seq Scan（2980 与 2767 行，过滤移除 7020/7233 行），`seats` 216 行 Hash Join；房间日 125 行聚合为 25 个日期组，最终 30 天补零；无关联放大，但 Q2 存在对预约表的两次扫描，记录供 M8 优化。
  - Q4 热力图：Execution Time 39.796 ms，Buffers shared hit=303；`reservations` Seq Scan 返回 9200 条非取消记录（过滤 800 条取消），按 `study_date` Hash Join 30 天槽后 Nested Loop 24 个小时，时间重叠过滤移除 59448 行，聚合 98 组后补齐 168 格；小时槽与明细交叉 6960 行为主要中间结果，未新增索引，重复扫描/小时展开特征已识别。
  - Q5 热门座位：Execution Time 6.125 ms，Buffers shared hit=304；`reservations` Seq Scan 过滤后 2767 行（移除 7233 行），Hash Join `seats` 216 行、Merge Join `study_rooms` 5 行，聚合 216 个座位计数后 WindowAgg/Incremental Sort 与 Limit 5；无放大。
  - 请求内查询次数：dashboard `include_heatmap=true` 为 5 个仓储查询（Q1/Q2/Q5/Q6/Q4）加独立鉴权，独立 heatmap 为 1 个仓储查询，学生统计为 2 个仓储查询（日聚合与本人完成明细）；全部在单连接单只读快照内，无按天 N+1 与 Python 全量装载。
- **隔离、清理与基线**：夹具与统计测试仅在 `quietseat_test` 使用唯一标记，清理前后 M7.1 `views_digest.sql` 稳定段完全一致；`stats-cleanup-boundary.txt` 显示独立会话预置的房间/座位/2 条审计在 M7.2 夹具清理后逐字段保留（`preserved_other_session=true`），随后仅按自身精确主键清理、残留 0；最终九表 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，4 正式视图与 10 正式触发器保留，8000/5173 已关闭，无临时脚本或标记残留。
- **G09 专项建议落实**：计划摘要实际提示“统计口径”“清理边界”并另查“并发竞争、初始化兼容、跨源一致”；对应落实为 AC02/AC03 独立手算与边界样本、AC06 跨会话保留与精确清理、AC04 真实独立连接屏障快照，跨源一致由 SQL/API 同一 A16 夹具对账覆盖，初始化兼容因不修改视图/初始化而无适用改动；未为命中提示堆砌关键词，建议不替代测试或审批。

## UI 联调

本轮未修改或新增统计页面，仅按 Harness 必测 `ui` 对既有页面做真实浏览器烟测。临时启动回环测试档案 uvicorn（8000）与 Vite（5173）：

1. 管理员登录进入既有 `/admin` 工作台，1440×900 下“空间一览”“今日预约”与真实空间加载完成，`scrollWidth=1425` 无横向溢出，页面错误事件 0；真实 PNG `manual/stats-ui-admin-1440.png`（IHDR 1440×900）。
2. 学生登录进入既有 `/home`，390×844 下真实空间加载完成，`scrollWidth=390` 无横向溢出，底部导航文字“首页探索空间我的预约”，页面错误事件 0；真实 PNG `manual/stats-ui-student-390.png`（IHDR 390×844）。
3. 真实验证结束后关闭本次回环进程并清理临时账号与会话，复核基线；统计页面、URL 状态与完整 UI 三方对账留待 M7.3，未以原型截图或既有页面冒充。

## 回归与风险

- Harness 原生 `static` PASS、`build` PASS、`regression` PASS；round-01 `regression` 日志显示后端 126 passed（118 既有 + 8 新增统计）、前端 28 套件 134 项 134 pass、`vue-tsc --noEmit` 与 Vite 生产构建通过；无新增依赖或锁文件变化。
- 证据：自动项 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt`、`manifest.json`；人工项 `manual/stats-db.txt`、`manual/stats-concurrency.txt`、`manual/stats-api.txt`、`manual/stats-ui.txt`、`manual/stats-perf.txt`、`manual/stats-cleanup-boundary.txt`、`manual/stats-final.txt` 与两张 PNG，均由 `collect` 导入并登记在 `manual/external.json`。
- 剩余风险与边界：性能基线为现有 10k 演示数据的单次代表性计划，不是生产容量/高并发基准；Q2 两次扫描预约与 Q4 小时槽展开已记录，按本轮约定不新增或强制索引、优化留待 M8；A16 仅 SQL/API 层验证，M7.3 页面与完整 UI 三方对账未实施；原型与候选 SQL 仅作设计输入；未修改现有四个正式视图与数据口径。
- 未修改 Harness、Hooks、历史证据；未进入 M7.3，未自行 accept、commit、push 或 merge。审查记录见 `review.md`。

## 用户复验

1. 在项目根目录临时提供数据库凭据后运行 `psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -v d1=2026-12-30 -v d2=2026-12-30 -v rid=<A16房间ID> -v uid=<S1用户ID> -v at=2026-12-30T15:30:00+08:00 -f database/examples/statistics.sql`，核对 Q1 1/2、Q2 3/90/1/2/3、Q4 270/168 格、Q5 A01=2/A02=1；另用仅取消房间运行 Q6 与 Q7 核对差异。
2. 在 `backend/` 临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD` 后运行项目 `.venv` 内 `pytest -q tests/test_statistics.py`，预期 8 passed；完整 `pytest -q` 预期 126 passed。
3. 核对 `docs/tasks/active/M7.2/evidence/round-01/` 的 `results.json`、`report.md`、自动 `manifest.json`、人工 `manual/external.json`、`manual/stats-db.txt`、`manual/stats-concurrency.txt`、`manual/stats-api.txt`、`manual/stats-perf.txt`、`manual/stats-cleanup-boundary.txt`、`manual/stats-final.txt` 与两张 PNG；确认九表基线、4 个正式视图与 10 个触发器保留且无临时对象/服务残留。
4. 如需复验 EXPLAIN：按 `database/examples/statistics.sql` 的 Q2/Q4/Q5 查询在演示规模运行 `EXPLAIN (ANALYZE, BUFFERS)`，核对计划节点、扫描/过滤行数、Buffers 与耗时；本轮不新增索引，优化留待 M8。
