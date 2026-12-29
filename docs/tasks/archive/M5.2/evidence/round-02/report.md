# 本轮验收

## 环境与变更
分支 feat/m5.2-seat-map，沿用已批准的 M5.2 范围在原分支返工。新增 frontend/src/lib/seatMapSession.ts 数据编排会话控制器与 frontend/tests/seatMapSession.test.ts；重写 frontend/src/composables/useRoomMapQuery.ts 使其包装会话控制器；调整 frontend/src/views/student/SeatMapView.vue 接入会话选择状态与刷新禁用，移除页面级重复预览说明；frontend/src/lib/seatLayout.ts 紧凑尺寸、frontend/src/styles/components.css 地图视口与刷新提示样式、frontend/package.json 测试脚本文件列表随返工更新；docs/design.md 同步完整座位状态同步与有限重试口径。未新增或升级依赖，frontend/package-lock.json 未变化；未修改后端、数据库结构、scripts、Harness、Git 配置或历史封存证据。

真实联调仅使用 127.0.0.1:5432 的 quietseat_test、127.0.0.1:8000 测试档案 uvicorn 与 127.0.0.1:5173 Vite。经用户批准的临时夹具包含返工查看者与另一预约人两个临时学生账号，以及一个单座临时房间、周计划与座位；模拟另一用户预约通过向该临时座位写入临时 BOOKED 预约后验证，并在步骤间删除释放，结束后全部临时房间、座位、预约、账号与会话已清理，演示数据未修改、序列未重置。联调结束后 Vite、API 与 PostgreSQL 已停止，8000、5173、5432 无 LISTENING 端口。临时口令仅经运行时进程环境变量传入，未落盘、未写入日志或截图。

## 实测结果
- 反例修复前失败：新增反例测试先针对抽取后复现原缺陷的数据编排会话运行，7 项中 1 项通过、6 项失败：原座位可用被外部占用后切换设施未更新完整座位与原选择、外部释放后未恢复、可选总数不变但座位交换未更新、本人预约变化未重新识别、刷新期间仍可基于旧状态操作且快速切换未清除旧选择、接口不一致未对账重试（见 logs/rework-prefix-fail.txt）。
- 修复实现：每次时段或设施查询变化都在同一请求版本内并发重新获取房间详情、未按设施裁剪的完整座位、带当前筛选的服务端 availability 与当前用户本人预约列表；客户端按完整布局计算“ACTIVE 且 available 且满足筛选”数量并与服务端 availability 对账，同时校验 total 与 items 长度一致。若不一致，同一版本最多重试 2 次；仍不一致时清除动态座位状态、选择与可用数量并进入“座位状态正在变化，暂时无法确认最新余座，请重新加载。”的可重试错误状态，不静默展示矛盾数据。刷新期间 selectionBlocked 置为 true，SeatMap 禁用全部座位并显示“正在刷新座位状态，请稍候…”，成功后才依据新完整座位、筛选与本人预约重新校验原选择：仍合法保留，失效清除，时段变化立即清除。旧请求版本或已中止信号返回后直接忽略，不覆盖新状态；请求控制器按递增版本取消上一轮并限制最大重试次数。
- 修复后反例测试：seatMapSession.test.ts 7 项全部通过，覆盖外部占用切换设施清除选择、外部释放恢复可选、合法选择保留、总数不变座位交换更新、本人预约变化识别、快速切换设施与时段旧响应丢弃且刷新期间阻止选择、网络失败与接口不一致有限重试及持续不一致可恢复错误；全套前端测试 13 个套件 59 项通过（pass 59、fail 0、exit=0）。
- 真实页面 P1 复现：临时单座房间 A18 初始 available 且余座 1；选中 A18 后写入另一用户 BOOKED 预约，点击电源筛选，页面显示“0 座可选”、A18 状态 unavailable/aria-disabled=true、原选择清除、票面为“—”、零结果提示，页面计数与接口 availability=0 一致；降速网络下切换筛选显示“正在刷新座位状态，请稍候…”，全部座位 aria-disabled=true 且不可选择；删除外部预约后切换筛选恢复“1 座可选”、A18 available 且可选；重新选择 A18 后切换电源筛选且选择仍合法，选择与票面 A18 保留（见 logs/browser-flow.txt）。
- AC01～AC10：M5.1 设计体系、认证、API 客户端与时间逻辑继续复用，新增路由、可点击房间卡片、座位页、纯逻辑与会话控制器分层；五间真实自习室 DOM 顺序与 rotation 与 /seats 接口一致，阅览 A37-A40 维修不可选；筛选前后坐标稳定、页面数量与 availability 一致；上下文往返、键盘与缩放平移复位、加载/空/404/错误重试与时段失效均保持；确认区仅真实预览与取消选择，无虚假提交与预约写入；前端测试 59 项通过；static 439 文件、build、regression（backend pytest 76 passed in 120.12s、vue-tsc 与 Vite）全部通过；清理后基线 users=302、rooms=5、seats=216、schedules=35、closures=0、reservations=10000、booked=300、violations=800、audit_logs=0、sessions=0、maintenance=4 一致。
- 视觉细节调整：移除页面级重复“仅提供选座信息预览”说明，手机端仅保留底部确认区内的单一预览提示与取消选择；390×844 默认与选中态无重复提示、无说明文字被底部导航遮挡，地图面板底边 641px、缩放控件底边 632px、确认区顶边 651px、确认区底边 764px、底部导航顶边 784px 互不遮挡；两视口无页面水平溢出；桌面与手机五类核心状态截图已用最终代码复采（见 UI 联调）。

