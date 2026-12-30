# M5 阶段验收与演示素材索引

本文整理 M5.1–M5.4 学生端阶段的验收矩阵、端到端流程证据、代表性截图、与高保真原型的差异、期末答辩 5 分钟演示路线和可复用材料。M5.4 当前活动任务状态以 `python scripts/task.py status` 为准；本文编写时 M5.4 处于实施与证据采集阶段，待用户与独立复核验收。

## 路径与证据引用约定

- M5.1、M5.2、M5.3 已验收归档，本文使用相对 `docs/` 的稳定链接（`tasks/archive/...`）引用其报告与截图；这些链接在 M5.4 合入与归档前后均有效，不修改历史封存材料。
- M5.4 当前任务证据位于任务目录 `evidence/round-01`，验收归档后的 Harness 永久目录为 `docs/tasks/archive/M5.4/evidence/round-01/`。为避免 active → archive 迁移导致相对链接失效，本文对 M5.4 证据采用“证据编号 + 文件名”的路径说明，不写指向 active 目录的 Markdown 链接；实际文件在对应任务目录的 `evidence/round-01` 下。
- M5.1–M5.3 历史材料仅作为已封存证据引用；M5.4 新状态以 M5.4 当前代码在该轮重新采集的证据为准。

## M5 阶段验收矩阵

| 任务 / 用例 | 范围与结果 | 交付与合并 | 验收证据 |
| --- | --- | --- | --- |
| M5.1 学生端壳、登录、首页、探索 | 松绿/暖白/陶土设计变量、登录与角色分流、会话过期、首页、探索搜索与设施筛选、响应式导航；A06/A07 入口真实联调 | 提交 `5694d19`，合并 `e72fd27`，已归档 | [round-01 report](tasks/archive/M5.1/evidence/round-01/report.md) |
| M5.2 SVG 座位地图与跨接口一致性 | 数据库坐标/旋转动态座位、维修与不可用状态、筛选布局稳定、键盘/缩放/移动适配、本人预约与 available 一致性两轮反例修复 | 提交 `c496308`，合并 `c2a5215`，已归档 | [round-03 report](tasks/archive/M5.2/evidence/round-03/report.md) |
| M5.3 学生预约闭环与异常恢复 | 真实创建、签到、提前结束、取消、详情、四类 409、待核对强制刷新、严格分页、动作回执核对、旧回执覆盖修复、横向票卡与独立时间线、移动待核对收起确认栏 | 提交 `afe7a8a`，合并 `e1fdb6f`，已归档 | [round-03 report](tasks/archive/M5.3/evidence/round-03/report.md)、[round-04 report](tasks/archive/M5.3/evidence/round-04/report.md) |
| M5.4 端到端验收与体验打磨 | 本阶段在分支 `feat/m5.4-e2e-polish`（基线 `e1fdb6f`）执行；覆盖完整闭环、真实双身份并发、M5.2/M5.3 回归、五视口、异常状态、窄屏修复与 M5 材料整理 | 当前任务待验收；证据 round-01 | 本文下节与 M5.4 任务报告（`evidence/round-01/report.md`） |
| A13（路线图 M5.4 指定验收用例） | 1440×900 与 390×844 完成选座流程、快速切换日期/旧响应不覆盖、另一身份抢先提交、409 保留时段筛选、刷新状态一致、无横向溢出、键盘可选 | M5.4 真实浏览器与 PostgreSQL 复验 | M5.4 证据 round-01：`m54-browser-flow.txt`、`m54-api-flow.txt`、并发与五视口截图；历史对照 [M5.3 round-03](tasks/archive/M5.3/evidence/round-03/report.md) |

M5 阶段支持用例：A06 认证会话由 M5.1 登录页/过期流程与既有后端测试覆盖；A07 可用座位与设施筛选由 M5.1/M5.2 与 `get_available_seats` 覆盖；A10、A11、A12 的服务端规则与界面展示由 M4 后端回归和 M5.3 受控时钟证据覆盖；A02–A05、A08、A09、A14–A20 属于数据库初始化、后端并发/统计、管理端与交付阶段，不在 M5 范围重复验收。

