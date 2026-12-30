# 本轮验收

## 环境与变更
分支 feat/m5.3-reservation-flow，按用户与 Codex 独立复核意见执行 reject → retry 限定返工，保留 round-01、round-02 全部历史证据与原轮次，新增 round-03。变更：
- 分页完整性：frontend/src/lib/dataFlow.ts 新增 IncompleteListError 与 fetchConsistentPages（校验跨页 total 漂移、重复 id、缺失记录与记录标识，最多两次完整重读）；frontend/src/api/reservations.ts 本人列表改用严格分页；frontend/src/stores/reservations.ts 读取不完整时显示明确错误并允许重试，不再静默去重接受。
- 动作回执核对：frontend/src/lib/reservationCoordinator.ts 的 reconcileAction 按操作类型核对目标状态（取消 CANCELLED、签到 CHECKED_IN 或带签到事实的 COMPLETED、提前结束 COMPLETED）；仍为原状态保持待核对并提供继续查询，其他状态解释实际状态且标记操作未生效，禁止自动重发，不将读取成功视为写入成功。
- 旧回执覆盖：新增 frontend/src/lib/reservationData.ts 真实 Store 编排层，协调器增加回执序号；Store 按序仅应用一次写入回执并按 updated_at 与终态守卫不覆盖较新的真实服务端读取；账号切换清空列表与回执序号。
- 意图持久化：POST 前必须保存非敏感意图并回读验证 id/accountId；存储缺失、setItem 异常或回读不一致时阻止创建并提示，不退化内存 pending。
- 视觉重做：新增 frontend/src/components/ReservationListCard.vue，重构 ReservationsView 桌面横向票卡（1270px 铺满宽度、座号/房间时段/主题插画/操作区、独立浅绿时间线面板、顶部“＋ 新预约”）、减少重复字段与工程说明文字；reservationState.ts 新增 buildReservationTimeline；styles/components.css 保持移动紧凑布局；详情继续使用既有组件并复核截图。
- 测试与文档：新增 frontend/tests/reservationPagination.test.ts、reservationStore.test.ts，扩充 reservationCoordinator.test.ts；package.json 仅追加测试文件；同步 docs/design.md、README.md 与本任务材料。未修改后端、数据库结构、Harness、依赖锁文件或历史证据。

环境：127.0.0.1:5432 quietseat_test、127.0.0.1:8000 回环测试档案 uvicorn、127.0.0.1:5173 Vite；临时标记 m53r3 / m53r3b 的账号、房间 998/999、座位 2840-2849、预约、违约与会话验证后全部清理，基线恢复。受控时钟、浏览器冻结时间、回执/存储/分页故障注入仅存在于临时测试脚本和浏览器新文档注入，结束后脚本删除，不进入产品；测试凭据仅运行时环境变量传入，不落盘或进入日志/截图；系统时间未修改。

