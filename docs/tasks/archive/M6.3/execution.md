# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对 M6.1/M6.2 实际接口字段、错误码、分页、expected 旧值、审计格式与 M5 tokens、组件、座位布局、时间工具，完整阅读 M6 设计交接文档与 8 张截图并用 ego-browser 走查原型桌面/移动交互，冻结页面—组件—接口映射、真实口径与原型偏差清单（见 plan.md 与 docs/design.md）。
- [x] S02 先编写前端失败反例测试 adminClient.test.ts / adminLogic.test.ts：真实 HTTP 错误解析与白名单、全量分页重复/缺页/总数漂移、冲突超 10 条、意图存储失败/账号隔离/仅 GET 核对、重复提交锁、错误分类与审计差异格式化；初始运行出现导入路径与断言失败后按最小实现修复。
- [x] S03 扩展路由、角色守卫与登录跳转：新增 `/admin`、`/admin/rooms`、`/admin/rooms/:id`、`/admin/reservations`、`/admin/users`、`/admin/violations`、`/admin/audit-logs`、AdminLayout 与移动抽屉，`/pending` 重定向 `/admin`，ADMIN 默认 `/admin`，按批准更新 redirect 管理员目标断言并保持学生端规则不变。
- [x] S04 扩展 `api/client.ts` ApiError 白名单解析 `conflict_count`、`conflicts`、`current`、`existing_id`、`field`，实现 `api/admin.ts` 与全部真实管理接口/类型/筛选参数封装，保留 401 全局处理。
- [x] S05 实现 AdminLayout、侧栏/移动抽屉、面包屑、真实日期时钟、用户区/退出与 admin.css，严格复用 tokens、宋体标题、等宽数字、BrandMark、AppIcon、AppDialog、StatePanel、RoomScene、CampusHero 与 8px 间距；修复 Vite `/api` 代理保留 Host 以符合管理写同源校验。
- [x] S06 实现工作台：已启用空间（ACTIVE/全部，不冒充当前开放）、今日待签到（上海今日 BOOKED 含未结算说明）、全量分页 maintenance_count 汇总、受限学生 restricted=true、今日预约与最近审计；单指标独立加载/错误/重试不伪造 0，全量分页一致性检查，卡片下钻匹配真实接口或客户端筛选。
- [x] S07 实现空间管理列表（q/status/分页/客户端维修筛选）与新建空间弹窗：布局预设生成真实 seats[] 坐标、设施预设、七日开放计划、初始停用预览；重复资源 409 existing_id/field 与 422 提示；真实创建成功进入详情。
- [x] S08 实现房间详情与管理员座位地图：复用 seatLayout/SeatMap 扩展到 admin 模式（维修/停用/有效预约座位均可选择，真实数据库坐标与旋转、紧凑移动布局、键盘/缩放）；右侧真实有效预约、状态变更 expected/reason、CHECKED_IN 保护；12 条冲突显示总数与前 10 条并保留草稿/查看相关预约/返回/重读/再次确认。
- [x] S09 实现冲突恢复与管理取消：管理取消仅 BOOKED，重复取消保留首次原因与时间；A18 冲突→取消→学生重新抢座→再次拒绝→二次取消→维修成功；七日开放计划编辑与临时闭馆查询/新增（成对日期、带偏移 ISO、冲突/重复资源）验证通过。
- [x] S10 实现预约管理筛选/分页/真实行字段详情与管理取消（终态/CHECKED_IN 只读说明、成功后刷新）；q 仅用于姓名/学号且界面明确不用于预约编号精确查找。
- [x] S11 实现学生管理查询/限制/解除（未来上海时间、expected_updated_at、STALE_WRITE 差异与刷新、保留违约）与违约只读筛选分页（真实学生搜索解析 user_id、预约与日期筛选）。
- [x] S12 实现审计日志筛选/分页（白名单表/操作/日期/操作者/记录键、operator_role 与 SYSTEM 显示）与差异详情（字段标签、空值/缺失区分、复合键 room_id:weekday、长中文与日期、纯文本展示，不将大段原始 JSON 作为主界面）。
- [x] S13 实现写入前最小非敏感意图持久化与请求协调：覆盖新建空间、闭馆、取消、座位/房间状态、计划与限制；存储不可用禁止发送；回执未知强刷后仅 GET 只读核对；双重点击/键盘重复仅一次提交；账号切换不读取前一账号意图、学生访问 `/admin` 被重定向；分离目标已满足与本次审计证明成功。
- [x] S14 第一轮视觉自查：ego-browser 对照 QuietSeat-M6.html 与 8 张参考截图走查工作台、空间、新建、地图、冲突、计划、闭馆、预约、学生、违约、审计与移动端，发现并限定修复移动地图紧凑布局、表格名称/说明换行、移动空间行箭头换行、弹窗初始焦点导致底部滚动与移动端 hero 文案遮挡，修复后复验。
- [x] S15 `frontend/package.json` test 脚本显式纳入 `adminClient.test.ts` 与 `adminLogic.test.ts` 并核对 `npm test` 输出 25 套件 116 项（101 既有 + 15 新增）通过、失败 0、跳过 0；同步 `docs/design.md` 与 `README.md` 的真实口径、管理端路由、错误结构、冲突/意图恢复与全部原型偏差、接口缺口和 Vite 代理说明。
- [x] S16 冻结前执行 `check_project.py`、`vue-tsc --noEmit`、生产构建与 `npm test` 全部通过；既有 redirect 管理员断言按批准由 `/pending` 更新为 `/admin`（测试数量保留、学生规则未变）；后端 118 项由 Harness 完整回归再次验证。
- [x] S17 冻结源码后第二轮正式联调：fresh 唯一标记夹具下 ego-browser 采集 52 张真实 PNG 与交互/视口数据（桌面 25 张、移动 13 张、1024×768/768×1024/320×568 共 12 张、学生端一致性 1 张及异常状态），覆盖工作台/空间/新建/座位/计划/闭馆/预约/冲突/学生/违约/审计/差异/异常与五视口；真实 API 数据库脚本验证双管理员旧值竞争、冲突、取消重抢、已签到保护、闭馆、限制、余量一致与审计对账；受控传输故障与纯逻辑测试分层记录。
- [x] S18 按明确归属清理临时夹具（清理后 audit_logs=0、users_left=0、rooms_left=0），核对九表演示数据、audit_logs=0、sessions=0、正式 10 个触发器与 3 个函数、无 m63 临时对象、序列未回退与回环进程停止；更新文档与报告材料，执行 preflight、verify、review 后停在 ACCEPTANCE 等待 Codex 独立复核。