## UI 联调
原型基准为 Codex 交接目录中的 QuietSeat-Studio.html 与 Studio-map 桌面及手机设计稿；本轮保留原地图视觉语言与空间表达，未重新设计地图。

- 返工状态一致性（rework-selected-before-1440.png、rework-after-occupy-filter-1440.png、rework-refreshing-1440.png、rework-after-release-1440.png）：原型基准为选中座位高亮与筛选后数量变化；实际页面在外部占用后切换设施时完整更新座位状态、余座、选择与票面，刷新期间禁用交互并显示刷新提示，释放后恢复可选。差异原因：按驳回意见明确区分稳定空间布局与动态业务状态，刷新期间不再依据旧状态选择；已修复原 P1 问题（原实现只更新 availabilityCount 而沿用旧 seats 与选择），剩余风险：外部并发变化只在用户触发查询变化或重新加载时同步，不引入轮询或 WebSocket。
- 桌面核心（map-default-1440.png、map-selected-1440.png、map-filter-1440.png、map-repair-1440.png、map-zoom-1440.png）：与原型构图、桌椅形态、中轴过道、右栏插画与确认区层级一致；真实数据、筛选零结果与预览说明替代模拟提交与冲突开关；桌面页面级重复说明已移除，底部清晰。存在差异：状态图例含当前不可选、停用与不符筛选，确认区仅预览与取消选择，演示房间 layout_config 为空不显示入口/窗边装饰。已修复问题：去掉重复页底预览文本；刷新过程显示状态提示并禁用座位。剩余风险：字体渲染随系统不同。
- 手机核心（map-default-390.png、map-selected-390.png、map-filter-390.png、map-repair-390.png、map-zoom-390.png）：默认与选中态底部仅一份预览提示，确认区紧凑显示座位/设施/时段/签到提示/预览说明/取消选择，缩放 150% 时容器内部滚动并可恢复视图；无水平溢出、无说明文字被导航遮挡。存在差异：手机确认区无原型确认预约主按钮，以取消选择与预览说明替代；缩放控件包含恢复视图按钮。已修复问题：移除重复页面说明解决底部提示重复与导航遮挡；确认区与地图面板保持 10px 间距；剩余风险：触屏真机手势未单独录制。
- 交互与对账：五房校验、筛选坐标稳定、页面与 availability 对账、键盘焦点/Enter/空格、拖拽与手机缩放复位均在本轮浏览器日志重新记录；本地 52 项既有测试与新增 7 项数据编排反例全部通过。

## 回归与风险
static 通过（工程检查 439 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；build 通过（vue-tsc 与 Vite 生产构建）；regression 通过（工程检查、backend pytest 76 passed in 120.12s、前端类型检查与构建）；前端纯逻辑测试 59 项通过，并单独保存修复前失败与修复后通过日志。遗留风险与局限：演示数据 rotation 全为 0、layout_config 为空、无 DISABLED 座位，旋转/入口/停用由临时夹具与纯测试验证；页面不主动轮询外部变化，用户需通过切换时段/设施、重新加载或页面刷新获得最新状态，符合禁止全局轮询与 WebSocket 约束；同一接口暂时不一致采用同一版本有限重试 2 次后明确报错，不无限重试；当前不可选仍不区分他人预约、闭馆或未开放原因；预约提交与签到属于 M5.3；视觉质量由 Codex 独立审查并由用户最终验收。

## 用户复验
可查看 round-02 的十张双视口核心截图、四张返工一致性截图、logs/browser-flow.txt、logs/m52-api.txt、修复前失败日志 logs/rework-prefix-fail.txt 与修复后 logs/frontend-logic.txt；按计划临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可重复运行工程检查、backend pytest、前端 59 项纯逻辑测试与生产构建。所有临时房间、座位、预约、账号与会话已清理，quietseat_test 已恢复 users=302、rooms=5、seats=216、reservations=10000、violations=800、sessions=0 等基线，回环服务均已停止。