## M5.4 实测摘要

- 前端自动化基线保持 20 个套件 101 项（round-02 原有 18 套件 89 项，M5.3 新增 12 项，M5.4 未删除旧测试）；后端真实数据库回归 76 项；M5.4 仅改动窄屏 CSS 规则，未修改业务逻辑、协调器、Store、分页、状态机制、后端、数据库结构或依赖。
- 1440×900 桌面完整流程：临时学生甲从登录、首页、探索空间设施筛选与搜索进入长名称临时房间地图，创建 A18 14:00–16:00 预约（201，id=21973），首页下一场、我的预约当前/详情、13:50 签到、14:15 学习中 15 分钟、15:00 提前结束学习 1 小时、历史记录、再次选座失效提示均按服务端状态展示；取消预约返回无副作用、确认后进入历史；多条当前/历史记录在桌面横向票卡与插画布局中正常展示。
- 390×844 移动完整流程：临时学生丙在移动端完成地图筛选选座、确认弹窗、创建 A18 16:00–18:00（201，id=21980）、15:50 签到、16:05 学习中 5 分钟、17:00 提前结束学习 1 小时、创建并取消 A20（id=21981）后历史显示完成与取消两条记录。
- 真实双隔离浏览器身份并发（A13）：学生甲在 `127.0.0.1:5173`、学生乙在 `localhost:5173` 分别通过真实登录页登录不同临时学生账号（Cookie 按主机隔离，互不共享）。双方在提交前打开 2026-12-30 19:30–20:30、电源筛选、同一空座 A20，均显示“3 座可选”与“座位 A20，可选，电源”。两侧页面在测试用 fetch 屏障同时释放真实 POST：学生甲收到 409 `SEAT_TIME_CONFLICT`，学生乙收到 201 并跳转 `/reservations?tab=current&highlight=21977`；学生甲页面保留日期 2026-12-30、时段 19:30–20:30、`power=1` 筛选与“座位刚被预约，已为你保留日期、时段与筛选。请重新选座。”，清除选择、A20 变为当前不可选、计数变 2、确认按钮禁用；完整刷新后手动重选 A19 成功创建 id=21979。数据库最终核对：A20 19:30–20:30 有效记录仅 1 条（id=21977，BOOKED/CHECKED_IN 口径），无第二条重复预约，未泄露另一身份信息。测试屏障仅协调两侧页面真实请求的发出时刻，不替代真实 HTTP/数据库竞争；并发脚本与后端排斥约束测试作为补充。
- 关键回归与异常：M5.2 跨接口本人预约与 available 一致性、M5.3 严格分页 total 漂移/重复/缺失、旧响应不覆盖新结果、回执丢失/强制刷新只读核对、存储写入失败阻止 POST、动作回执状态核对均由 101 项前端测试与 76 项后端回归持续覆盖；真实浏览器验证加载骨架、真实空历史、受控断网/读取失败与重试恢复、慢请求旧响应不覆盖新查询、会话过期跳转登录且不重放写入、浏览器前进/后退、刷新、预约与房间深链、键盘方向选座与 Enter/Space、Esc 关闭确认弹窗并归还焦点，以及 409 保留筛选重选、再次选座失效提示。
- 问题与修复（详见 M5.4 round-01 report）：窄屏 320×568 下顶部时间查询栏日期/时间下拉被截断（P2），按最大宽度 360px 将日期独占一行、起止时间并排两列并保持 44px 控件高度；320 首页 Hero 段落与钟楼插画重叠（P2），通过窄屏内边距与插画宽度调整消除重叠并复核文本与插画边界；320×568 地图页吸附确认栏覆盖 A18 座位并拦截点击（P2），在窄屏且短视口下改为自然文档流（确认区位于地图面板之后，底部导航固定并保留滚动空间），A18 点击、确认弹窗、图例与缩放控件、导航均可达。桌面端、普通选座、409 冲突与 390×844 移动布局保持已认可设计。
- 五视口结果：1440×900 与 390×844 完成完整流程与关键异常；1024×768、768×1024、320×568 完成布局、滚动、遮挡、触控目标与导航可达性检查。所有最终截图采集前明确设置视口并记录 innerWidth/innerHeight/devicePixelRatio/scrollWidth，采集后读取 PNG IHDR 实际宽高；37 张最终截图的 PNG 实际尺寸均与声明一致（1440×900、390×844、1024×768、768×1024、320×568），未缩放或修改历史截图。
- 清理与基线：唯一标记 m54x 的临时账号、会话、房间、周计划、座位、预约与违约在验证后删除；9 表恢复 users=302、rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，序列未重置、演示数据未改。

