# M6.3 · 管理端前端实施计划

## 建设背景

M6.2 已验收归档，develop 与 origin/develop 同步于 `dee9bd3644bbb7f4f570f509ad54c915ab637fee`；后端已有 M6.1 管理端接口（房间/座位维护、周计划、临时闭馆、学生限制与解除、跨用户预约查询与管理取消）与 M6.2 审计触发器、只读审计日志和违约查询，真实数据库回归 118 项、前端 20 套件 101 项通过。当前前端仅有 M5 学生端与管理员 `/pending` 占位页，管理端页面、路由与交互尚未实现。设计交接目录（QuietSeat-M6.html、README.md、Contract.md、Acceptance.md 及 8 张参考截图）已完整阅读，并用 ego-browser 实际走查原型桌面与移动端：桌面走通静思 A18 设为维修→冲突未保存→处理预约管理取消→返回原维修弹窗重新确认→成功提示与工作台待签到/维修数字变化→审计列表与变更详情；移动端走通 390×844 抽屉导航、空间列表、房间地图标签与维修弹窗；原型使用固定演练时钟、示例身份、内存预约/审计、固定周三可改、固定规则网格与未持久化写入，只能表达布局与操作意图。M6.3 用真实 M6.1/M6.2 API 与数据库完成管理端页面、业务交互、权限隔离、跨页一致性与 A14/A15 端到端验收；M7 统计与热力图不在本项范围。

## 建设目标

交付真实数据驱动、权限隔离、视觉一致且可访问的校园管理端前端。

## 预期成果

- 新增管理端布局与路由 `/admin`（工作台）、`/admin/rooms`、`/admin/rooms/:id`、`/admin/reservations`、`/admin/users`、`/admin/violations`、`/admin/audit-logs`，桌面侧栏约 220px 与移动端抽屉/底部安全区，旧 `/pending` 重定向到 `/admin`，登录后 ADMIN 跳转 `/admin`，学生与未授权身份按 401/403 隔离。
- 页面覆盖：管理工作台；空间管理列表与新建空间；房间详情、座位维护地图、七日开放计划与临时闭馆标签；预约查询、详情弹窗与管理取消；学生查询、限制与解除；违约记录只读列表；审计日志与前后值差异详情；统一加载、空态、错误重试、权限不足与会话过期处理。
- 复用 M5 松绿 `#126349`/暖白 `#F6F7F2`/陶土 `#B55834`/宋体标题/等宽数字 `tokens.css`、`BrandMark`、`AppIcon`、`AppDialog`、`StatePanel`、`RoomCard`、`RoomScene`、`SeatMap`、`seatLayout`、`timeQuery` 与 `dataFlow` 请求一致性工具；不新建第二套地图引擎，不把原型模拟数据、固定日期、演练时钟、预置身份或固定数量写入生产代码。
- 所有工作台数字、列表、详情、冲突与审计均来自真实接口与数据库；分页汇总通过真实 totals 或全量分页读取全部页，不统计当前页冒充全局；不虚构 `/admin/dashboard`、`/admin/heatmap` 等 M7 接口；不修改后端契约、数据库结构、表、列、索引或触发器。
- 完成数据一致性状态机与 13 类专项反例：两管理员同座位/计划竞争、`STALE_WRITE` 保留草稿并展示最新差异、有效预约维修拒绝并定位冲突、管理取消后重试、取消后重新抢座再次拒绝、已签到不可强制取消、写入中防重复提交、回执丢失只读核对、写入成功后查询失败不重复提交、迟到旧响应不覆盖、账号切换/权限过期/缓存隔离、管理维护后学生端余座与地图一致、审计记录与业务修改逐项对账。
- 新增管理端前端逻辑测试与真实浏览器五视口证据：1440×900、1024×768、768×1024、390×844、320×568 的真实 PNG/JPEG、实际尺寸、DPR、scrollWidth、控件矩形、焦点与命中依据；保留后端 118 项、前端 101 项既有基线（合理更新管理员默认路由相关断言并新增管理端测试）；同步设计与管理端使用说明。

## 实施方案

影响范围限于前端管理端路由、布局、页面、API 客户端、状态/一致性逻辑、样式、前端测试及相关文档；兼容现有学生端口路由、学生端页面与 101 项前端测试、后端 118 项测试及全部 M6.1/M6.2 接口请求响应格式、错误码、分页与旧值契约；涉及 `frontend/src/router/index.ts`、`frontend/src/App.vue`、`frontend/src/lib/sessionGuard.ts`、`frontend/src/api/admin.ts`（新增）与 `frontend/src/api/client.ts`、`frontend/src/views/admin/`（新增各页面与子组件）、`frontend/src/components/`（复用并少量提取管理端复用组件）、`frontend/src/stores/admin.ts` 或等价状态模块（新增）、`frontend/src/lib/admin*.ts`（新增状态机/差异/校验纯函数）、`frontend/src/styles/`（新增管理端样式并复用 tokens）、`frontend/tests/`（新增管理端测试与兼容调整）、`docs/design.md`、`README.md` 与任务材料；不修改后端 `backend/app/**`、`backend/tests/**` 既有业务契约、`database/**`、`scripts/**`、Harness、Hooks、历史封存证据或依赖。

