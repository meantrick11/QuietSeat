# 本轮验收（round-04 最后一次限定返工）

## 环境与变更

本轮按用户驳回原话对 M6.3 执行最后一次限定返工，分支仍为 `feat/m6.3-admin-frontend`，完整保留 `round-01`、`round-02`、`round-03` 历史证据并新增 `round-04`。真实测试仅使用本机回环 `127.0.0.1:5432/quietseat_test` 与唯一标记 `m63q` 临时管理员及浏览器创建的两间 M63Q 临时空间；凭据与会话仅通过临时进程环境或回环 Cookie 使用，不写入仓库、日志、截图或证据。未修改后端契约、数据库结构、触发器、依赖或锁文件、Harness、Hooks 或历史封存证据，未进入 M7。

- P1 新建空间回执核对：`adminRecovery.ts` 的 create-room 恢复在名称/楼宇/楼层唯一匹配基础上，额外使用真实管理房间列表 API 返回的 `seat_count` 核对持久化意图中的 `seatCount`；只有预期与真实 `seat_count` 均为正安全整数且相等时才满足目标状态，数量不一致、缺失或非法值均不 satisfied，从而不能返回 confirmed。保留操作者 ADMIN、审计基线、资源唯一性、审计事件类型与方向校验。修正既有新建空间正向夹具中 16 座意图搭配 1 座房间的错误口径，并拆分 4 个独立测试覆盖 16/16、16/8、缺失字段、非法值（字符串/null/-1/0/16.5/布尔）。
- 其他恢复类型字段审查：逐项核对座位状态、房间启停、周计划新增/修改/移除、临时闭馆、管理取消、学生限制/解除与新建房间的持久化目标字段；确认唯一同类缺陷为新建空间 `seatCount` 未参与最终状态核对并已修复；学生限制的 `expected_updated_at` 是写入并发前置条件而非成功后状态校验字段，无其他同类缺陷。
- P1 提交快照一致性：`AdminRooms.vue` 确认创建时先生成不可变业务快照（名称、楼宇、楼层、描述、原因、布局行列与座位数、开放时间、排序后的开放日、设施布尔），输入校验、审计基线查询、非敏感意图与实际 POST 共用该快照；原因全文与描述只保存在内存快照，不进入持久化意图。排查并修复其余全部管理写入口（座位状态、空间启停、周计划、临时闭馆、房间详情管理取消、预约管理取消、学生限制/解除）的异步窗口，确认时捕获目标旧值/新值/时间/原因等快照并用于准备意图与实际 HTTP 写入；提交期间弹窗内全部可编辑表单控件显式 `:disabled`（新空间 18 个控件全部实测禁用），保留账号切换检查、旧响应隔离、重复提交锁与不自动重发。
- 移动端日期眉题：工作台日期眉题改为正常间距与“· 周三”，移动端收紧字号/字距并在 ≤380px 取消字距与换行，390px 与 320px 均单行显示，不遮挡插画。
- 证据管理：本轮严格使用 Harness 原生 `task.py run` 重新采集 `static`、`build`、`regression`，从未编辑或重建自动采集 `manifest.json`；截图清单独立保存为 `screenshots-manifest.json`。保留 round-03 全部历史文件，不再人工修复自动清单。

## 实测结果

