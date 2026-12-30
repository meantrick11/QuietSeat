# 本轮验收

## 环境与变更

实施分支 `feat/m6.3-admin-frontend` 基于已归档 M6.2 的 develop `dee9bd3644bbb7f4f570f509ad54c915ab637fee`。真实测试仅使用本机回环 `127.0.0.1:5432/quietseat_test`，凭据仅通过临时进程环境变量传入，不写入仓库、日志、截图或证据；未新增依赖、未修改 package-lock.json、未修改后端业务代码/API 契约/数据库结构/正式 10 个触发器与 3 个函数、未修改 Harness、Hooks、历史封存证据，未进入 M7。临时夹具全部使用唯一标记并在测试后按明确归属（临时用户/房间/座位/计划/闭馆/预约/违约对象、临时操作者、精确审计主键与表名+record_id 精确键）清理，不按最大 ID、时间范围、全表或宽泛原因删除。

- 新增管理端布局与路由：`/admin` 工作台、`/admin/rooms`、`/admin/rooms/:id`、`/admin/reservations`、`/admin/users`、`/admin/violations`、`/admin/audit-logs`；`/pending` 兼容重定向 `/admin`；ADMIN 登录默认 `/admin`；学生端路由、角色校验与返回地址安全白名单保持不变。修改 `router/index.ts`、`sessionGuard.ts`、`App.vue`、`main.ts`、新增 `layouts/AdminLayout.vue` 与 `views/admin/*`。
- 新增 `api/admin.ts` 与 `lib/adminFormat.ts`、`adminIntent.ts`、`adminConsistency.ts`、`adminRecovery.ts`、`stores/admin.ts`：真实接口字段/筛选/分页封装；统一 ApiError 白名单解析管理附加字段 `conflict_count`、`conflicts`、`current`、`existing_id`、`field` 并保留 401 全局处理与学生端行为；工作台真实指标口径；冲突摘要与草稿保留；最小非敏感操作意图按账号隔离与仅 GET 回执未知核对。
- 扩展复用组件：`SeatMap.vue` 增加 admin 变体，使维修/停用及存在有效预约的座位均可由管理员选择，保持学生端逻辑与 101 项基线不变；`AppDialog.vue` 增加可选 `initialFocus` 以改善长弹窗初始焦点与滚动位置；新增 `AdminPagination.vue`、`AdminConflictList.vue`、`styles/admin.css`。新增空间使用真实布局预设生成 seats[] 坐标与 schedules[] 并展示座位数量、编号、设施、开放计划与初始停用预览。
- 修改 `frontend/vite.config.ts` 将 `/api` 代理改为 `changeOrigin: false` 保留浏览器 Host，使管理写同源校验在开发代理下与生产同源一致，不绕过服务端防护。
- 测试：新增 `frontend/tests/adminClient.test.ts` 与 `adminLogic.test.ts`，在 `frontend/package.json` test 脚本显式加入；更新 `redirect.test.ts` 管理员默认目标断言 `/pending`→`/admin`（原因：批准的管理端入口变更；学生端规则断言全部保留）。
- 文档：`docs/design.md` 新增管理端界面路由、真实指标口径、错误结构、冲突与意向恢复、原型偏差/接口缺口、Vite 代理与测试入口说明；`README.md` 同步管理端已实现范围。

## 实测结果

