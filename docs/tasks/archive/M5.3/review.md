# 代码审查

## 范围与结论
- round-04 限定返工仅改 frontend/src/views/student/SeatMapView.vue（新增 pendingIntentActive 计算并在待核对时给预约确认区 aside 加 is-pending-collapsed 类）、frontend/src/styles/components.css（仅移动端媒体查询隐藏该类的吸附确认栏）、docs/design.md 与任务执行记录；未修改协调器、Store、分页、状态机制、后端、数据库结构、Harness、依赖锁文件或历史证据。
- 复核发现仅剩移动端待核对状态遮挡问题：修复前吸附确认栏覆盖地图缩放控件；修复后 390×844 待核对状态收起无实际提交价值的确认栏，保留待核对文案与核对预约入口，地图、图例、缩放控件与底部导航完整可见且无重叠；桌面、普通选座与 409 冲突样式未变化。
- 风险等级：低。前端 20 套件 101 项、静态、构建、后端 76 项与真实数据库/浏览器布局测量均通过；等待 Codex 最终复核与用户验收。

## 逐项人工复核
- AC01：复核真实创建/首页/我的预约/详情/地图在 round-03 已通过并保留；本轮仅移动端待核对 CSS 条件，不改变普通选座、201 高亮与跨页读取路径；桌面 1440×900 下 .map-aside 仍 display=block（见 logs/m53-mobile-pending.txt）。
- AC02：409 冲突保留时段筛选、清除选择与重选流程未改；移动端仅 `is-pending-collapsed` 在待核对 intent 阶段生效，409 拒绝后 intent 已清除且确认栏保持显示；既有真实冲突证据保留（见 logs/regression.txt、logs/m53-mobile-pending.txt）。
- AC03：未修改后端认证、业务错误码或 API 契约；完整 backend pytest 76 passed；round-03 既有 API 验证与保留证据继续有效（见 logs/regression.txt）。
- AC04：未修改时间判定、受控时钟或动作边界逻辑；真实浏览器待核对核对入口仍只读定位既有预约 21838，未自动重发；既有时间边界测试 101 项全部通过（见 logs/frontend-logic.txt、logs/m53-mobile-pending.txt）。
- AC05：未修改取消/签到/提前结束/结算状态与时间戳；前端全量 101 项与后端 76 项回归通过；真实数据库证据保留；本轮临时夹具清理后基线恢复（见 logs/frontend-logic.txt、logs/regression.txt）。
- AC06：未修改请求协调器写锁、意图保存或账号隔离；真实回执丢弃注入下待核对 POST 计数与意图清除逻辑保持；待核对状态在移动端仅改变确认栏可见性，不改变提交锁定（见 logs/m53-mobile-pending.txt、logs/frontend-logic.txt）。
- AC07：未修改回执丢失/强制刷新/只读核对流程；本轮待核对入口仍可点击并定位既有记录 21838；分页与 Store 回归测试全部继续通过（见 logs/frontend-logic.txt、logs/m53-mobile-pending.txt）。
- AC08：M5.2 第一轮及 round-03 新增反例全部保持通过；未改 seatMapSession/useRoomMapQuery/seatState；仅 SeatMapView 模板类与移动 CSS 条件（见 logs/frontend-logic.txt）。
- AC09：M5.2 第二轮本人预约与可用座位一致性测试继续通过；后端口径与数据库未变（见 logs/frontend-logic.txt、logs/regression.txt）。
- AC10：冷启动、深链、分页严格读取与展示索引逻辑未改；真实移动端待核对下地图缩放控件、图例与导航可访问，核对入口可定位深链预约；本轮未改分页与映射（见 logs/m53-mobile-pending.txt）。
- AC11：最终待核对移动截图 pending-mobile.png 与 pending-mobile-bottom.png 均实读 390×844；测量确认 innerWidth=390、innerHeight=844、devicePixelRatio≈1、scrollWidth=390、scrollHeight=844、scrollY=0；图例 bottom=668、缩放控件 bottom=720、底部导航 top=784，间隔 64px；elementFromPoint 命中放大地图按钮并成功缩放至 125%/恢复；核对预约入口可点击；round-02 原有 89 项 + 新增 12 项 = 101 项，旧测试未删除；与其他原型差异见 round-04 report.md。
- AC12：static PASS（157ms）、build PASS（3324ms）、regression PASS（108273ms，backend 76 passed in 103.62s）、frontend 20 套件 101 项通过；临时夹具清理后 users=302、rooms=5、seats=216、reservations=10000、violations=800、sessions=0、audit_logs=0，序列未重置、演示数据未改；临时脚本与服务关闭清理（见 logs/static.txt、logs/build.txt、logs/regression.txt、logs/frontend-logic.txt、logs/m53-mobile-pending.txt）。

## 剩余风险与未覆盖
- 仅修复移动端待核对状态吸附确认栏遮挡；桌面端保留确认区；若未来提示文案增高或增加内容，仍需真实 390×844 布局回归。
- 待核对入口位于页面上方，当前内容适配一屏无需滚动即可访问全部控件；其他移动视口高度未单独截图，沿用既有响应式与安全区规则。
- round-01/02/03 历史证据与报告未修改；本轮仅新增 round-04 材料。
- 最终视觉与技术结论待 Codex 复核与用户验收；未执行 accept、commit、push、merge 或进入 M5.4。