## 代表性截图索引

M5.4 round-01 最终截图（当前任务目录 `evidence/round-01/`，归档后为 `docs/tasks/archive/M5.4/evidence/round-01/`；以下按证据文件名引用）：

| 视口 | 文件与应用状态 |
| --- | --- |
| 1440×900 | `home-desktop.png` 首页；`explore-filtered-desktop.png` 探索筛选；`map-filtered-desktop.png` 地图筛选；`confirm-dialog-desktop.png` 确认弹窗；`current-desktop.png` 当前预约；`current-multiple-desktop.png` 多条当前；`home-next-desktop.png` 首页下一场；`detail-desktop.png` 详情；`checked-in-desktop.png` 提前签到；`studying-desktop.png` 学习中；`history-desktop.png` 多条历史；`reselect-expired-desktop.png` 再次选座失效提示；`concurrency-winner-B-desktop.png` 并发胜者；`concurrency-loser-A-desktop.png` 并发 409 恢复；`concurrency-loser-reselected-desktop.png` 输家重选成功；`slow-old-response-desktop.png` 慢旧响应不覆盖 |
| 390×844 | `map-mobile.png`、`map-selected-mobile.png`、`confirm-dialog-mobile.png`、`current-mobile.png`、`checked-in-mobile.png`、`studying-mobile.png`、`history-mobile.png`、`loading-mobile.png`、`error-retry-mobile.png`、`empty-state-mobile.png`、`session-expired-mobile.png` |
| 1024×768 | `map-1024x768.png`、`history-1024x768.png` |
| 768×1024 | `map-768x1024.png`、`history-768x1024.png`、`login-768x1024.png` |
| 320×568 | `home-320x568.png`、`map-320x568.png`、`confirm-dialog-320x568.png`、`history-320x568.png`、`login-320x568.png` |

已归档可复用代表证据（稳定相对链接）：

- M5.1 登录/首页/探索与响应式：[登录桌面](tasks/archive/M5.1/evidence/round-01/login-1440.png)、[登录手机](tasks/archive/M5.1/evidence/round-01/login-390.png)、[首页桌面](tasks/archive/M5.1/evidence/round-01/home-1440.png)、[首页手机](tasks/archive/M5.1/evidence/round-01/home-390.png)、[探索桌面](tasks/archive/M5.1/evidence/round-01/explore-1440.png)、[探索手机](tasks/archive/M5.1/evidence/round-01/explore-390.png)。
- M5.2 地图与本人预约一致性：[地图默认桌面](tasks/archive/M5.2/evidence/round-01/map-default-1440.png)、[地图手机](tasks/archive/M5.2/evidence/round-01/map-default-390.png)、[本人预约一致状态桌面](tasks/archive/M5.2/evidence/round-03/own-consistency-booked-1440.png)、[非重叠时段](tasks/archive/M5.2/evidence/round-03/own-consistency-nonoverlap-1440.png)。
- M5.3 预约与异常恢复：[409 冲突桌面](tasks/archive/M5.3/evidence/round-03/conflict-desktop.png)、[待核对桌面](tasks/archive/M5.3/evidence/round-03/pending-desktop.png)、[强制刷新恢复桌面](tasks/archive/M5.3/evidence/round-03/recovered-hard-refresh-desktop.png)、[移动待核对修复](tasks/archive/M5.3/evidence/round-04/pending-mobile.png)。

