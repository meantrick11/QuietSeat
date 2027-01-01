# 本轮验收（round-02 限定返工）

## 环境与变更

本轮按用户原话执行 `reject → retry`，在原分支 `feat/m7.2-statistics-api` 完成两项限定返工；round-01 全部封存证据、自动清单与历史测试保持不变。核心统计 SQL、A16 对账、真实并发快照与 round-01 已认可的 EXPLAIN 基线未改动；未修改 M7.1 四个正式视图、表结构、索引、触发器、前端、scripts、Harness、Hooks、依赖或历史证据；真实数据库只操作授权 `127.0.0.1:5432/quietseat_test`。

变更仅限：

- `backend/app/services/statistics.py`：`_parse_room_id` 在 `int()` 转换前检查 ASCII 纯数字格式与 19 位长度上限，再校验 `1..9223372036854775807`；非法值在进入事务/统计仓储前抛出 422。
- 同文件新增 `StatisticsInconsistent`（500 `STATISTICS_INCONSISTENT`，固定脱敏消息“统计数据不一致，请稍后重试”）与内存校验函数 `validate_admin_dashboard`、`validate_student_statistics`、`validate_heatmap_payload`，并在三个统计服务返回前调用；不增加数据库查询、不修正数值、不静默补零。
- `backend/tests/test_statistics.py`：新增超长 `room_id` 正反例与受控仓储替身一致性守卫测试；`docs/design.md`、`README.md`、`execution.md` 同步验证与错误说明。
- 计划承诺核对：批准计划实施方案中“响应生成后校验分子不超分母、日期齐全无重复、168 格齐全、日累计等于汇总等不变量”为初版遗漏，本轮按要求补齐；其余 SQL/API、权限、只读快照、清理与性能承诺已落实，未扩大返工范围。

## 实测结果

- **修复前失败复现（先红后绿）**：`manual/stats-rework-red.txt` 记录新增 4 项测试失败：4500 位纯数字 `room_id` 在整数转换时触发 `ValueError: Exceeds the limit (4300 digits)`（HTTP 500）；受控仓储替身下旧实现仍返回 HTTP 200，`current.occupied=2`、`capacity=1`、`occupancy_rate=2.0`、`days=[]`、`heatmap.cells=[]`；守卫类尚未存在。
- **room_id 修复与正反例**：`manual/stats-room-id.txt` 通过。真实 HTTP 日志 `manual/stats-api.txt` 记录：正常 dashboard/heatmap 200、既有空间 200、bigint 最大值 `9223372036854775807` 解析合法后按不存在返回 404；最大值加一 `9223372036854775808`、20 位数字、4500 位数字、非数字 `12a` 在 dashboard 与 heatmap 均返回 422 `VALIDATION_ERROR`（不再 500）。测试同时以仓储替身哨兵证明非法值在进入统计仓储/事务前被拒绝；未使用全局 `Exception` 捕获掩盖问题。
- **一致性守卫正常路径**：原 8 项统计测试与新增测试共 12 项全部通过；正常 A16、边界、排行、权限、只读与真实连接屏障快照契约保持不变，正常接口响应字段未改变。守卫全部基于内存结果与请求日期范围，不新增数据库查询、不按日 N+1。
- **一致性守卫异常路径（受控仓储替身，非真实数据库故障）**：`manual/stats-guard-injection.txt` 记录 3 项守卫测试通过。对 Codex 报告的注入值（occupied=2/capacity=1、空 days、空 heatmap）返回 HTTP 500、`code=STATISTICS_INCONSISTENT`、固定脱敏消息，响应不包含内部数值或字段细节；另以受控数据覆盖 occupied/capacity 负数或布尔、signed>eligible、计数负数、days 缺失/乱序/越界、heatmap 少于/重复/非法 weekday/hour/负或布尔分钟、学生 sessions 分钟与逐日/累计不一致、完成场次不一致、session 日期越界、汇总与逐日不一致及零分母比率非 `null`，均被拒绝；零分母正确为 `null` 的正常负载通过。上述故障由测试替身注入，不声称为真实数据库故障。
- **真实数据库结果与清理**：`manual/stats-db.txt` 记录真实数据库统计测试 12 passed、完整后端 130 passed（118 既有 + 12 统计）、`views_digest` 执行前后稳定摘要一致；最终九表 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，4 个正式视图与 10 个触发器保留，无 `m72` 标记残留。`manual/stats-final.txt` 显示回环测试账号/会话清理后稳定摘要 `post_cleanup_stable_match=true`，8000/5173 已关闭。
- **核心性能与计划承诺**：核心 SQL、视图与查询数量未变；round-01 已认可的 Q2/Q4/Q5 `EXPLAIN (ANALYZE, BUFFERS)` 基线保持有效，守卫不增加查询；批准计划中其他技术承诺已逐项核对，除本轮补齐的响应一致性守卫外未发现遗漏。未新增索引、依赖或前端改动。