### 页面—组件—接口映射与真实字段核对

后端事实基线（M6.1/M6.2 实测）：所有 `/api/admin/*` 复用 `require_admin`，匿名/过期/停用 401，学生/受限学生 403；错误体 `{code,message}`，管理错误额外白名单 `conflict_count`、`conflicts`、`current`、`existing_id`、`field`；写操作 `reason` 为 1–200 字非空白文本且同源校验；列表 `page` 从 1、`page_size` 默认 20 最大 100，返回 `{items,total,page,page_size}`；日期筛选按上海日区间；时间使用带偏移 ISO 8601。

| 页面/路由 | 主要组件与复用 | 真实接口与字段 | 原型偏差与处理 |
|---|---|---|---|
| 布局 `/admin` 系列 | AdminLayout、侧栏、移动抽屉、面包屑、退出、AppDialog、StatePanel | 会话 GET /api/auth/me；写接口 reason/expected/错误码 | 移除演练时钟、离线徽标、重置演练、固定管理员名；显示当前登录用户真实姓名/角色与退出；移动端抽屉支持打开/关闭/Esc/点击外关闭与焦点归还 |
| 工作台 `/admin` | 工作台卡片、空间一览、今日预约、最近操作、插画 | GET /api/admin/rooms（全部分页 + status=ACTIVE total）；GET /api/admin/reservations?date=上海今日&status=BOOKED/CHECKED_IN；GET /api/admin/users?restricted=true；GET /api/admin/audit-logs?page=1&page_size=3 | 无 dashboard/统计接口：开放空间=ACTIVE 总数/全部总数（rooms total），今日待签到=date=今日且 status=BOOKED 的 total，维修座位=全部分页 rooms 的 maintenance_count 之和，受限学生=restricted=true 的 total，最近操作=真实 audit-logs 前 3（当前库为空显示空态）；不显示原型“闭馆中/未开放”推断状态与虚构数字；卡片下钻带对应筛选参数 |
| 空间管理 `/admin/rooms` | 筛选工具、空间表格/卡片、分页、新建空间弹窗 | GET /api/admin/rooms?q&status&page&page_size；POST /api/admin/rooms | 列表仅有 name、building、floor、description、status、seat_count、maintenance_count，不显示原型“周三开放”；停用空间可查；分页显示 total 与页码；新建空间以布局预设生成真实 seats[] 坐标（座号/position_x/position_y/rotation/设施布尔）与 schedules[]（开放日与 HH:MM 时段），提交 reason，成功 201 后进入新房间；重复楼宇/楼层/名称、座号、坐标返回 409 DUPLICATE_RESOURCE 或 422 VALIDATION_ERROR 并展示字段，不写入 layout_config/image_url |
| 房间详情 `/admin/rooms/:id` | 返回面包屑、状态标签、停用/启用、标签页、SeatMap、座位维护面板、RoomScene、确认弹窗 | GET /api/admin/rooms/{id}（含 layout_config、7 日 schedules、完整 seats、seat_count、maintenance_count）；PATCH /api/admin/rooms/{id} changes/expected；PATCH /api/admin/seats/{id} changes/expected；GET /api/admin/reservations?seat_id&status=BOOKED 与 CHECKED_IN | 复用 SeatMap 坐标/旋转/键盘/缩放与 seatLayout，不把原型规则网格当数据库布局；座位面板状态变更强制 reason 与 expected.status，维修/停用遇有效预约显示 409 ACTIVE_RESERVATION_CONFLICT 的 conflict_count/conflicts（最多 10 条）并保持原状态与草稿；已签到记录提示不可强制取消；房间启用/停用用 expected {status} 与 reason，停用整间房冲突展示定位；有效预约由真实预约只读查询组成，冲突条目可直接打开管理取消弹窗（见接口缺口） |
| 房间详情—七日计划 | 计划列表（周一至周日）、编辑弹窗 | GET 房间详情 schedules；PUT /api/admin/rooms/{id}/schedules/{weekday} expected/schedule/reason | 原型仅周三可改，实际七日均可编辑；缺失日显示未开放并传 expected=null、schedule=null 可关闭；时间 HH:MM 校验开始早于结束；冲突 409 ACTIVE_RESERVATION_CONFLICT 展示受影响未来同星期预约；STALE_WRITE 展示 current 字段差异并保留草稿 |
| 房间详情—临时闭馆 | 闭馆列表、日期成对筛选、创建弹窗 | GET /api/admin/rooms/{id}/closures?from&to&page&page_size；POST /api/admin/rooms/{id}/closures start_time/end_time/reason | from/to 必须成对（服务端约定），日期按上海；开始/结束带偏移 ISO 且开始早于结束；冲突 409 ACTIVE_RESERVATION_CONFLICT；相同区间 409 DUPLICATE_RESOURCE 显示 existing_id；无修改/删除闭馆接口，不提供原型未承诺的撤销功能 |
| 预约管理 `/admin/reservations` | 筛选工具、预约表格、分页、详情/取消弹窗 | GET /api/admin/reservations?date&room_id&seat_id&status&user_id&q&page&page_size；POST /api/admin/reservations/{id}/cancel reason/expected_status | 无按单 id 查询接口：详情弹窗使用当前列表行完整字段（id、user_id、username、real_name、room_id、room_name、seat_id、seat_number、start_time、end_time、status、updated_at、cancelled_at、cancel_reason）；管理取消仅 BOOKED 且服务端当前早于开始后 15 分钟，终态/CHECKED_IN/过期显示 409 RESERVATION_STATE_CONFLICT 并说明；已 CANCELLED 重复请求按服务端返回既有记录不覆盖首次原因；取消成功后重载列表并刷新相关审计 |
| 学生管理 `/admin/users` | 搜索/限制筛选、分页表格、限制/解除弹窗 | GET /api/admin/users?q&restricted&page&page_size；PATCH /api/admin/users&#47;{id} restricted_until/expected_updated_at/reason | 只读身份字段（id/username/real_name/status/restricted_until/updated_at），不提供角色/密码修改；限制时间转换为上海带偏移 ISO 且晚于当前时间，解除传 null；使用行 updated_at 作 expected_updated_at，409 STALE_WRITE 显示 current 并刷新；限制不删除预约/违约 |
| 违约记录 `/admin/violations` | 筛选工具、只读表格、分页 | GET /api/admin/violations?user_id&reservation_id&from&to&page&page_size | 无 q 检索与单条写接口：学生通过 `/api/admin/users?q=` 搜索选择解析 user_id，或从学生管理带 user_id 跳转；显示 id、reservation_id、user_id、username、real_name、type、created_at；只读、解除限制后仍可追溯 |
| 审计日志 `/admin/audit-logs` | 筛选工具、分页表格、差异详情弹窗 | GET /api/admin/audit-logs?operator_id&table_name&record_id&operation&from&to&page&page_size | 无自由文本检索与管理员姓名查询：筛选限 operator_id、被审计表白名单、record_id、operation、from/to；列表显示时间、operator_role（ADMIN/STUDENT/SYSTEM）与 operator_id、操作、表、记录键、原因；详情按白名单字段展示 old_data/new_data 差异（null 与缺失区分、时间格式化、长文本换行、纯文本转义），周计划 `room_id:weekday` 可读定位；只读且不显示密码/会话/令牌字段 |
| 全局状态 | 路由守卫、App 布局、API 客户端、状态模块 | `/api/auth/me`、401 全局处理器、403 页面、错误 code | 会话过期跳登录并提示；学生访问管理端重定向学生首页/403 说明；管理员访问学生端重定向管理端；切换账号清除管理端缓存/草稿/未知回执；加载、空态、错误重试与无权限页统一组件 |