## 与高保真原型的主要偏差

| 项目 | 实际实现 | 原因 |
| --- | --- | --- |
| 演练栏、时钟推进、异常情境下拉、预选 A18、演示身份、固定日期与示例历史 | 全部移除，使用真实时间、真实账号与数据库数据 | 禁止生产模拟控制与模拟数据；M5.1–M5.4 均以真实接口验证 |
| 提交前人为延迟/固定二次查询 | 不使用假延迟，以真实请求 201/409、服务端裁决与必要只读核对为准 | 真实服务响应优先，待核对只读恢复，不伪造网络结果 |
| 桌面地图确认区与我的预约票卡 | 沿用 M5.3 横向铺满票卡、自有主题插画、独立浅绿时间线与＋新预约入口；桌面确认区保持右侧票面 | 已通过 M5.3 独立视觉复核；M5.4 仅修复窄屏与短视口问题 |
| 移动端布局 | 390×844 为紧凑票卡与底部导航；待核对状态收起吸附确认栏；320×568 短屏确认区改为地图面板后的自然流式区域 | 避免窄屏与低高度下确认栏遮挡座位、缩放控件和导航（M5.3 round-04 与 M5.4 实测） |
| 响应式查询栏 | 320px 下日期独占一行、起止时间并排，保持 44px 触控高度 | 避免原生下拉文字截断并维持可点击性 |
| 房间名称与列表 | 使用长名称、多条记录真实数据检查换行与滚动，不以固定样例或截断掩盖溢出 | 课程验收需要验证真实数据长度与多条记录 |
| 管理端/统计/审计页面 | 本阶段不建设 M6 管理端与 M7 统计；管理端仅保留 M5.1 占位与退出 | 按路线图分阶段，不扩大 M5 范围 |

## 约 5 分钟学生端答辩演示路线

演示前准备：在 `quietseat_test` 使用唯一标记临时夹具（临时学生甲乙、长名称临时房间、周计划与 5 个座位含 1 个维修座、必要预约），启动回环测试档案后端与 Vite；受控时钟可置于 13:50，两个隔离身份使用 `127.0.0.1:5173` 与 `localhost:5173` 两个来源分别登录以隔离 Cookie。演示结束清理临时数据并核对基线。所有数据库机制均已在 `database/`、`backend/app/services/` 与 `backend/app/repositories/` 核对存在，未虚构触发器或存储过程。