- Harness `static` PASS（check_project 574 files）；`build` PASS（vue-tsc + vite build）；`regression` PASS（后端 118 passed in 204.37s，既有 108 项 + 10 项 audit 全部保留）；前端正式入口 `npm test` 25 套件 116 项通过（既有 20 套件 101 项 + 新增 15 项），失败 0、跳过 0。管理员 redirect 断言适配原因已记录，学生端断言未变。
- 真实数据库/API 场景（独立临时夹具，`logs/admin-api.txt` 与 `logs/admin-db.txt`）：权限矩阵匿名/过期 401、学生 403、管理员 200；两管理员同一座位与同一开放计划旧值竞争 200/409 STALE_WRITE、current 展示最新值、数据库终值正确且仅一条成功审计；有效预约冲突 409 conflict_count/conflicts 与数据库原值不变；A23 已签到维修冲突且管理取消 409 RESERVATION_STATE_CONFLICT；管理取消 200、重复取消保留首次原因与时间、学生重新抢座 201 后管理员再次维修仍 409 且无成功审计、二次取消后维修 200 且数据库 MAINTENANCE；闭馆冲突 409、成功 201、重复 409 existing_id；限制 200、旧值 409 STALE_WRITE、解除 200 且违约保留；学生端 seats/availability 与 get_available_seats 一致（20）且 A18 为 MAINTENANCE；审计逐项对账通过，无 scrypt/password_hash/token_hash/cookie 敏感泄漏。
- 目标真实数据库回归 42 passed（test_admin、test_admin_concurrency、test_audit，89.32s）；`integrity.sql` 退出码 0 且回滚残留 0 0 0；`baseline.sql` 输出 `a05 = PASS`。
- 最终测试库核对：users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300/CHECKED_IN 100/COMPLETED 8000/CANCELLED 800/NO_SHOW 800）、violations=800、audit_logs=0、sessions=0、受限用户 60；正式 10 个触发器与 3 个函数保留；m63 临时触发器/序列/用户/房间均为 0；users_id_seq 仅正常前进未重置；临时夹具清理 `cleaned=true`、`audit_logs=0`、`users_left=0`、`rooms_left=0`；回环 uvicorn/Vite 已停止，临时脚本已清理。
- 13 类数据一致性分层：真实数据库/API 覆盖 DC01 双管理员旧值竞争、DC03/DC05 冲突与取消重抢再次拒绝、DC04 重复取消、DC06 已签到保护、DC12 学生余量与地图、DC13 审计对账；真实浏览器覆盖 DC02 STALE_WRITE 草稿保留与最新差异、DC03 12 条冲突总数/前 10 条与 A23 保护、DC04/DC05 取消重试与二次拒绝、DC07 连续点击仅 1 条审计、DC08 页面内受控 fetch 丢失响应后强刷待核对→只读核对证明成功且未自动重发、DC11 学生访问管理端重定向与课程/角色隔离、DC12 学生地图显示 maintenance、DC13 审计详情；纯逻辑测试覆盖 DC07 WriteGate 拒绝重复触发、DC08 其他管理员完成相同操作/多匹配/查询失败保持待核对、DC09 写入结果未知分类与不自动重试、DC10 迟到响应版本/Abort 逻辑（沿用 M5 协调器测试）及 DC11 账号意图隔离。受控传输故障为页面 fetch 层注入（服务端已提交后丢失响应），不冒充真实网络。

## UI 联调