接口缺口与不修改后端契约的结论：无 `/admin/dashboard`、`/admin/heatmap`、`/admin/reservations/{id}`、管理端单预约查询、闭馆修改/删除、管理员账号列表、审计自由文本搜索、座位新增/移动接口（仅新建房间时提交初始 seats[] 与 PATCH 座位属性/状态）；M6.3 不新增/修改这些后端契约，采用上表真实列表/详情组合、弹窗内直接管理取消和明确空态/说明，复杂统计留待 M7。

### 数据一致性专项设计

统一采用“草稿 → 确认 → 写入中 → 已提交待刷新 / 明确拒绝 / 回执未知”状态机与请求协调器：每个管理写操作携带账号代次、筛选/页面版本与写入版本，写入中锁定提交入口（禁用按钮并声明 aria-busy），成功后仅允许 GET 刷新，失败按错误 code 分派，绝不自动重发写请求；旧响应以代次/版本/AbortSignal 丢弃；冲突响应保留草稿并展示服务端 current/conflicts 差异。

| 编号 | 反例与不一致场景 | 设计处理 | 验收层次与依据 |
|---|---|---|---|
| DC01 | 两管理员同时修改同一座位或开放计划 | 服务端锁内 expected 比对返回 STALE_WRITE；先提交者生效，后提交者不覆盖 | 真实数据库并发（复用/扩展 M6.1 测试与独立连接屏障）+ 双浏览器隔离身份实测 |
| DC02 | STALE_WRITE 返回后保留草稿并展示最新差异 | 错误 current 字段与草稿字段逐项对比，显示旧值/他人新值/我的草稿，保留未提交文本与选择，需人工刷新后再确认 | 前端状态机纯逻辑测试 + 真实浏览器受控并发或响应注入 |
| DC03 | 维修/停用遇到有效预约明确拒绝并定位预约 | 读取 409 ACTIVE_RESERVATION_CONFLICT 的 conflict_count 与最多 10 条 conflicts，列出座号、时段、状态、预约 id，原状态与草稿不变；提供处理预约入口 | 真实后端 API/数据库测试 + 前端逻辑 + 浏览器 |
| DC04 | 管理取消后重新加载，再次确认原维护 | 取消成功后重新 GET 预约/房间/座位/冲突，回到原弹窗保留原因要求再次确认；不自动提交维修 | 真实数据库/API + 浏览器 |
| DC05 | 取消后其他学生重新抢座，维护必须再次拒绝 | 第二次确认仍由服务端锁内重检，UI 处理新的冲突列表并刷新；不缓存“已无冲突” | 真实数据库并发/隔离夹具 + 浏览器双身份 |
| DC06 | 已签到预约不可强制取消 | CHECKED_IN 行隐藏/禁用管理取消并说明等待结束或调整时段；强行请求由服务端 409 拒绝并重读 | 后端既有保护测试 + 前端逻辑 + 浏览器 |
| DC07 | 写入进行中禁止重复提交 | 同步提交锁 + 按钮禁用/aria-busy + 状态机拒绝并发确认；弹窗关闭受 busy 限制 | 前端纯逻辑测试（并发触发计数）+ 浏览器点击实测 |
| DC08 | 写入回执丢失后只读核对，不自动重复写入 | 超时/断网/不可解析 5xx 进入“回执未知”，保留最小非敏感操作摘要，禁止自动重发；只读 GET 目标列表/详情/审计核对，确认后可人工重新发起新操作 | 受控传输故障注入（前端 fetch stub）+ 逻辑测试 + 浏览器错误场景 |
| DC09 | 写入成功、后续查询失败时不重复提交 | 写成功已确认而刷新 GET 失败时显示“已提交，刷新失败”并只重试 GET；禁止重新提交原写请求 | 前端逻辑/请求协调测试 + 浏览器网络失败注入 |
| DC10 | 旧响应晚到不得覆盖最新状态 | 账号代次 + 筛选/页面版本 + 写入版本 + AbortController，迟到响应丢弃；同一页重读按 id 去重与 total 一致性核对 | 纯逻辑测试（延迟响应乱序）+ 浏览器慢请求/切换场景 |
| DC11 | 账号切换、权限过期与缓存隔离 | 监听 auth 状态与 user.id，账号变化清空管理端列表/详情/草稿/未知回执/缓存；401 跳登录并清敏感状态；403 显示无权页；管理员与学生路由互斥 | 前端逻辑测试 + 浏览器切换账号/过期会话实测 |
| DC12 | 管理端维护后学生端余座与地图一致 | 管理写成功后刷新房间/座位状态；学生独立会话重新读取探索余座、座位地图与可用数量，与数据库同座位核对；服务端已保证并发不变量 | 真实数据库/API 双身份 + 双浏览器 + 数据库断言 |
| DC13 | 审计记录与实际业务修改逐项对账 | 每次成功写后重新读取审计日志按 table_name/record_id/operation/operator/reason/old_data/new_data 与业务前后值逐项核对；周计划复合键与多行新建逐行核对 | 真实数据库/API + 浏览器审计详情 + 审计查询断言 |