## 数据一致性分层与原型偏差记录

- DC01 两管理员同座位/同计划竞争：真实数据库/API（`m63-api-report.json`：`two_admins_seat` 与 `schedule_competition` 200/409 STALE_WRITE、DB 值、审计唯一行）与浏览器旧值竞争（`desktop-11-stale-write-1440.png`）；真实浏览器/独立会话。
- DC02 STALE_WRITE 保留草稿与最新差异：浏览器 `staleDraft.reason=草稿保留测试`、最新 current 字段展示与 `重新读取最新值`；逻辑测试覆盖错误分类。
- DC03 有效预约冲突拒绝与定位：浏览器 12 条冲突（`desktop-06-conflict-many-1440.png`，明确共 12 条仅展示前 10）、A18/A23/A20 冲突与相关预约/处理入口；API 真实 409 conflict_count/conflicts。
- DC04 取消后重读再确认原维护：浏览器管理取消后原维修草稿保留并要求再次确认，二次取消后维修成功、DB 与审计对账；API 重复取消保留首次原因与时间。
- DC05 取消后学生重新抢座再次拒绝：浏览器内独立学生会话 201 重新抢座后管理员原草稿确认再次 409，二次取消后才成功；API 同步验证。
- DC06 已签到不可强制取消：A23 冲突弹窗显示“已签到，不可强制取消”（`desktop-07-checked-in-protect-1440.png`）且 API 管理取消 409 RESERVATION_STATE_CONFLICT。
- DC07 写入进行中禁止重复提交：前端逻辑 WriteGate 测试通过；浏览器连续点击确认仅产生 1 条审计（`doubleClick.auditRows=1`）。
- DC08 回执丢失只读核对：浏览器页面内受控 fetch 丢失响应（服务端已提交）→“写入结果未知”保留意图→强制刷新显示待核对横幅→只读核对（仅 GET）经当前操作者审计证明成功并清除提示，未自动重发（`desktop-12/13/14`）；逻辑测试覆盖其他管理员完成/多匹配/查询失败。
- DC09 写入成功后查询失败不重复提交：前端写成功路径仅触发 GET 刷新与错误重试，逻辑测试 classify/协调器验证无自动重试写请求；不冒充真实网络。
- DC10 迟到旧响应不覆盖：现有 M5 createLatestGate 逻辑与 reservationCoordinator 测试保留通过；管理端使用请求代次/Abort 信号与逻辑测试覆盖重复/旧响应丢弃。
- DC11 账号切换、权限过期与缓存隔离：浏览器学生账号访问 `/admin` 重定向 `/home`（`studentAdminDeniedPath=/home`），隔离意图逻辑测试按账号 key 不读取其他用户，过期会话真实 API 401；保留 M5 会话过期测试。
- DC12 管理维护后学生端余量与地图一致：浏览器学生端 `/rooms/:id` A18/A04/A09 显示 maintenance，API `student_availability_count = student_seats_available_count = get_available_seats = 20`，与管理员/数据库一致（`student-01-room-maintenance-1440.png`）。
- DC13 审计逐项对账：API 真实审计日志核对 A18 仅一条成功 UPDATE、失败冲突无审计、计划仅变化 close_time、闭馆 INSERT 白名单、限制/解除两条 restricted_until、取消一条；浏览器审计列表/差异详情（含长中文原因）与 `audit_new`/`audit_keys` 一致，敏感扫描无 scrypt/password_hash/token_hash/cookie。
- 原型偏差：无 dashboard/heatmap 与伪造统计，工作台使用真实组合口径；无单预约查询，详情用列表行、冲突直接打开管理取消；无管理员姓名接口，操作者显示角色+编号/系统；审计无自由文本搜索；违约只读按 user_id/reservation_id/日期；闭馆仅查询与新增；房间列表不显示每日开放时间与推断开放状态；新建空间布局预设生成真实 seats[] 坐标/设施/计划并显示初始停用预览；原型固定日期、演练时钟、预置身份、内存数据与固定数量全部移除。


