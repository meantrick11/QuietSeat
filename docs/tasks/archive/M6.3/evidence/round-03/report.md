# 本轮验收（round-03 限定返工）

## 环境与变更

本轮按用户驳回原话对 M6.3 执行限定返工，分支仍为 `feat/m6.3-admin-frontend`，保留 `round-01`、`round-02` 全部历史证据并新增 `round-03`。真实测试仅使用本机回环 `127.0.0.1:5432/quietseat_test` 与唯一标记 `m63r` 临时夹具（2 名临时管理员、1 名临时学生、临时空间/4 座位/7 日计划/临时预约与相关审计）；凭据与会话仅通过临时进程环境或回环 Cookie 使用，不写入仓库、日志、截图或证据。未修改后端业务代码、API 契约、数据库结构、正式 10 个触发器与 3 个函数、依赖或锁文件、Harness、Hooks 与历史封存证据，未进入 M7。

- 回执恢复与审计基线：`frontend/src/lib/adminConsistency.ts`、`adminRecovery.ts`、`adminIntent.ts` 与新增 `adminTime.ts`。`AuditEvidence` 保留真实审计 id、created_at、operator_id、operator_role、operation、table_name、record_id 与前后值；恢复要求目标资源唯一匹配且当前状态满足，并在本次提交后仅存在一条候选审计满足操作者 ADMIN、业务表/记录键/事件类型、时间范围（审计编号大于写入前同范围基线最大编号、时间不早于服务器基线时间）与精确方向变化（按座位状态、房间启停、周计划 INSERT/UPDATE/DELETE、临时闭馆、管理取消、学生限制/解除、新建房间分别定义）；UPDATE 仅校验实际变化字段，缺失字段不匹配，旧值等于目标值、反向变化、历史记录、其他操作者、多条候选或多资源匹配均不能确认成功；无唯一可归属审计时返回 `satisfied-unproven` 或 `pending`。不修改后端契约。
- 意图覆盖保护与身份隔离：意图升级为版本 2，带唯一意图标识、账号 id 与写入前审计基线；同一账号同一浏览器会话已有未决写入时 `saveAdminIntent` 拒绝覆盖，全部 8 个管理写入口统一经 `prepareAdminIntent` 检查并阻止二次写入；只允许匹配账号与意图标识的清除；所有异步回调捕获发起时账号与意图身份，写入前与响应后均校验当前账号，旧账号晚到响应不继续写入、不清除新账号意图、不污染新账号页面/缓存/核对结果；新增明确说明后果的“放弃待核对操作”确认弹窗。
- 时间语义：带时区绝对时间统一按时间点比较（支持 UTC、上海偏移、秒与小数秒、偏移规范化），可空时间区分 null/空值与无效值；周计划本地时间统一为 `HH:MM`（兼容 `HH:MM:00`），未配置/无效时间不匹配；覆盖闭馆与学生限制核对。
- 移动端视觉与产品文案：工作台移动端问候区改为文字列与插画列分离网格（≤820px 插画 88px，≤380px 72px），不改动已通过的桌面布局与地图设计；工作台指标说明改为“已启用空间占全部空间的比例”“今日待签到预约，含尚待结算记录”“所有空间中正在维修的座位”“当前处于预约限制期的学生”，最近操作与各管理页使用业务中文名称（学生账户、预约记录、违约记录、开放计划等），移除服务端/筛选参数/原始表名/原始字段键等技术表述，准确的业务提示保留。
- 测试：新增 `frontend/tests/adminRecovery.test.ts` 并显式加入 `frontend/package.json` test 脚本，既有 `adminClient.test.ts`、`adminLogic.test.ts` 与 20 套件 101 项基线保留；新增测试通过真实 `recoverAdminIntent`、API 客户端与受控 HTTP Response 覆盖全部要求场景。文档同步更新 `docs/design.md`、`README.md`。

## 实测结果

- 先复现修复前失败：使用实际 `recoverAdminIntent`、API 客户端与受控 HTTP Response 复现旧历史审计返回 confirmed、反向方向审计返回 confirmed、多条匹配审计返回 confirmed；使用实际 `saveAdminIntent` 复现同一账号第二次保存返回 true 并覆盖第一条意图，4 项断言均失败后再最小修复。
- Harness 固定项：`static` PASS（check_project 582 files / 10 stages / 20 cases，193ms）；`build` PASS（vue-tsc --noEmit + vite build，4377ms）；`regression` PASS（check_project + 后端 118 passed in 244.25s + vue-tsc + vite build，249842ms）。
- 前端正式入口：`npm test` 输出 28 suites、130 tests、pass 130、fail 0、cancelled 0、skipped 0（既有 101 项基线 + 原 15 项 + 新增 `adminRecovery.test.ts` 14 项）；`adminClient.test.ts`、`adminLogic.test.ts` 保持通过；无依赖或锁文件变化。
- 真实数据库/API 恢复场景（`logs/admin-api.txt`、`logs/admin-db.txt`、`logs/admin-ui.txt`）：真实提交后响应丢失（数据库 A01=MAINTENANCE、仅 1 次 PATCH、意图未存原因）→强刷后仅 GET 只读核对以当前操作者唯一审计 #24493 确认成功并清除；仅存在历史相同审计时基线 #24496 排除旧记录返回 satisfied-unproven；真实管理员乙（operator 7840）完成 A03 同目标而管理员甲（7839）未送达提交返回 satisfied-unproven；真实管理员甲多条候选审计 #24500 与 #24498 返回 pending；未决意图存在时跨页面新建空间第二次写入被阻止（POST=0）、强制刷新保留同一意图 id、切换管理员乙不显示他人意图且重新登录甲恢复本人意图、显式放弃确认后清除；真实 PATCH 成功后刷新 GET 受控失败仍仅 1 次 PATCH 且意图已清除，不重复写入。
- 真实数据库对账：夹具按临时操作者、房间/座位/计划/预约精确归属与精确审计主键清理（`deleted_audit_ids=35`，幂等复查 `cleaned=true`），最终 `quietseat_test`：users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300/CHECKED_IN 100/COMPLETED 8000/CANCELLED 800/NO_SHOW 800）、violations=800、audit_logs=0、sessions=0、受限 60；正式 10 个触发器与 3 个函数保留；m63 残留触发器/函数/用户/房间与临时会话均为 0；`users_id_seq` 仅前进未重置；`database/tests/integrity.sql` 退出码 0 且回滚残留计数 0 0 0、A03 A04 通过；`database/examples/baseline.sql` 退出码 0；回环 uvicorn/Vite 已停止，临时脚本与夹具状态已清理。
- 时间语义自动化：覆盖 UTC 与上海偏移同一时间点、小数秒相同/不同、省略秒、null/空值、无时区/非法日期/越界时间、周计划秒格式/未配置/无效时间，全部通过并用于闭馆、学生限制与周计划恢复核对。