## 实测结果
1. 预约分页完整性：修复前 reservationPagination.test.ts 失败（缺严格重读实现）；新增反例覆盖第一页 100 条 total=101、分页期间新增后第二页 2 条 total=102 且含重复 id -> 拒绝并有限重读，第二次一致时得到 102 条唯一记录；持续漂移/重复/空页/短页均抛 IncompleteListError。修复后真实浏览器注入相同分页响应，页面经两次重读显示“暂时无法加载本人预约 / 本人预约列表读取不完整，请重试。 / 重新加载”，列表 0 条，重试仍明确报错，不把不完整列表作为成功或用于确认待核对；真实列表正常路径已由创建/取消/历史/详情与跨页同步流程验证（见 logs/frontend-logic.txt、logs/frontend-prefix-fail.txt、logs/m53-browser-flow.txt、pagination-incomplete-desktop.png）。
2. 取消/签到/提前结束回执核对：修复前 4 项动作核对反例失败（详情仍为原状态却进入 done 并清除 pendingAction）。修复后：取消超时后详情仍 BOOKED 保持待核对且 pendingAction 保留，再次查询 CANCELLED 才 done；签到超时后 BOOKED 保持待核对，CHECKED_IN 或带 check_in_time 的 COMPLETED 确认，NO_SHOW 解释“已违约…签到未生效”；提前结束超时后 CHECKED_IN 保持待核对，COMPLETED 确认，CANCELLED 解释“已取消…提前结束未生效”；三类均只读查询一次详情、不自动重发写请求，其他终态标记 failed 并说明实际状态。真实数据库与浏览器复核签到提前/学习中/提前结束/取消/违约状态与时间戳（见 logs/frontend-logic.txt、logs/frontend-prefix-fail.txt、logs/m53-api-flow.txt）。
3. 旧操作回执覆盖终态：修复前真实 Store 编排套件失败（旧 CHECKED_IN 回执在无关创建时被再次应用，覆盖 COMPLETED 服务端读取）。修复后真实协调器 + Store 编排层反例通过：签到回执应用 CHECKED_IN -> applyLoadedList COMPLETED -> 发起无关创建 -> 旧记录仍 COMPLETED、新记录出现且不重复；较旧回执 applyReceipt 返回 false，终态不被非终态覆盖，较新回执可应用，账号切换清空列表与序号；前端 20 套件 101 项全部通过且保留原有 85 项全部通过（见 logs/frontend-logic.txt、logs/frontend-prefix-fail.txt）。
4. 意图持久化失败：修复前存储不可用/抛错反例失败（仍发送 POST）。修复后存储缺失、setItem 抛 QuotaExceededError、setItem 无回读三类均进入 rejected/storage-error、意图为空、POST 调用 0；正常路径仍保证发生在 POST 之前且刷新恢复与账号切换保持通过。真实浏览器注入 setItem 抛错后页面显示“无法可靠保存待核对信息，本次预约未提交，请检查浏览器存储设置后重试。”，POST 计数 0、本地意图为空、数据库 0 行（见 logs/frontend-logic.txt、logs/frontend-prefix-fail.txt、logs/m53-browser-flow.txt、storage-error-desktop.png）。
5. 桌面视觉与证据：重新按最终代码在 1440×900 与 390×844 设置视口、记录 innerWidth/innerHeight/devicePixelRatio/scrollWidth，采集后读取 PNG IHDR 核对实际宽高；23 张最终截图的 PNG 实际宽高均为声明尺寸（13 张 1440×900、10 张 390×844，见 logs/m53-png-dimensions.txt 与 logs/m53-browser-flow.txt）。桌面“我的预约”恢复横向铺满内容宽度票卡（实测宽 1270px）、大宋体座号、房间/时段/楼层层级、RoomScene 主题插画、右侧操作区与下方独立浅绿时间线面板、＋新预约入口；历史沿用横向插画票卡与只读操作；移动保持紧凑两行票卡/时间线与底部导航，所有记录 scrollWidth≤innerWidth（根文档 scrollWidth 390=innerWidth 390；桌面出现纵向滚动条时 scrollWidth 1425≤1440）。
6. 真实流程复核：受控时钟 13:50 创建 21760（201）、提前签到 13:50、14:15 学习中 15 分钟、15:00 提前结束 COMPLETED 60 分钟；取消 21761 与浏览器取消 21769（返回无副作用、确认后历史与数据库 CANCELLED）；按需结算 21762 NO_SHOW 且 violations=1；双隔离身份真实 409 SEAT_TIME_CONFLICT（桌面 A19 19:00-20:00 与移动 A20 20:00-21:00）保留时段筛选、刷新后不可选并降为 3 座；回执丢弃后强制刷新只读定位 A18/21768，POST 计数保持 1、意图清除且数据库仅一条；未发出请求保持待核对；真实创建 21770 后首页下一场与探索余座同步为 3 座（见 logs/m53-api-flow.txt、logs/m53-browser-flow.txt）。