测试分层明确区分：真实数据库并发由既有 M6.1/M6.2 测试与隔离连接屏障承担（必要时增加最小夹具测试）；浏览器并发由两个隔离浏览器/会话在真实测试库执行；受控传输故障由前端测试替身与浏览器请求拦截/延迟注入，不冒充真实网络；纯逻辑反例由前端 node 测试覆盖状态机、请求协调、差异计算、分页与时间校验，不虚构数据库结果。

### 视觉、交互与可访问性

- 延续 M5 五视口标准：1440×900、1024×768、768×1024、390×844、320×568；桌面约 220px 侧栏、内容最大宽度与 8px 间距基准、16–20px 卡片圆角；平板保证地图宽度；移动端抽屉导航、自然滚动、关键触控目标不小于 44px（地图密集控件除外并支持缩放/键盘定位）。
- 重点检查：工作台构图与品牌统一；表格长中文名/长原因换行与不撑破布局；座位地图与右侧维护面板比例、键盘方向导航与选中反馈；移动端抽屉/弹窗/安排自然滚动、底部遮挡、焦点陷阱与 Esc/关闭焦点归还；冲突恢复、危险操作确认与原因必填；审计前后值差异键值对齐、null/缺失/长文本可读且纯文本转义。
- 证据必须来自真实实现的真实浏览器交互：记录视口、DPR、innerWidth/innerHeight、scrollWidth、关键控件矩形与 elementFromPoint 命中、截图 PNG/JPEG 实际尺寸与交互结果；原型截图只作设计对照，不得充当实现证据；视觉质量由 Codex 独立复核。

