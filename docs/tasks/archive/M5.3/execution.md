# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对 backend/app/api/reservations.py、services/reservations.py、repositories/reservations.py、services/expiry.py 与 database/05_functions.sql：确认创建 201/422/403/409、本人分页 start_time DESC,id DESC、他人 404、取消/签到/签退 200 幂等与跨状态 409 RESERVATION_STATE_CONFLICT、签到窗口 [开始−10 分,开始+15 分)、签退 [开始,结束] 含两端、仅本人按需过期结算与周期任务默认关闭；确认 401 INVALID_CREDENTIALS、401 UNAUTHENTICATED、403 ACCOUNT_RESTRICTED 与 ACCOUNT_DISABLED 服务层测试口径。
- [x] S02 先建立失败反例并修复：新增 frontend/tests/reservationState.test.ts、reservationCoordinator.test.ts、reservationCatalog.test.ts、reservationPagination.test.ts、reservationStore.test.ts 与 reservationRoutes.test.ts；round-03 按独立复核新增预约分页 total 漂移/重复/缺失反例、取消/签到/提前结束动作回执超时未生效/恢复/其他终态反例、真实 Store 编排旧签到回执覆盖 COMPLETED 反例与存储不可用/写入异常/回读失败拦截创建反例，先运行保存失败输出后逐项最小修复，全套 20 套件 101 项通过。
- [x] S03 扩展 frontend/src/api/reservations.ts：新增 createReservation、fetchReservation、cancelReservation、checkInReservation、checkOutReservation，保留 page_size=100 逐页全量本人列表与统一 apiRequest 错误解析和 401 处理。
- [x] S04 新增 frontend/src/lib/reservationCatalog.ts：按房间列表去重获取详情与完整座位（不沿用时段可用性），仅缓存 seat_id 到房间、楼层、座号与设施；失败与缺失时统一降级“座位信息暂不可用 · 预约 #id”，加载中显示“座位信息加载中…”，不伪造名称或推导可用性。
- [x] S05 新增 frontend/src/lib/reservationCoordinator.ts、reservationData.ts 与 stores/reservations.ts：请求协调器同步写锁、账号代次、POST 前必须持久化并回读校验非敏感意图（存储失败阻止提交）、强制刷新只读核对、旧账号响应与写前旧读丢弃；round-03 动作回执按操作类型核对目标状态，仍为原状态保持待核对，其他状态说明未生效且不视为成功；Store 编排层按回执序号只应用一次并以更新时间和终态守卫防止旧回执覆盖真实读取。
- [x] S06 改造 MapTicket 与 SeatMapView：移除仅预览提示，新增确认预约弹窗、真实 POST 201 跳转当前预约 highlight、四类 409 按 code 恢复；真实并发与真实浏览器验证座位冲突保留日期/时段/筛选、清选择、完整刷新后 A19 不可选且 3 座可选，改选 A20 手动确认成功。
- [x] S07 新增 ReservationsView 与 ReservationDetailView：当前/历史两个 tab、按状态真实空态/错误重试、当前升序与历史降序、可刷新深链详情、按 id 高亮定位；历史只读并显示真实学习时长、取消与违约记录。
- [x] S08 改造 Home、AppHeader、BottomNav、Explore：导航新增我的预约（桌面与手机三栏）；首页展示最早仍有效预约并支持查看详情；全局 dataVersion 在写成功/动作完成后驱动列表与详情刷新，探索页在版本变化时重读，写前旧读由 readStamp 丢弃。
- [x] S09 实现取消、签到、提前结束二次确认与统一 AppDialog（焦点陷阱、Esc、焦点归还、滚动锁定、aria）；动作期间全局写锁禁用按钮；服务端拒绝回读最新状态；真实浏览器验证取消返回无副作用、确认后进历史，13:50 提前签到记录 13:50 且开始前禁止提前结束，14:00 起学习可提前结束，15:00 结束记录 60 分钟且 15:30 可重新预约，17:00 到期结算完成与未签到违约。
- [x] S10 实现回执丢失、超时、写后读取失败与刷新重进待核对：真实测试用浏览器测试注入在 POST 已返回 201 后丢弃响应，地图进入待核对且 POST 计数 1；强制刷新后自动只读定位唯一记录并清除意图，不再次 POST；内存注入未真正发出请求并查无记录时保持待核对不误判成功；退出切换账号后清除意图且其他账号不展示；支持显式放弃核对。
- [x] S11 保持 M5.2 seatState/seatMapSession/useRoomMapQuery 约束与策略，65 项既有测试继续通过；round-03 重做“我的预约”桌面横向预约票卡、主题插画、独立时间线区域与明确新预约入口，保持移动端紧凑布局与品牌风格；round-04 仅修正移动端待核对状态：收起无实际操作价值的吸附确认栏，保留待核对提示与核对入口，使地图图例、缩放控件与底部导航完整可访问，桌面与普通选座/409 设计保持不变；同步 docs/design.md 与 README.md。
- [x] S12 round-04 运行 frontend 20 套件 101 项通过（round-02 原有 89 项、新增 12 项、旧测试未删除）、npm run build、scripts/check_project.py、backend pytest 76 项通过；核对未修改后端/数据库结构/Harness/历史证据/package-lock.json；对移动端待核对修复重采 390×844 截图并核验控件边界、点击、滚动与导航安全距离；清理临时夹具后 9 表与基线一致，临时脚本与服务关闭清理。