## UI 联调
桌面 1440×900（PNG 实际宽高 1440×900）：
- map-desktop.png：最终代码地图，4 座可选、A22 维修、真实确认区。
- confirm-dialog-desktop.png：A19 预约确认弹窗，房间/座号/日期/时段/签到提示。
- current-ticket-desktop.png：重构后的当前票卡（待签到，A18，宽 1270px，含插画/操作区）与独立浅绿时间线 13:50/14:15/16:00，签到按钮在 13:50 可用。
- checked-in-early-desktop.png：13:50 已签到票卡与时间线（开始前提前结束禁用）。
- studying-desktop.png：14:15 学习中票卡（正在学习 15 分钟，可提前结束）。
- detail-desktop.png：已映射 A18 的详情页与详细时间记录。
- history-desktop.png：历史横向插画票卡列表（已取消/已违约/已完成，学习 1 小时，只读详情与再次选座）。
- home-next-desktop.png：首页下一场预约卡片与真实房间列表。
- conflict-desktop.png：409 后提示、3 座可选、A19 不可选、选择清除且保留时间筛选。
- pending-desktop.png：回执丢失待核对提示、确认禁用与“核对预约”入口。
- recovered-hard-refresh-desktop.png：强制整页刷新后“已找到匹配预约 · A18”与查看我的预约入口，不重复提交。
- storage-error-desktop.png：存储失败阻止提交的明确错误提示。
- pagination-incomplete-desktop.png：持续分页不一致时“本人预约列表读取不完整，请重试。”错误与重新加载入口。
移动 390×844（PNG 实际宽高 390×844）：
- map-mobile.png、map-selected-mobile.png、confirm-dialog-mobile.png：地图、紧凑选择条与弹窗，滚动宽度 390。
- conflict-mobile.png：409 重选保留筛选提示与不可选状态。
- current-ticket-mobile.png、history-mobile.png、detail-mobile.png：紧凑票卡、紧凑时间线、历史 4 条列表与详情，无横向溢出。
- checked-in-early-mobile.png、studying-mobile.png：已签到提前状态与学习中时间线。
- pending-mobile.png：待核对提示可滚动访问且不遮挡确认区与导航。
与原型差异：无演练栏、时钟推进、异常情境下拉、预选 A18、演示身份、固定日期或示例历史；时间线辅助说明使用真实服务端状态语义；移动票卡隐藏插画以保持紧凑；确认区/待核对提示不遮挡地图缩放区与底部确认区；上述为执行 Agent 技术验证，待 Codex 独立复核与用户验收。

## 回归与风险
static PASS（exit=0, 168ms）；build PASS（vue-tsc 与 Vite，exit=0, 3393ms）；regression PASS（工程检查、backend pytest 76 passed in 109.94s、前端类型检查与构建，exit=0, 114261ms）；前端 20 套件 101 项全通过（pass 101, fail 0, exit=0），保留原 85 项全部通过。清理临时夹具后 9 表计数 users=302（学生 300、管理员 2、受限 60）、rooms=5、seats=216、schedules=35、closures=0、reservations=10000（booked=300、checked=100、completed=8000、cancelled=800、noshow=800）、violations=800、audit_logs=0、sessions=0、maintenance=4，与基线一致；序列未重置；临时脚本、截图缓存、测试会话与回环进程已清理/停止。风险与局限：分页严格模式仅用于本人预约，房间分页保持原行为；存储不可用时按设计阻止新建并提示，用户需允许站点会话存储；动作回执核对仍依赖服务端详情状态，其他终端状态只解释不重放；受控时钟/故障注入仍为测试环境验证；最终视觉与结论待 Codex 复核与用户验收。

## 用户复验
可检查本目录 23 张真实截图、logs/m53-png-dimensions.txt、logs/m53-browser-flow.txt、logs/m53-api-flow.txt、logs/frontend-prefix-fail.txt、logs/frontend-logic.txt；临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可重复执行工程检查、backend pytest、前端 20 套件 101 项测试与生产构建。临时夹具已清理，quietseat_test 已恢复基线，临时脚本与回环服务已关闭。