### 后续真实测试夹具、身份隔离与清理授权

后续实施阶段仅在已授权的 `127.0.0.1:5432/quietseat_test` 执行真实测试：使用唯一标记的临时管理员 2 名、学生 2 名（含可签到/受限场景所需最小状态）、临时房间、座位、七日计划、闭馆、预约、违约、会话与审计夹具；临时用户使用测试专用 scrypt 口令且不写入日志/证据；独立连接、同步屏障与浏览器双隔离身份用于并发与冲突；临时回环 uvicorn 采用 test 档案并禁用周期过期任务，Vite 仅监听回环；测试结束按明确归属清理临时业务对象、临时操作者、精确审计主键与表名+record_id 精确键（不得使用最大 ID、时间下界、全表范围或宽泛原因文本），保留正式 10 个触发器与 3 个函数，核对九表演示数据、当前 `audit_logs=0` 基线、序列未回退、临时对象与进程无残留；禁止修改演示数据、清库、TRUNCATE、重置序列、全库过期扫描、访问其他数据库、修改系统时间、修改后端契约/数据库结构/依赖/Harness/Hooks/历史证据，禁止把真实凭据、令牌、会话写入日志或证据。

## 验收标准

成功条件为：管理端真实路由、布局、工作台、空间与座位维护、七日计划、临时闭馆、预约管理取消、学生限制、违约与审计页面全部基于真实 M6.1/M6.2 API 与数据库工作；所有数字可解释、分页汇总非当前页、无模拟数据与虚构统计接口；权限隔离、会话过期、错误/空态/加载完整；13 类数据一致性反例与审计逐项对账按真实数据库/浏览器/受控传输/纯逻辑分层通过；五视口真实浏览器截图、实际尺寸与关键交互证据齐全，视觉由 Codex 独立复核；后端 118 项与前端 101 项基线保留并新增管理端逻辑测试，构建/类型检查/静态检查/回归通过；真实测试夹具按精确归属清理且保留测试库基线与正式审计触发器。具体判据见 AC01 至 AC13。

## 风险与应对措施

- 原型与真实接口差异：无 dashboard/统计、无单预约查询、无闭馆编辑、无管理员姓名解析、列表无开放时间；计划已列明真实组合口径与界面偏差，实施前以批准决策为准，不新增后端接口、不伪造数字或静默删除原型能力。
- 地图复用风险：M5 SeatMap 面向学生可选座位与本人预约高亮，管理端需要状态维护与管理员选中语义；通过 props/emits 扩展或包装复用几何/旋转/键盘/缩放核心，不复制第二套布局引擎，确保学生端回归通过。
- 并发与旧响应：双浏览器竞争、STALE_WRITE、取消后重抢与迟到响应易造成错误覆盖；使用 request coordinator/版本代次/AbortController 与草稿保留，冲突后重新读取，不缓存“无冲突”。
- 回执未知与重复提交：写入超时或成功后刷新失败不能自动重发；状态机区分“未提交/已提交待刷新/明确拒绝/回执未知”，只对 GET 重试，并在证据中注明受控注入非真实网络。
- 权限与缓存泄漏：管理员/学生路由与 API 均校验角色，401/403 清理账号缓存与草稿；不复用学生端个人预约缓存；临时测试凭据不落盘，浏览器截图与日志脱敏。
- 测试夹具与审计残留：使用精确归属清理辅助与跨会话保留反例，禁止按 ID 区间/时间范围/全表/宽泛原因清理；临时故障注入仅事务内并回滚核对无对象残留，正式审计触发器保留。
- 五视口与长文本：长中文名称、原因与审计 JSON 在 320px/390px 不溢出，弹窗可滚动、焦点闭合与键盘操作可验证；使用真实截图尺寸与 DOM 命中数据，不以原型截图代替。
- 范围蔓延：不进入 M7 统计/热力图，不新增框架或依赖，不修改后端、数据库、Harness、Hooks 或历史证据；发现接口缺口登记为偏差/待决策，不擅自变更契约。

## 待决策事项

