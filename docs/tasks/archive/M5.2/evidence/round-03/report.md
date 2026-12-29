# 本轮验收

## 环境与变更
分支 feat/m5.2-seat-map，按复核意见在原分支执行局部一致性返工，保留此前全部证据，不进行额外 UI 调整。修改 frontend/src/lib/seatState.ts 的 countAvailableSeats 复用 isSeatSelectable 口径并接受本人预约集合；修改 frontend/src/lib/seatMapSession.ts 在一致性检查前计算本人预约集合、检测本人有效预约与完整座位 available=true 的跨接口矛盾，并以实际可选数（ACTIVE、available、设施匹配且非本人预约）与服务端 availability 对账；修改 frontend/src/composables/useRoomMapQuery.ts 传递本人预约集合；新增 frontend/tests/seatMapOwnConsistency.test.ts 并更新 frontend/tests/seatMapSession.test.ts、frontend/tests/seatState.test.ts 与 package.json 测试脚本列表；同步 docs/design.md 说明。未新增或升级依赖，package-lock.json 未变化；未修改后端、数据库结构、Harness、Git 配置或历史封存证据。

真实联调使用 127.0.0.1:5432 的 quietseat_test、127.0.0.1:8000 测试档案 uvicorn 与 127.0.0.1:5173 Vite；经批准创建带唯一标记的临时学生账号、单座房间、周计划、座位与本人 BOOKED/CHECKED_IN 预约，验证后全部清理，未修改演示数据或重置序列。联调结束后服务均停止，8000、5173、5432 无 LISTENING 端口；临时口令仅经运行时环境变量传入，未落盘或进入日志与截图。

## 实测结果
- 反例修复前失败：新增 seatMapOwnConsistency.test.ts 6 项使用实际会话控制器运行，修复前 2 项通过、4 项失败：本人 BOOKED 与 available=true 冲突未进入错误状态、本人 CHECKED_IN 与 available=true 冲突未进入错误状态、首次冲突未重试恢复、持续冲突未有限重试后报错；不重叠时段和正常回归 2 项通过（见 logs/rework-prefix-fail.txt）。
- 最小修复：会话在一致性判断前计算本人有效预约座位集合；若本人有效预约（BOOKED 或 CHECKED_IN）与座位 available=true 同时出现，直接按跨接口数据不一致处理；可选数量统一使用 isSeatSelectable 语义（ACTIVE 且 available 且满足设施筛选且非本人预约），与服务端带筛选 availability 及 total 对账；不一致时同一查询版本最多尝试两次（maxAttempts=2，即首次请求加一次额外重试），持续不一致则清空动态座位、可用数量、本人预约集合与选择并进入“座位状态正在变化，暂时无法确认最新余座，请重新加载。”的可重试错误状态，不以 success 展示矛盾数据，不修改页面数字掩盖矛盾。
- 修复后反例测试：6 项本人预约一致性测试全部通过；全套前端测试 14 个套件 65 项通过（pass 65、fail 0、exit=0），覆盖本人 BOOKED/CHECKED_IN 冲突、首次冲突第二次恢复一致、持续冲突有限两次尝试后错误、非重叠不误判、正常座位与设施筛选及合法选择保留，以及此前外部占用/释放/座位交换/快速切换/刷新阻止选择/有限重试等全部反例（见 logs/frontend-logic.txt）。
- 真实 PostgreSQL 页面验证：无本人预约时页面显示“1 座可选”，A18 可选并可选中；写入本人 BOOKED 预约后切换筛选，页面显示 0 座可选、A18 状态 mine 且不可选、原选择清除、票面“—”、无错误，接口 seat.available=false、availability=0、本人预约列表为 BOOKED；更新为 CHECKED_IN 后重新加载，页面同样显示 0 座可选、A18 为本人预约不可选、无错误，接口与页面一致；将查询改为不重叠的 16:00–18:00 后，接口 availability=1、座位 available=true、本人预约记录仍为 14:00–16:00，页面显示 1 座可选且 A18 可选可选中、不误判冲突（见 logs/browser-flow.txt、logs/m52-api.txt）。
- 视觉与结构：本轮未修改组件模板与 CSS 视觉，保留 round-02 已认可设计；四张真实页面截图记录正常、BOOKED、CHECKED_IN 与非重叠状态。状态一致性由会话控制器与真实接口共同验证。
- 回归与基线：static 通过（444 个文件、10 个阶段、20 组用例），build 通过（vue-tsc 与 Vite），regression 通过（工程检查、backend pytest 76 passed in 100.65s、前端类型检查与构建）；清理后 users=302、rooms=5、seats=216、schedules=35、closures=0、reservations=10000、booked=300、violations=800、audit_logs=0、sessions=0、maintenance=4 与基线一致。

## UI 联调
- own-consistency-normal-1440.png：无本人预约时 A18 可选，页面 1 座可选，选中后票面 A18，与真实接口一致。
- own-consistency-booked-1440.png：临时本人 BOOKED 预约存在时，页面 0 座可选，A18 本人预约徽记与暖金虚线不可选，选择清除，无错误状态；接口 seat.available=false、availability=0。
- own-consistency-checked-in-1440.png：临时本人 CHECKED_IN 预约存在时，页面 0 座可选，A18 仍为本人预约不可选，选择不可用，无错误状态；接口与页面一致。
- own-consistency-nonoverlap-1440.png：查询切换到不重叠时段 16:00–18:00，本人预约仍存在但不在当前时段内，页面恢复 1 座可选与 A18 可选并可选中，未误判为冲突。
本项不重新设计界面，视觉状态沿用已认可方案；跨接口冲突场景由实际会话控制器测试覆盖，真实后端在正常事务下不会对同一本人预约同时返回 available=true 与 availability 计数，页面只展示通过一致性校验的数据。

## 回归与风险
static 通过（工程检查 444 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；build 通过（vue-tsc 与 Vite 生产构建）；regression 通过（工程检查、backend pytest 76 passed in 100.65s、前端类型检查与构建）；前端纯逻辑测试 65 项通过并保留修复前失败与修复后通过日志。遗留风险与局限：同一查询版本最多两次尝试（首次请求加一次额外重试），持续跨接口不一致时提示重新加载而非无限重试；页面不引入全局轮询或 WebSocket，最新外部变化通过切换时段/设施、重新加载或刷新获得；本人预约与查询时段不重叠时不参与冲突判断；当前不可选仍不区分他人预约、闭馆或未开放原因；预约提交与签到属于 M5.3；视觉质量由 Codex 独立审查并由用户最终验收。

## 用户复验
可查看 round-03 的 4 张真实页面一致性截图、logs/browser-flow.txt、logs/m52-api.txt、修复前失败日志 logs/rework-prefix-fail.txt、修复后日志 logs/frontend-logic.txt；在临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可重复运行工程检查、backend pytest、前端 65 项纯逻辑测试与生产构建。全部临时数据与会话已清理，quietseat_test 已恢复基线，回环服务均已停止。