- 按批准采用两轮视觉流程：第一轮使用 ego-browser 对照 QuietSeat-M6.html 与 8 张参考截图自查，发现并限定迭代移动端座位地图紧凑布局（真实坐标 seatLayout 紧凑度量）、表格名称/说明换行、移动端空间行箭头换行、弹窗初始焦点导致长内容滚动到底部（新增 AdminDialog 可选初始焦点，冲突弹窗顶部显示总数/前 10 条，审计详情顶部可读）及移动端 hero 文案遮挡；第二轮冻结源码后重新创建临时夹具采集全部正式证据，未引用修改前截图。
- 第二轮正式证据 52 张真实 PNG（`logs/admin-ui.txt` 记录视口、DPR、scrollWidth、弹窗矩形/滚动高度、焦点、命中、场景文本与每张 PNG IHDR 尺寸与实际字节数，errorEvents=0）：桌面 1440×900 25 张覆盖工作台、空间列表、新建空间预览/重复资源/创建后初始停用、座位维护地图、12 条冲突截断、已签到保护、A18 冲突取消→学生重新抢座再次拒绝→二次取消→维修成功、STALE_WRITE 草稿、长中文审计、受控回执丢失与只读核对确认、存储失败禁止发送、双击一次提交、七日计划编辑、临时闭馆创建、预约详情、学生限制弹窗、违约、审计列表与差异详情；移动端 390×844 13 张覆盖全部核心页面、抽屉、地图、弹窗与冲突；1024×768、768×1024、320×568 各 4 张覆盖工作台、房间地图、座位维修弹窗与长文本审计差异，记录 elementFromPoint 命中确认按钮、弹窗焦点在框内、Esc 关闭后焦点归还“设为维修”，320 视口审计详情对话框可内部滚动且无横向溢出；学生端登录后访问 `/admin` 重定向 `/home`，`/rooms/:id` 地图 A18/A04/A09 均为 maintenance，与管理员和数据库一致（`student-01-room-maintenance-1440.png`）。
- 视觉延续 M5 松绿/暖白/陶土、宋体标题、系统无衬线正文、等宽数字、原创品牌/钟楼/自习室 SVG、8px 间距、细边框与圆角；桌面侧栏、地图与右栏、移动端抽屉/自然流式/安全区；不将原始 JSON 作为审计主界面，字段标签与变更前/后差异可读，空值/缺失/复合键/长中文/日期清晰。全部原型固定日期、演练时钟、预置身份、内存数据与固定数量已移除；未使用原型截图或修改前截图作为实现证据。

## 回归与风险

- 完整回归：后端 118 passed、前端 25 套件 116 项（101 基线 + 15 新增）通过、静态/类型/构建通过；无新增依赖或锁文件变化。
- 原型偏差与接口缺口已披露：无 dashboard/heatmap，工作台仅真实接口组合口径（已启用空间不代表当前开放；今日待签到为上海今日 BOOKED 总数可能含未结算；维修座位全量分页汇总；受限学生 restricted=true）；无单预约查询，详情用列表行真实字段，冲突直接以冲突条目打开管理取消/只读说明，q 不用于预约编号精确查找；无管理员姓名接口，审计操作者显示角色/编号/系统；审计无自由文本搜索；违约只读按 user_id/reservation_id/日期；闭馆仅查询与新增；房间列表不显示每日开放时间与推断开放状态；新建空间布局预设生成真实坐标与设施/计划，不写 layout_config/image_url。
- 风险与边界：受控传输故障为页面 fetch 注入而非真实网络；多浏览器同时操作在当前证据中由真实浏览器 + 独立管理员/学生会话 API 请求与 M6.1 真实数据库连接屏障互补；会话过期由真实 API 过期会话 401 与 M5 认证回归覆盖；工作台单指标失败由独立请求与局部错误状态实现，未伪造 0；正式审计触发器、演示数据与后端契约未变更；清理严格按精确归属，未误删其他会话或演示数据。
- 未进入 M7 统计与热力图，未建设原型中未实现的后端契约；后续若需管理员姓名解析、单预约详情/预约编号精确查询或闭馆撤销，应另立任务与授权。

## 用户复验

1. 在项目根目录设置临时 `PGPASSWORD` 与 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test`，在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`，预期 118 passed。
2. 在 `frontend/` 运行 `npm.cmd --cache ../.cache/npm test`，预期 25 套件 116 项通过、失败 0、跳过 0；运行 `npm.cmd --cache ../.cache/npm run build` 预期类型检查与生产构建通过。
3. 在项目根目录运行 `psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/integrity.sql` 预期退出码 0 且残留计数 0 0 0；运行 `database/examples/baseline.sql` 预期 `a05 = PASS`。
4. 核对 `docs/tasks/active/M6.3/evidence/round-02/` 的 results.json、report.md、logs/admin-ui.txt、logs/admin-api.txt、logs/admin-db.txt、logs/frontend-tests.txt 与 52 张 PNG；核对最终测试库九表基线、`audit_logs=0`、正式 10 个触发器与 3 个函数、无 m63 临时对象与临时进程。