## UI 联调

本轮未修改前端，仅按 Harness 必测 `ui` 重新执行既有页面真实烟测：临时回环 uvicorn（8000）与 Vite（5173），管理员登录既有 `/admin` 1440×900（“空间一览”“今日预约”与真实空间加载，scrollWidth=1425 无横向溢出），学生登录既有 `/home` 390×844（真实空间加载，scrollWidth=390 无横向溢出，底部导航“首页探索空间我的预约”），两页错误事件均为 0；真实 PNG 为 `manual/stats-ui-admin-1440.png` 与 `manual/stats-ui-student-390.png`，不冒充 M7.3 统计页面。

## 回归与风险

- Harness 原生 `static` PASS、`build` PASS、`regression` PASS；round-02 `regression` 显示后端 130 passed（118 既有 + 12 统计）、前端 28 套件 134 项 134 pass、`vue-tsc --noEmit` 与生产构建通过；原有 126 项后端与 134 项前端全部保留，无跳过或删除。
- 证据：自动项 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt`、`manifest.json`；人工项 `manual/stats-rework-red.txt`、`manual/stats-db.txt`、`manual/stats-guard-injection.txt`、`manual/stats-room-id.txt`、`manual/stats-api.txt`、`manual/stats-ui.txt`、`manual/stats-ui-admin-1440.png`、`manual/stats-ui-student-390.png`、`manual/stats-final.txt`、`manual/external.json`；round-01 证据保持不变。
- 剩余风险与边界：一致性守卫是服务层内存防御，不替代数据库约束、SQL 正确性或 UI 校验；受控替身测试只证明守卫对异常数据的拒绝逻辑，不描述为真实数据库故障；A16 仅 SQL/API 层验证，M7.3 页面/URL 状态/完整 UI 三方对账未实施；性能基线为演示数据单次代表性计划，优化留待 M8。未执行 accept、commit、push、merge 或进入 M7.3。

## 用户复验

1. 在 `backend/` 临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD` 后运行 `../.venv/Scripts/python.exe -m pytest -q tests/test_statistics.py`，预期 12 passed；运行完整 `pytest -q` 预期 130 passed。
2. 在项目根目录临时提供数据库凭据后分别以 `room_id=9223372036854775807`、`9223372036854775808`、20 位数字、4500 位数字与 `12a` 请求 `GET /api/admin/dashboard` 与 `GET /api/admin/heatmap`，预期最大值 404、其余 422，无 500；正常参数仍 200。
3. 核对 `docs/tasks/active/M7.2/evidence/round-02/` 的 `results.json`、`report.md`、自动 `manifest.json`、人工 `manual/external.json`、守卫/参数/API/DB/UI/清理日志与两张 PNG；确认九表基线、4 个正式视图、10 个触发器保留，无临时对象或服务残留，round-01 证据未改。
4. 核对受控注入测试仅使用测试内仓储替身，不修改真实数据库或统计 SQL；正常响应仍满足原接口契约。