## 第三轮限定返工记录（round-03）

- [x] R01 复现修复前失败：用实际 `recoverAdminIntent`、API 客户端与受控 HTTP Response 复现历史旧审计、反向方向审计、多条匹配审计均错误返回 confirmed，并用实际 `saveAdminIntent` 复现同一账号第二次意图覆盖第一条；4 项断言失败后保留现场。
- [x] R02 修复回执确认：新增 `adminTime.ts` 统一绝对时间点与周计划本地时间比较；`AdminIntent` 升级版本 2（唯一 id、账号、基线最大审计编号与服务器时间），写入前读取同范围审计基线排除历史；恢复按 8 类写操作分别校验资源唯一匹配、当前目标状态、唯一候选审计的操作者/表/记录键/事件类型/时间范围/精确前后值方向，旧值等于目标、缺失字段、反向、历史、其他操作者、多候选/多资源均不确认成功；更新 `adminRecovery.test.ts` 14 项及既有 `adminLogic.test.ts`。
- [x] R03 修复意图覆盖与账号隔离：存在未决意图时统一阻止第二次写入，全部 8 个写入口改用 `prepareAdminIntent`；清除必须匹配账号与意图标识；异步回调捕获发起时账号与意图身份，写入前及响应后校验当前账号；新增明确后果说明的放弃待核对确认弹窗；覆盖跨页面、强刷、账号切换、旧账号作用域与放弃反例。
- [x] R04 修复移动端工作台遮挡与产品文案：问候区文字/插画网格分离（88px/72px），精简工作台与各管理页指标说明和对象名称；ego-browser 实测五视口实际文本渲染行与插画零重叠、无横向溢出。
- [x] R05 最终源码冻结后新建 round-03 证据：固定项 static/build/regression PASS（后端 118 passed），前端正式 `npm test` 28 套件 130 项通过；真实回环夹具复核响应丢失、历史审计、其他管理员、多候选、二次写入阻止、刷新/账号切换、成功后 GET 失败不重复写入并采集 51 张最终源码 PNG；精确归属清理 35 条临时审计，九表基线/10 触发器/3 函数保持；准备报告、审查与用户复验材料并停在 ACCEPTANCE。


## 第四轮限定返工记录（round-04）

- [x] R06 新建空间座位数核对：先补 16/8 失败反例（修复前返回 confirmed），随后在 `adminRecovery.ts` create-room 目标核对中加入真实 `seat_count` 正整数且等于意图 `seatCount` 的校验；修正既有正向夹具为 16 座，新增 16/16、16/8、缺失、非法值 4 个独立测试；逐项审查其他恢复类型持久化字段，仅发现并修复该同类缺陷。
- [x] R07 提交快照与异步窗口：`AdminRooms.vue` 确认时生成不可变业务快照并供校验、基线、意图与实际 POST 共用，原因全文仅内存保存；全部 8 个管理写入口排查并改用确认快照；所有弹窗可编辑控件显式绑定提交期间 `:disabled`；受控慢审计查询实测 18 个控件禁用、篡改无效、POST 仅 1 次且与落库/审计一致。
- [x] R08 390px 日期眉题最小优化：正常间距与“· 周三”，移动端调整字号字距与 ≤380px 不换行；390/320 复测单行且与插画零重叠、无横向溢出。
- [x] R09 round-04 正式证据：Harness 原生 `run` 重新采集 static/build/regression（后端 118 passed），前端 `npm test` 28 套件 134 项（保留 130 项有效覆盖 + 新增 4 项反例）；采集 4 张最终源码 PNG 与独立 `screenshots-manifest.json`，自动采集 `manifest.json` 保持原生未被覆盖；精确清理 m63q 临时夹具并核对九表基线/10 触发器/3 函数，准备报告、审查并停在 ACCEPTANCE。