## UI 联调

- 本轮仅调整移动端工作台布局与用户文案，未改动桌面布局与地图设计。最终源码下使用 ego-browser 在真实回环服务重新采集 51 张 PNG（`logs/admin-ui.txt` 含 IHDR 尺寸、字节数、sha256 与测量数据，`manifest.json` 同列）：桌面 1440×900 核心页面/新建预览/座位地图/七日计划/闭馆/预约详情/学生/违约/审计差异/冲突弹窗；移动 390×844 核心页面、抽屉、地图、弹窗与审计差异；1024×768、768×1024、320×568 各含房间地图、座位维修弹窗与长文本审计详情。
- 五视口工作台复测：1440×900、1024×768、768×1024、390×844、320×568 均无横向溢出；按实际文本渲染行（Range client rects）与插画 SVG 区域比较均零重叠（1440 文本最大右边界 673.06 < 插画左 867.34；1024 625.49 < 627.61；768 336.8 < 630.67；390 254.22 < 268；320 200.6 < 214），390×844 与 320×568 工作台截图已重新采集，指标说明与最近操作均为业务中文表述且不含原始技术术语。
- 恢复异常状态截图与数据：`rework-01-unknown-banner-1440.png`、`rework-02-recovered-confirmed-1440.png`、`rework-03-satisfied-unproven-1440.png`、`rework-04-abandon-dialog-1440.png`、`rework-05-other-admin-unproven-1440.png`、`rework-06-multiple-candidates-pending-1440.png`、`rework-07-pending-blocked-1440.png`、`rework-08-account-isolation-1440.png`、`rework-09-refresh-failed-no-repeat-1440.png`、`mobile-14-pending-banner-390.png`、`mobile-15-abandon-dialog-390.png`。受控传输注入仅在页面 fetch 层临时替换（已提交后丢失响应、请求未发出、目标状态已满足的历史审计反例、刷新 GET 失败、多条候选响应），与真实数据库/API、真实管理员乙写入及纯逻辑/受控 HTTP Response 测试分层，不冒充真实网络故障。
- 100% 证据来自本轮最终源码的真实实现截图，未使用原型截图或修改前截图；历史 `round-02` 截图保留未改动。

## 回归与风险

- 完整回归：后端 118 passed、前端 28 套件 130 项通过、静态检查/类型检查/构建通过；无新增依赖或锁文件变化；未修改后端/数据库结构/触发器/Harness/Hooks/历史证据。
- 保留风险与边界：无服务端幂等键时，客户端只能以写入前同范围审计基线与唯一匹配审计作保守归属判断，无法证明时保持 satisfied-unproven/pending；基线读取失败时本轮选择不发送写请求（提示重试），不静默降级；审计归属仍受 M6.2 已披露可信边界约束；受控传输故障由页面 fetch 注入承担，不冒充真实网络；复杂统计/热力图仍留待 M7。
- 未进入 M7，未自行 accept、commit、push 或 merge。

## 用户复验

1. 在 `frontend/` 运行 `npm.cmd --cache ../.cache/npm test`，预期 28 suites、130 tests、fail 0、skipped 0；运行 `npm.cmd --cache ../.cache/npm run build` 预期类型检查与生产构建通过。
2. 在项目根目录设置临时 `PGPASSWORD` 与 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test`，在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`，预期 118 passed。
3. 核对 `docs/tasks/active/M6.3/evidence/round-03/` 的 results.json、report.md、logs/admin-ui.txt、logs/admin-api.txt、logs/admin-db.txt、logs/frontend-tests.txt、manifest.json 与 51 张 PNG，重点检查五视口工作台测量与异常状态截图。
4. 需要复验数据库只读校验时运行 `database/tests/integrity.sql` 与 `database/examples/baseline.sql`，预期退出码 0、残留计数 0 0 0 与 A03 A04 通过；核对最终测试库九表基线、`audit_logs=0`、正式 10 个触发器与 3 个函数及无 m63 临时对象。
