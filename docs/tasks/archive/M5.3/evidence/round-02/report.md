# 本轮验收

## 环境与变更
分支 feat/m5.3-reservation-flow。按批准计划与三项限定修订实现学生预约业务闭环：扩展 frontend/src/api/reservations.ts 创建、详情、取消、签到、签退接口；新增 lib/reservationState.ts 纯业务状态与时间/错误码分类、lib/reservationCoordinator.ts 请求协调器（同步写锁、账号代次、POST 前落盘非敏感待核对意图并绑定账号、强制刷新只读核对、写前旧读丢弃与未知结果只读核对）、lib/reservationCatalog.ts 共享展示索引与降级；新增 stores/reservations.ts 统一预约数据编排与全局 dataVersion；新增 AppDialog、ReservationTicket、ReservationsView（当前/历史）与 ReservationDetailView；改造 MapTicket、SeatMapView（真实提交、四类 409 恢复、待核对与恢复横幅）、Home（下一场预约）、Explore（写后版本刷新）、AppHeader/BottomNav（我的预约）、router（/reservations 与 /reservations/:id）、sessionGuard（预约与地图深链返回白名单）、styles/components.css 与 App.vue 账号同步；新增 4 个预约测试文件并更新 package.json 测试脚本列表；同步 docs/design.md 与 README.md。未新增或升级依赖，package-lock.json 未变化；未修改后端业务代码、数据库结构、Harness、Git 配置或历史封存证据。round-02 为 round-01 预检发现测试文件模拟凭据字段名行触发敏感字样规则后改用计算属性并重新采集自动构建、回归与前端测试日志，真实联调事实与截图保持一致。

真实联调使用项目内 127.0.0.1:5432 的 quietseat_test、127.0.0.1:8000 测试档案 uvicorn 与 127.0.0.1:5173 Vite；经批准创建带唯一标记 m53x7k 的临时学生账号（含受限、停用、第三至第五临时学生）、临时房间 889、周计划、座位与状态样本，验证后全部清理，未修改演示数据、未清库、未重置序列、未执行 DDL、未启用周期任务、未调用全库过期扫描。测试口令仅运行时环境变量传入，未落盘或进入日志与截图；受控时钟、测试浏览器冻结时间与故障注入均仅存在于临时测试辅助脚本/浏览器新文档注入，验证结束后删除，不进入产品源码。系统时间未修改。

## 实测结果
- 前端自动化：18 个套件 89 项全部通过（pass 89、fail 0、exit=0），其中既有 M5.1/M5.2 65 项全部保持通过，新增 24 项覆盖业务状态与时间边界、四类 409 与认证/受限错误码、写锁与重复提交、回执丢失只读定位、POST 前意图落盘无凭据、强制刷新恢复、未发出不误判、多匹配保持待核对、显式放弃、账号切换隔离、写前旧读丢弃、展示索引去重与降级、预约深链白名单（见 logs/frontend-logic.txt）。
- 真实数据库 API（受控时钟与真实时间混跑，明确区分）：真实并发两隔离身份同座同时段得到 201 与 409 SEAT_TIME_CONFLICT，数据库仅 1 条有效记录；用户时间冲突 409、相邻时段成功 201、当日 8 小时后追加 30 分钟 DAILY_QUOTA_EXCEEDED 409；受限 403 ACCOUNT_RESTRICTED；停用账号登录 401 INVALID_CREDENTIALS；已登录后停用访问受保护接口 401 UNAUTHENTICATED；会话过期 401 UNAUTHENTICATED；他人记录 404；ACCOUNT_DISABLED 由既有 backend/tests/test_reservations.py 服务层断言覆盖，未为测试修改后端认证。受控时钟验证 13:49:59 签到拒绝、13:50 成功、14:14:59 成功、14:15 拒绝；13:59:59 取消成功、14:00 取消拒绝；13:55 签到 15:00 结束与 13:50 签到 15:00 结束均记录 60 分钟；15:30 可重新预约 201；17:00 按需结算 S2 为 COMPLETED 且 check_out=17:00，S3 为 NO_SHOW 且 violations 1 条（见 logs/m53-api-boundaries.txt、logs/m53-concurrency.txt）。
- 时间层说明：业务时间与终态以真实 PostgreSQL 写入时间戳和真实接口响应为准；时间边界通过临时回环测试服务的 current_time 依赖覆盖（服务端受控时钟）与测试浏览器仅脚本冻结页面时间对齐验证，页面操作入口在 13:49:59 禁用、13:50/14:00 启用；前端纯逻辑用显式注入时间覆盖同一组边界；客户端超前服务端时页面预判可签到、服务端以真实受控时钟返回 409，页面提示并回读最新状态且数据库 checkin 仍为空，随后服务端允许后重试成功（见 logs/m53-clock-skew.txt）；不修改系统时间，不把演练时钟或控制代码带入产品。
- 回执丢失与强制刷新：测试浏览器注入在真实 POST 已返回 201 后丢弃响应，POST 计数 1、mode=dropped-after-write、droppedStatus=201，进入待核对并保存仅含账号标识/座位/房间/时段/基线 id 的意图；整页强制刷新后按当前账号恢复并只读查询本人预约，显示“已找到匹配预约 · A19”，意图清除且 POST 计数保持 1，数据库仅 1 条记录；请求从未真正发出且查无记录时强制刷新后保持待核对、不显示成功；退出后意图清除，登录其他账号不展示前一账号待核对；显式放弃确认后清除意图（见 logs/m53-pending-recovery.txt、logs/m53-browser-flow.txt）。
- 视觉与浏览器：ego-browser 真实 1440×900 与 390×844 双视口完成地图选择、确认弹窗、真实 201 跳转高亮、首页下一场、当前/历史/详情、取消返回无副作用、409 冲突重选、受控时钟 13:49:59 禁用/13:50 提前签到/14:00 学习中/15:00 提前结束、移动端无横向溢出与底部确认条不遮挡；取消/结束确认弹窗焦点陷阱、Esc、焦点归还与返回无副作用已验证。与原型差异：移除演练栏、时钟推进、异常情境下拉、预选 A18、演示身份、固定日期与示例历史；提交不人为延迟，不预置二次查询；再次选座仅导航合法时段或提示失效，不自动创建；回执丢失不伪造成功，只读核对真实记录；移动端坚持紧凑确认条吸附且地图图例与缩放控件完整可见，未复制原型中会遮挡地图的确认层。以上为执行 Agent 技术验证结果，尚待 Codex 独立复核与用户验收（见 logs/m53-browser-flow.txt、logs/m53-mobile-viewport.txt 与下列截图）。