1. 管理端首页与角色跳转：确认将 ADMIN 登录后默认地址改为 `/admin`，旧 `/pending` 仅做重定向兼容；相应调整前端既有 redirect 测试的管理员默认目标断言（保留测试数量与其余学生端断言），并新增管理端路由/权限测试。
2. 工作台真实指标口径：确认仅使用既有接口组合：开放空间=ACTIVE rooms total / rooms total；今日待签到=admin reservations date=上海今日且 status=BOOKED 的 total；维修座位=全部分页 rooms 的 maintenance_count 之和；受限学生=users restricted=true total；最近操作=audit-logs 前 3 条；不显示原型“闭馆中/未开放”房间推断状态，不新增统计接口，复杂统计留待 M7。
3. 原型偏差与接口缺口处理：确认不新增/修改后端契约，冲突“处理预约”直接用冲突条目打开管理取消/只读说明弹窗（无单预约查询接口），审计操作者显示角色与 #id（无管理员姓名查询），违约学生筛选通过 users 搜索选择 user_id，闭馆只提供查询/新增（无修改删除），房间列表不显示每日开放时间（列表接口不返回计划），新建空间使用布局预设生成真实 seats[] 坐标与 schedules[]。
4. 后续实施与测试授权：批准仅在前端源码、前端测试、相关文档与本任务材料范围内实施，保留后端 118 项与前端 101 项基线并新增管理端测试；后续真实测试仅在 quietseat_test 使用唯一标记临时管理员/学生/空间/座位/计划/闭馆/预约/违约/会话/审计夹具、独立连接、临时回环 uvicorn/Vite 与真实浏览器，结束按明确归属精确清理并核对九表、演示快照、audit_logs=0、10 个正式触发器与 3 个函数、序列与进程状态；不授权修改后端契约/数据库结构/依赖/Harness/Hooks/历史证据。

---

## 基线与依赖

分支 `feat/m6.3-admin-frontend` 由已验收归档 M6.2 的已同步 develop `dee9bd3644bbb7f4f570f509ad54c915ab637fee` 经 `task.py create` 创建，无其他活动任务。基线：后端 118 项 pytest（108 既有 + 10 M6.2 audit）、前端 20 套件 101 项；Vue 3.5.43、vue-router 4.6.5、Vite 7.3.6、TypeScript 5.9.3、package-lock 不变，无新增依赖；测试运行器为现有 `node --experimental-strip-types --test`。`quietseat_test` 基线：9 表 users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，受限 60，正式 10 个触发器（3 既有 + 7 audit）与 3 个函数（`guard_reservation_transition`、`set_updated_at`、`write_audit_log`）保留。实现依据：设计交接 `QuietSeat-M6.html`、`README.md`、`Contract.md`、`Acceptance.md` 与 8 张参考图（已完整阅读并经 ego-browser 桌面/移动走查）、`docs/requirements.md` R03–R10、`docs/acceptance.md` A14/A15、路线图 M6.3、`docs/design.md`、`database/01_schema.sql`、M6.1/M6.2 实际 API 与测试；技能路由：计划 writing-plans，业务代码 tdd/test-driven-development，故障 systematic-debugging，真实浏览器 ego-browser，交付前 code-review。

## 文件与权限

本轮仅准备计划：只创建/修改 `docs/tasks/active/M6.3/plan.md` 与任务材料，不启动服务、不连接或写入数据库、不修改前端/后端/数据库/脚本/Harness/Hooks/历史证据/依赖，不安装依赖、不提交推送，不进入实施。经批准后的实施阶段允许修改：`frontend/src/router/index.ts`、`frontend/src/App.vue`、`frontend/src/main.ts`、`frontend/src/lib/sessionGuard.ts`、`frontend/src/lib/dataFlow.ts`、`frontend/src/lib/timeQuery.ts`、`frontend/src/api/client.ts`、`frontend/src/api/types.ts`、`frontend/src/api/admin.ts`（新增）、`frontend/src/api/rooms.ts`、`frontend/src/api/reservations.ts`、`frontend/src/stores/auth.ts`、`frontend/src/stores/admin.ts`（新增或等价模块）、`frontend/src/lib/admin*.ts`（新增状态机/差异/校验/格式化纯函数）、`frontend/src/views/admin/`（新增布局、工作台、空间列表/新建、房间详情、预约、学生、违约、审计页面及子组件）、`frontend/src/components/`（复用或提取管理端共享组件，扩展 SeatMap/AppDialog/StatePanel 等需保持学生端兼容）、`frontend/src/styles/tokens.css`/`base.css`/`components.css` 或新增管理端样式文件、`frontend/tests/`（新增管理端逻辑测试与管理员路由测试、必要的 redirect 断言适配）、`docs/design.md`、`README.md` 与本任务材料/证据；不修改 `backend/app/**` 既有契约、`backend/tests/**` 既有业务测试、`database/**`、`scripts/**`、`AGENTS.md`、`docs/harness.md`、`docs/tasks/archive/**`、已有 `docs/evidence/**`、`config/**`、`package.json`/`package-lock.json`、Git 配置或 Hooks，不改写 M6.3 历史封存材料。后续真实测试授权范围严格限定 `127.0.0.1:5432/quietseat_test` 的临时夹具、独立连接、事务/并发验证、完整后端回归、前端 101 项与新增前端测试、类型检查/构建、临时回环 uvicorn 测试档案与 Vite、真实 ego-browser 五视口联调与精确归属清理；禁止演示数据修改、清库/TRUNCATE/重置序列、全库过期扫描/周期任务、改表结构/列/索引、访问其他数据库、修改系统时间、改后端契约/前端以外非授权代码/Harness/Hooks/历史证据、安装升级依赖或将真实凭据/令牌/会话写入日志或证据。