- 先复现修复前失败：新增 16/8 反例在修复前返回 `confirmed`（断言失败），随后最小实现并通过 16/16、16/8、缺失与非法值全部测试。
- Harness 原生固定项：`static` PASS（check_project 585 files / 10 stages / 20 cases，237ms）；`build` PASS（vue-tsc --noEmit + vite build，5138ms）；`regression` PASS（check_project + 后端 118 passed in 203.69s + vue-tsc + vite build，209355ms）。
- 前端正式入口：`npm test` 输出 28 suites、134 tests、pass 134、fail 0、cancelled 0、skipped 0（既有 130 项有效覆盖保留，新增 4 项新建空间 seat_count 正反测试单独统计）；类型检查与生产构建通过；无新增依赖或锁文件变化。
- 真实数据库/API 与受控慢审计验证（`logs/admin-api.txt`、`logs/admin-ui.txt`、`logs/admin-db.txt`）：通过 Vite 代理真实登录临时管理员并打开新建空间弹窗，确认 16 座、名称为“M63Q 快照空间二”、楼宇 M63Q、楼层 6、7 日 08:00–22:00、电源设施、原因“M63Q 原始确认原因二”；受控延迟审计基线 GET 期间弹窗 `aria-busy=true`，18 个 `input/select/textarea` 全部 `disabled=true`，确认按钮禁用，基线返回前不保存意图、不发送 POST；延迟期间程序化篡改名称/楼宇/楼层/布局/描述/时间/原因与设施，释放后实际 POST 仅 1 次，请求体、落库房间 GET 详情（id 3103、seat_count=16、A01–A16、7 日计划、电源设施）与审计 INSERT 原因均保持确认时原始快照；持久化意图仅含 `name/building/floor/seatCount`，不含原因全文与描述。
- 真实数据库对账：唯一标记 m63q 临时管理员与 M63Q 临时空间 #3102/#3103 及其座位/7 日计划/会话/审计按精确归属清理，状态文件移除；最终 `quietseat_test`：users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300/CHECKED_IN 100/COMPLETED 8000/CANCELLED 800/NO_SHOW 800）、violations=800、audit_logs=0、sessions=0、受限 60；正式 10 个触发器与 3 个函数保留；m63 残留触发器/函数/用户/房间与临时会话均为 0；`users_id_seq` 仅前进未重置；`database/tests/integrity.sql` 退出码 0 且回滚残留计数 0 0 0、A03 A04 通过；`database/examples/baseline.sql` 退出码 0；回环 uvicorn/Vite 已停止，临时脚本已清理。

## UI 联调

- 本轮不需要大规模视觉调整；最终源码下重新采集 4 张真实浏览器 PNG（`logs/admin-ui.txt` 与独立 `screenshots-manifest.json`）：`round04-01-disabled-during-baseline.png`（慢审计查询期间禁用表单）、`round04-02-created-room.png`（真实创建后的 16 座空间详情）、`round04-03-workbench-390.png`、`round04-04-workbench-320.png`。
- 390×844 与 320×568 工作台复测：`kickerLineCount=1`，日期眉题单行显示且无单字换行；无横向溢出；实际文本渲染行与插画 SVG 区域零重叠（390：文本最大右边界 254.22 < 插画左 268；320：200.6 < 214）；既有 round-03 的 51 张历史截图与前三轮证据完整保留未改动。
- 受控慢审计仅为页面 fetch 层延迟审计基线请求，所有写入均经真实回环后端与真实数据库；程序化 DOM 篡改用于验证内存快照不随响应式表单变化，不代表真实用户可编辑已禁用控件。

## 回归与风险

- 完整回归：后端 118 passed、前端 28 套件 134 项通过、静态检查/类型检查/生产构建通过；无新增依赖或锁文件变化；未修改后端/数据库结构/触发器/Harness/Hooks/历史证据。
- 保留风险与边界：新建空间恢复仍依赖既有管理房间列表与审计基线唯一性；缺少服务端幂等键时无法唯一归属审计仍返回 satisfied-unproven/pending；审计可信边界沿用 M6.2/M6.3 已披露约定；受控延迟与 DOM 篡改仅作为界面/传输验证，不冒充真实网络或真实用户输入；复杂统计/热力图留待 M7。
- 未进入 M7，未自行 accept、commit、push 或 merge。

## 用户复验

1. 在 `frontend/` 运行 `npm.cmd --cache ../.cache/npm test`，预期 28 suites、134 tests、fail 0、skipped 0；运行 `npm.cmd --cache ../.cache/npm run build` 预期类型检查与生产构建通过。
2. 在项目根目录设置临时 `PGPASSWORD` 与 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test`，在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`，预期 118 passed。
3. 核对 `docs/tasks/active/M6.3/evidence/round-04/` 的 results.json、report.md、原生自动采集 manifest.json、独立 screenshots-manifest.json、logs/admin-ui.txt、logs/admin-api.txt、logs/admin-db.txt、logs/frontend-tests.txt 与 4 张 PNG；核对 `manifest.json` 仅含 Harness 原生 static/build/regression 记录。
4. 需要复验数据库只读校验时运行 `database/tests/integrity.sql` 与 `database/examples/baseline.sql`，预期退出码 0、残留计数 0 0 0 与 A03 A04 通过；核对最终测试库九表基线、`audit_logs=0`、正式 10 个触发器与 3 个函数及无 m63q 临时对象。