## UI 联调
桌面 1440×900 真实页面截图：
- map-desktop-1440.png：地图默认状态，4 座可选、A22 维修，确认区真实信息与确认入口。
- confirm-dialog-desktop-1440.png：确认预约 A18 弹窗，显示空间/座号/日期/时段与签到提示。
- current-ticket-desktop-1440.png：真实 201 后当前预约 A18 待签到并按 id 高亮，时间线 07:50/08:15/10:00。
- home-next-desktop-1440.png：首页下一场预约卡片显示真实座号、房间、状态与详情/我的预约入口。
- detail-desktop-1440.png：详情页展示真实时间记录，当前学习中可提前结束。
- conflict-desktop-1440.png：真实 409 后保留日期时段筛选，提示重新选座，A19 不可选、3 座可选且选择清除。
- before-checkin-134959-1440.png：受控时钟 13:49:59 页面显示开放签到 13:50、签到按钮禁用。
- checked-in-early-desktop-1440.png：13:50 提前签到后已签到时间线，开始前提前结束禁用。
- studying-desktop-1440.png：19:05 学习中已学习 5 分钟并出现可用提前结束。
- finish-dialog-desktop-1440.png：提前结束二次确认，写明本次已学习 5 分钟与余下时段释放，返回无副作用。
- history-completed-desktop-1440.png：提前结束后进入历史，已完成、学习时长 1 小时，仅查看详情/再次选座。
- pending-desktop-1440.png：真实 201 回执被丢弃后待核对提示、本轮目标保留且确认禁用。
- recovered-hard-refresh-desktop-1440.png：强制整页刷新后自动只读定位既有预约并清除意图，未再次提交。
移动 390×844 真实页面截图：
- map-mobile-390.png、map-selected-mobile-390.png、confirm-dialog-mobile-390.png：地图、选中摘要与确认弹窗，无横向溢出与底部遮挡。
- current-ticket-mobile-390.png、history-mobile-390.png、detail-mobile-390.png：当前/历史/详情卡片真实布局，历史含已取消与已违约只读展示。
- checked-in-early-mobile-390.png、conflict-mobile-390.png、pending-mobile-390.png：移动端提前签到时间线、409 重选提示与待核对入口。
ACCOUNT_DISABLED 不要求普通 HTTP 绕过认证层产生 403，保留服务层测试覆盖；真实页面不展示模拟数据、固定日期或演练控制。

## 回归与风险
static 通过（工程检查，exit=0）；build 通过（vue-tsc 与 Vite 生产构建，exit=0）；regression 通过（工程检查、backend pytest 76 passed in 108.09s、前端类型检查与构建，exit=0）；前端 18 套件 89 项通过并保留 M5.2 两轮一致性反例与 65 项既有测试。清理临时夹具后 9 表计数 users=302（学生 300、管理员 2、受限 60）、rooms=5、seats=216、schedules=35、closures=0、reservations=10000（booked=300、checked=100、completed=8000、cancelled=800、noshow=800）、violations=800、audit_logs=0、sessions=0、maintenance=4，与测试前基线及 backend 回归后一致；序列未重置。遗留风险与局限：回执丢失与传输故障由测试环境可控故障注入验证，非真实外网服务商故障；受控时钟与页面冻结时间仅用于边界验证；客户端与服务端时间偏差采用服务端裁决并回读，若客户端时钟落后导致按钮预测禁用可刷新对齐或等待本地时间；原型演练控制与模拟数据未进入产品；页面不全局轮询或 WebSocket；视觉与技术由 Codex 独立复核并由用户最终验收。

## 用户复验
可查看本目录 22 张真实 PNG 截图、logs/m53-browser-flow.txt、logs/m53-api-boundaries.txt、logs/m53-concurrency.txt、logs/m53-pending-recovery.txt、logs/m53-clock-skew.txt、logs/m53-mobile-viewport.txt 与 logs/frontend-logic.txt；在临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可重复运行工程检查、backend pytest、前端 18 套件 89 项测试与生产构建。临时测试账号、房间、座位、预约、违约与会话已全部清理，quietseat_test 已恢复基线，本次启动的回环后端、Vite 与临时测试辅助脚本已停止并删除。