## 顺序步骤

1. 核对 M6.1/M6.2 实际接口字段、错误码、分页、expected 旧值、审计格式与 M5 前端 tokens、组件、座位布局、时间与数据流工具，冻结页面-组件-接口映射与原型偏差清单。
2. 先编写前端失败反例测试：管理端状态机、STALE_WRITE 草稿保留与差异、冲突恢复、重复提交锁、回执未知只读核对、成功后刷新失败、迟到响应丢弃、账号切换缓存隔离、分页与时间校验。
3. 扩展路由、角色守卫与登录跳转：新增 `/admin` 系列路由、AdminLayout 与移动抽屉、`/pending` 兼容重定向、401/403/会话过期处理，更新管理员默认跳转相关测试断言。
4. 实现 `frontend/src/api/admin.ts` 与类型：严格映射真实请求响应字段、筛选参数、上海日期时间转换、错误 code 与白名单 extra 字段、管理只读查询与写请求封装。
5. 实现管理端布局、侧栏/移动抽屉、面包屑、用户区与退出、共享管理端样式，复用 BrandMark、AppIcon、AppDialog、StatePanel、RoomScene 与 tokens 视觉变量。
6. 实现工作台真实指标与下钻：全量分页 rooms 汇总、今日待签到/已签到、受限学生、最近审计前 3 与空间/今日预约列表，空态与错误重试，不虚构统计接口。
7. 实现空间管理列表（搜索、状态、分页、进入管理）与新建空间弹窗：布局预设生成真实 seats[] 坐标与七日 schedules[]、原因必填、409/422 字段错误与成功后进入房间详情。
8. 实现房间详情与座位维护地图：复用 SeatMap/seatLayout 坐标旋转/键盘/缩放，选中座位加载真实有效预约、状态变更 expected/reason、冲突列表定位、CHECKED_IN 保护与草稿保留。
9. 实现七日开放计划编辑与临时闭馆查询/新建：七日均可编辑、expected/schedule null、起止时间与上海星期校验、闭馆日期成对筛选、冲突与重复资源提示。
10. 实现预约管理列表/筛选/分页/详情弹窗与管理取消：复用行数据展示详情、BOOKED 取消与终态/CHECKED_IN 只读说明、409 冲突重读、操作后刷新列表与相关状态。
11. 实现学生管理查询/限制/解除与违约记录只读筛选分页：expected_updated_at 与未来时间校验、STALE_WRITE 差异展示、违约按学生搜索/预约/日期筛选且只读。
12. 实现审计日志筛选/分页与差异详情：白名单表/操作/日期/操作者/记录键筛选、operator_role 与系统显示、字段前后值差异与长文本纯文本展示、空态与错误处理。
13. 接入跨页刷新与请求协调：写成功后刷新工作台/列表/详情/审计，冲突/回执未知只读核对，禁止重复提交与旧响应覆盖，账号切换清理缓存与草稿。
14. 同步更新 `docs/design.md`、`README.md` 的管理端路由、真实数据口径、原型偏差、接口缺口与无模拟数据说明，检查范围与敏感信息。
15. 运行静态检查、类型检查/生产构建、前端 node 测试与后端完整回归；后续授权下用隔离夹具、双身份回环服务与真实 ego-browser 验证五视口、关键交互、并发/故障场景并采集真实证据。
16. 清理临时夹具、会话、审计与脚本并核对九表基线、演示快照、10 个正式触发器与 3 个函数、序列与进程状态，准备报告与人工复核依据后停在待验收等待独立复核。

## 验收矩阵

| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 管理端 `/admin` 系列路由、AdminLayout 侧栏与移动抽屉、`/pending` 重定向、ADMIN 登录跳转与 `/api/admin/*` 鉴权隔离正确；学生/匿名/过期/停用按 401/403 处理且无越权加载日志；切换账号清空管理端缓存与草稿 | ui、regression、人工复核 |
| AC02 | 工作台指标均来自真实列表/全量分页汇总（开放空间、今日待签到、维修座位、受限学生）并可下钻对应筛选；今日预约与最近审计为真实数据或明确空态；不使用 M7 接口、不虚构统计、不把当前页数量当全局 | ui、api、人工复核 |
| AC03 | 空间管理列表按 q/status/分页调用真实接口并展示 total；新建空间以布局预设提交真实 seats[] 坐标与 schedules[]，成功 201 进入详情，重复资源 409 与非法参数 422 明确提示且不写模拟数据/layout_config/image_url | ui、api、db、人工复核 |
| AC04 | 房间详情复用 SeatMap/seatLayout（非原型规则网格），支持七日/座位地图与右侧维护面板；座位/房间状态变更使用 expected/reason；有效预约冲突明确拒绝并展示冲突列表与处理入口；CHECKED_IN 不可强制取消；管理取消后重试成功且再次抢座后再次拒绝 | ui、api、db、人工复核 |
| AC05 | 七日开放计划全部星期可编辑并正确使用 expected/schedule 与 null 语义；临时闭馆成对日期查询/新建、带偏移 ISO 时间、冲突与重复资源提示符合后端契约；无原型未承诺的闭馆删除/修改 | ui、api、db、人工复核 |
| AC06 | 预约管理支持 date/room_id/seat_id/status/user_id/q 与稳定分页；详情展示列表真实字段；管理取消仅 BOOKED 且受 15 分钟截止约束，CHECKED_IN/终态/过期 409 说明清楚，重复取消保留首次原因与时间，成功后刷新 | ui、api、db、人工复核 |
| AC07 | 学生管理支持 q/restricted/分页、限制与解除使用未来上海时间和 expected_updated_at，STALE_WRITE 展示 current；违约记录按 user_id/reservation_id/from/to 只读分页且学生选择来自真实 users 查询，不提供越权字段或写入口 | ui、api、db、人工复核 |
| AC08 | 审计日志支持 operator_id/table_name/record_id/operation/from/to 筛选与稳定分页，operator_role 与 SYSTEM 正确显示；差异详情按白名单字段展示 old_data/new_data、null/缺失/长文本与复合记录键可读，纯文本转义且无密码/会话/令牌/SQL 泄漏，只读无写入口 | ui、api、db、人工复核 |
| AC09 | 13 类数据一致性反例按分层验证：真实数据库并发、双浏览器竞争、受控传输故障与纯逻辑测试各自通过；STALE_WRITE 草稿保留、冲突恢复、重复提交锁、回执未知只读核对、成功后查询失败不重发、迟到响应丢弃、账号缓存隔离、维护后学生余座/地图一致、审计与业务逐项对账均有证据 | ui、regression、api、db、人工复核 |
| AC10 | 五视口 1440×900、1024×768、768×1024、390×844、320×568 真实浏览器截图与数据齐全：工作台、空间/座位地图、冲突弹窗、取消/限制确认、审计差异详情与异常状态；记录实际 PNG/JPEG 尺寸、DPR、scrollWidth、控件矩形与命中、无横向溢出、焦点归还、键盘操作与弹窗滚动，视觉由 Codex 独立复核 | ui、build、人工复核 |
| AC11 | 既有后端 118 项与前端 101 项基线保留通过（管理员默认路由断言按批准决策适配并记录），新增管理端逻辑测试通过；类型检查、生产构建、静态检查全部通过，无新增依赖或锁文件变化，学生端登录/选座/预约流程无回归 | regression、build、static、人工复核 |
| AC12 | 真实测试仅在 quietseat_test 使用唯一标记临时管理员/学生/空间/座位/计划/闭馆/预约/违约/会话/审计夹具与双隔离身份；清理按明确归属的业务对象、操作者、精确审计主键与表名+record_id 精确键执行，保留正式 10 个触发器与 3 个函数，结束后九表演示数据、audit_logs=0、序列未回退、无临时对象与进程残留，凭据/令牌/会话不进入日志或证据 | db、api、static、人工复核 |
| AC13 | 管理端写操作（座位/房间状态、七日计划、闭馆、新建空间多行、管理取消、限制/解除）在真实数据库与 API 中与审计日志逐项对账：table_name、record_id 复合键、operation、operator_role/operator_id、reason、old_data/new_data 白名单字段与业务前后值一致；无变化不产生重复审计，回滚不留审计，审计只读且不修改业务 | db、api、ui、人工复核 |

## 停止条件

本任务必测项为 api、build、db、regression、static、ui。本轮只完成计划并运行 `task.py plan M6.3`，随后停在 PLAN_REVIEW 等待 Codex 独立审核；未获明确批准前不得开始实施、修改前端源码、连接或写入数据库、安装依赖、启动服务或进入 M6.3 后续阶段。获批实施后按批准顺序逐项执行，先失败反例再最小实现；按 testing 开轮次，依次完成固定项采集、人工数据库/API/UI 联调、collect、preflight、verify、review，review 后停在 ACCEPTANCE 等待独立复核；不得自行 accept、commit、push、merge，不得进入 M7。若出现原型与真实接口冲突需改变后端契约、数据库结构、依赖或范围，立即保持现场并停下申请决策；若出现越权访问、敏感信息泄漏、旧响应覆盖、重复提交、回执未知自动重发、审计不对账、夹具或审计清理越界、基线或历史证据污染、五视口不可用或真实数据库/浏览器验证无法复现，立即记录并 fail 或 block，不放宽断言、不用模拟数据或离线原型截图冒充实现证据，不自行扩大权限。