| 时间 | 环节与操作步骤 | 预期页面效果 | 实际数据库机制 | 可复用截图与证据 | 演示前数据条件 | 异常恢复 / 备用演示 |
| --- | --- | --- | --- | --- | --- | --- |
| 0:00–0:40 | 登录：打开登录页，输入临时学生甲凭据并提交；指出右上角姓名与退出 | 进入首页，显示真实日期问候、查询栏与下一场预约（如有） | `users` 存 scrypt 密码摘要与状态；登录写入 `sessions` 会话行并由 HttpOnly Cookie 保持 | M5.4 `home-desktop.png`；M5.1 [login-1440](tasks/archive/M5.1/evidence/round-01/login-1440.png)、[home-1440](tasks/archive/M5.1/evidence/round-01/home-1440.png) | 临时学生甲 ACTIVE、已知测试口令（运行时环境变量） | 若会话过期自动跳登录并提示“会话已过期”；截图 `session-expired-mobile.png`；登录失败用 M5.1 `login-error-390.png` |
| 0:40–1:15 | 探索与筛选：点击探索空间，选择日期时段，点“电源”筛选并搜索临时房间名，展示房间余座 | 房间卡片余座与服务端一致，筛选与搜索保留在 URL，点击进入座位地图 | 房间接口读取 `study_rooms`、`room_schedules`、`seats`、`room_closures`；可用数由 `get_available_seats` 计算 | M5.4 `explore-filtered-desktop.png`；M5.1 [explore-1440](tasks/archive/M5.1/evidence/round-01/explore-1440.png) | 临时房间 ACTIVE，周计划覆盖所选日期，测试时段有可筛选的可用座位 | 若接口失败显示错误与重新加载（`error-retry-mobile.png`）；可清空筛选或使用归档首页/探索证据说明 |
| 1:15–1:55 | 动态选座地图：进入临时房间地图，展示按坐标/旋转生成的 SVG 座位、维修/不符筛选状态；选择 A18 打开确认弹窗 | 地图座位位置稳定、A22 维修不可选、目标座可选；确认弹窗显示房间楼层、日期时段与签到提示 | `seats` 的 position_x/position_y/rotation/status/设施字段驱动 SVG；`get_available_seats` 排除维修、闭馆与 BOOKED/CHECKED_IN 重叠 | M5.4 `map-filtered-desktop.png`、`confirm-dialog-desktop.png`、`map-mobile.png`、`confirm-dialog-mobile.png`、`confirm-dialog-320x568.png`；M5.2 [map-default-1440](tasks/archive/M5.2/evidence/round-01/map-default-1440.png) | 临时房间含正常、维修与设施不同座位，服务端时钟允许所选时段 | 地图加载失败或跨接口持续不一致显示重试错误；320 短视口确认区流式排布避免遮挡（`map-320x568.png`）；备用 M5.2 地图证据 |
| 1:55–2:45 | 双用户并发抢座：两个已登录隔离身份同时打开同一空座 A20、同为 19:30–20:30 并开启电源筛选，先展示双方提交前 3 座可选；同时提交 | 一侧 201 进入当前预约高亮，另一侧 409 保留日期/时段/电源筛选、清除选择、A20 不可选且计数降为 2；失败方刷新后手选 A19 成功 | `reservations` 上两条 GiST 排斥约束 `exclude_seat_time_overlap` 与 `exclude_user_time_overlap` 使用 `tstzrange(..., '[)')` 且仅约束 BOOKED/CHECKED_IN；创建事务按 `users FOR UPDATE → study_rooms FOR SHARE → seats FOR SHARE` 固定锁序，捕获排斥冲突映射 409 `SEAT_TIME_CONFLICT`/`USER_TIME_CONFLICT` | M5.4 `concurrency-winner-B-desktop.png`、`concurrency-loser-A-desktop.png`、`concurrency-loser-reselected-desktop.png` 与 `m54-browser-flow.txt`、`m54-api-flow.txt`；数据库核对目标座位有效记录 1 条 | 两个隔离来源与临时学生甲乙均已登录，目标座位同一空档无有效预约，受控时钟开启，服务运行 | 若现场只有单一浏览器/无第二会话，改用归档 M5.3 [conflict-desktop](tasks/archive/M5.3/evidence/round-03/conflict-desktop.png) 与并发日志说明，不将顺序请求冒充并发；数据库排斥约束由后端回归 76 项佐证 |
| 2:45–3:40 | 预约成功、签到、提前结束与历史：展示 201 当前票卡与下一场；受控时钟进入签到窗口点签到并确认，再进入学习中点提前结束并确认，打开历史与详情 | 当前预约待签到→已签到（开始前禁用提前结束）→学习中→历史已完成并显示学习时长；再次选座打开失效时段提示 | `reservations.status` 由 `reservations_state_guard` 触发器守卫（仅 BOOKED→CHECKED_IN/CANCELLED/NO_SHOW、CHECKED_IN→COMPLETED，终态拒绝修改）；`updated_at` 由更新时间触发器维护；`calculate_study_minutes` 计算实际分钟；取消/签到/签退为条件更新事务 | M5.4 `current-desktop.png`、`checked-in-desktop.png`、`studying-desktop.png`、`history-desktop.png`、`reselect-expired-desktop.png`、`checked-in-mobile.png`、`history-mobile.png`；M5.3 [round-04 report](tasks/archive/M5.3/evidence/round-04/report.md) | 当前预约处于签到窗口（如受控 13:50 对 14:00 开始），或已有 13:50 签到样本；测试时钟与受控服务一致 | 若现场无法等待边界，使用受控时钟或归档 M5.3 受控时钟证据；409 状态冲突时页面回读最新状态不重复写 |
| 3:40–4:30 | 数据库结果对账：终端或截图展示 `reservations` 中目标座位有效记录、预约状态与时间戳、`violations` 关联，以及当前测试库 9 表基线计数 | 页面显示与数据库查询逐项一致，目标并发时段仅一条有效记录，完成记录 60 分钟，取消/终态无回退 | 9 表：users、study_rooms、seats、room_schedules、room_closures、reservations、violations、audit_logs、sessions；`process_expired_reservations(p_now, p_user_id)` 仅按用户按需结算并将 BOOKED 到期置 NO_SHOW 写入唯一违约、CHECKED_IN 到期置 COMPLETED；每日 480 分钟额度在 `create_reservation` 服务事务中按 `calculate_study_minutes` 核算 | M5.4 `m54-api-flow.txt` 记录最终临时记录与基线；`history-desktop.png`；后端回归 76 passed 的日志由 M5.4 round-01 回归记录提供 | 使用唯一标记临时夹具并记录清理前查询；清理后核对基线 | 若无数据库连接权限，展示 M5.4 round-01 的脱敏 SQL 输出与已归档 M5.3 [round-03 report](tasks/archive/M5.3/evidence/round-03/report.md)；绝不修改演示库或重置序列 |
| 4:30–5:00 | 异常恢复与收束：快速切换时间/筛选或模拟断网，展示旧响应不覆盖、错误重试恢复、待核对只读核对与移动端无遮挡 | 错误提示可重试、旧响应不回写、待核对不重发、窄屏无横向溢出与遮挡 | 前端请求版本/最新门丢弃旧响应；待核对意图写入 sessionStorage 并在刷新后只读核对本人预约；数据库唯一约束与事务是最终裁决 | M5.4 `slow-old-response-desktop.png`、`error-retry-mobile.png`、`loading-mobile.png`、`session-expired-mobile.png`、`empty-state-mobile.png`、归档 M5.3 `pending-mobile`；M5.4 `m54-browser-flow.txt` 对应日志 | 测试受控故障注入仅运行时启用；正常演示不需要构造异常 | 若时间不足，直接展示归档 M5.3 [pending-mobile](tasks/archive/M5.3/evidence/round-04/pending-mobile.png)、[recovered-hard-refresh-desktop](tasks/archive/M5.3/evidence/round-03/recovered-hard-refresh-desktop.png) 并说明为已执行证据 |

## 期末演示素材与复用边界

- 直接复用：M5.1 登录/首页/探索双视口与错误状态截图、M5.2 地图与本人预约一致性反例截图、M5.3 409/待核对/强制刷新/移动待核对修复截图，以及各归档报告和回归日志；无需在 M5.4 重复生成相同历史状态。
- M5.4 新采集：最终代码下完整桌面/移动流程、真实双隔离身份并发前后截图、五视口布局、加载/空态/断网重试/慢旧响应/会话过期与再次选座失效；以 M5.4 round-01 截图为准，历史截图不重命名、不缩放、不改写。
- 演示备用：所有现场实时操作均配有对应归档截图或 M5.4 记录文件名；现场若无法临时启动测试库写入，按 `docs/delivery.md` 展示已留存证据并标明是历史实测，不伪装实时结果。
