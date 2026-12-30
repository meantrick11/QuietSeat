# 本轮验收

## 环境与变更
分支 feat/m5.3-reservation-flow，按最终复核意见执行 reject → retry 限定视觉返工，保留 round-01、round-02、round-03 全部历史证据，不修改任何旧轮次文件，新增 round-04。变更仅限：
- frontend/src/views/student/SeatMapView.vue 增加 `pendingIntentActive` 计算属性并在待核对 intent 存在且 createPhase 为 pending/reconciling 时为预约确认区 aside 添加 `is-pending-collapsed` 类。
- frontend/src/styles/components.css 仅在 `@media (max-width: 820px)` 下对 `.map-aside.is-pending-collapsed` 设置 `display:none`，收起无实际提交价值的吸附确认栏；桌面端、普通选座、409 冲突与已找到匹配记录状态样式保持原设计。
- docs/design.md 与任务执行记录补充移动端待核对收起确认栏说明；未修改前端业务逻辑、协调器、Store、分页、状态机制、后端、数据库结构、Harness、依赖或锁文件。

临时验证使用 127.0.0.1:5432 quietseat_test、回环测试档案 uvicorn 127.0.0.1:8000 与 Vite 127.0.0.1:5173；唯一标记 m53r4 的临时学生、房间 1036、周计划与座位验证后全部清理，基线恢复；测试口令仅运行时环境变量传入，不落盘或进入日志/截图；回执丢弃仅测试页面 fetch 注入，未进入产品源码；未修改系统时间。

## 实测结果
- 修复效果：移动端 390×844 待核对状态下，顶部待核对提示仍保留完整文案“暂未收到提交结果，请核对我的预约，避免重复提交。”与可点击“核对预约 →”；底部吸附确认栏收起（`.map-aside` 计算样式 display=none），不再覆盖地图缩放控件。
- 真实浏览器几何与可访问性测量（截图前明确设置视口）：
innerWidth=390、innerHeight=844、devicePixelRatio≈1、scrollWidth=390；
scrollHeight=844、scrollY=0（内容完整适配一屏，无需滚动即可访问所有控件，亦无隐藏截断）；
待核对提示 banner x=12 y=220 width=367 height=93 bottom=314；
图例 x=22 y=652 width=312 height=16 bottom=668；
缩放控件组 x=156 y=676 width=211 height=44 bottom=720；
底部导航 x=0 y=784 width=390 height=60 top=784 bottom=844；
缩放控件底部与底部导航顶部间隔 64px，图例、缩放控件与导航无重叠。
- 控件可点击性：缩放控件中心点 elementFromPoint 命中 BUTTON aria-label=放大地图；真实点击放大地图后显示 125%，点击恢复完整视图回到 100%；页面滚动到底部尝试后 scrollY 仍为 0（无需滚动），底部导航始终固定且可达；“核对预约 →”点击后进入 /reservations?tab=current&highlight=21838，显示“已找到匹配预约 · A18”，scrollWidth=390。
- 桌面不回归：同一页面切至 1440×900，`.map-aside` 计算 display=block，innerWidth=1440、innerHeight=900、devicePixelRatio≈1、scrollWidth=1425（纵向滚动条，无横向溢出），桌面确认区与布局未变化。
- 最终截图：pending-mobile.png 与 pending-mobile-bottom.png，PNG IHDR 实读均为 390×844；未缩放、未修改历史截图。
- 测试统计口径更正：round-02 原有前端测试为 18 套件 89 项；本轮前新增 12 项（reservationCoordinator.test.ts 6 项、reservationPagination.test.ts 3 项、reservationStore.test.ts 3 项），当前共 20 套件 101 项；原有 89 项全部保留并通过，未删除任何旧测试。round-04 仅改移动布局，frontend 20 套件 101 项全部通过（pass 101, fail 0, exit=0）。

## UI 联调
- pending-mobile.png（390×844）：修复后的移动端待核对顶部状态；待核对提示、核对预约入口、地图座位区、图例、缩放控件与底部导航完整可见，无吸附确认栏遮挡，底部导航上方保留安全间距。
- pending-mobile-bottom.png（390×844）：滚动到底部后的同状态截图，确认内容无截断、无遮挡；由于内容适配一屏，页面无需滚动即可访问全部控件。
- 与 round-03 相比仅移动端待核对吸附确认栏被收起；普通选座、已找到匹配预约和 409 冲突期间确认栏仍正常显示；桌面端保持原横向票卡、地图与确认区设计。原型演练控制与模拟数据未进入产品；本项为执行 Agent 技术验证结果，待 Codex 最终复核与用户验收。

## 回归与风险
static PASS（exit=0, 157ms）；build PASS（vue-tsc 与 Vite，exit=0, 3324ms）；regression PASS（工程检查、backend pytest 76 passed in 103.62s、前端类型检查与构建，exit=0, 108273ms）；frontend 20 套件 101 项通过并保留原有 89 项。清理临时夹具后 9 表计数 users=302（学生 300、管理员 2、受限 60）、rooms=5、seats=216、schedules=35、closures=0、reservations=10000（booked=300、checked=100、completed=8000、cancelled=800、noshow=800）、violations=800、audit_logs=0、sessions=0、maintenance=4，与基线一致；序列未重置，演示数据未改；临时脚本、截图缓存、测试会话与回环服务已清理/停止。风险与局限：仅移动端待核对状态收起确认栏，桌面端保留确认区；待核对入口位于页面上方，若未来提示区域继续增高仍应通过真实视口回归检查；其余协调器/Store/分页/状态机制未改动，沿用 round-03 已通过复核结论与保留证据。

## 用户复验
可检查本目录 pending-mobile.png、pending-mobile-bottom.png、logs/m53-mobile-pending.txt、logs/m53-png-dimensions.txt 与 logs/frontend-logic.txt；临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可复跑 backend pytest；前端可执行 npm.cmd --cache .cache/npm --prefix frontend run test 与 build。临时夹具已清理，quietseat_test 已恢复基线，临时脚本与回环服务已关闭。
