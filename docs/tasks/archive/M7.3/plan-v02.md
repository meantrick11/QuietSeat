# M7.3 · 统计可视化前端实施计划

## 建设背景

M7.1 四视图与 M7.2 只读统计 SQL/API 已验收、集成、发布并归档，`develop` 与 `origin/develop` 同步于 `06b0f4071eae49801e2d38f60dee84227ed1d96d`；前端现有 M5 学生端与 M6 管理端仍没有学习足迹和运营分析页面，M7.2 的 `/api/me/statistics`、`/api/admin/dashboard`、`/api/admin/heatmap` 尚未接入真实界面。已重新完整读取 M7 设计交接包 `QuietSeat-M7.html`、`Visual.md`、`Contract.md`、`Acceptance.md`、`A16.json`、全部 8 张参考截图（admin/student/heatmap/a16 及 mobile/small/heatmap-a16）并实际走查原型：管理端可切空间/7–30 天/趋势指标、点趋势日与热力格、看热门座位与未预约弹窗和指标说明；学生端可点日历查看当日明细与常去空间；A16、无数据、加载失败与重试均已走查，390 宽度无页面横滚。原型使用合成数据、固定 2026-12 样本、演练身份/时钟和离线重试，不含真实认证、服务端快照、权限错误、历史翻月与慢请求，只能作视觉与交互输入，不能作为实现证据。M7.2 复核记录的非阻塞事项为 `include_heatmap=true` 时仓储异常返回 None 可能缺少 `heatmap` 字段：本轮不修改已验证后端源码，前端按响应完整性守卫将其视为不一致错误并明确失败/重试，不静默缺图或补假数据。

## 建设目标

交付真实 API 驱动的学生学习足迹与管理员运营分析页面，实现 SQL、接口与界面一致展示。

## 预期成果

交付 `/statistics`（学生学习足迹）与 `/admin/statistics`（管理端运营分析）真实页面、统计 API 客户端、筛选/快照/旧响应隔离状态管理与可访问图表组件，并同步导航、路由、测试和文档；不改动 M7.1/M7.2 后端、SQL、数据库或 Harness，不新增前端依赖。

- **学生端学习足迹 `/statistics`**：复用学生端布局/顶栏/底部导航与校园主题 Hero，呈现本月已完成学习时间、学习日、完成场次与日均分钟；周一开头的月度学习日历（空白补位不可点、零分钟点状、未到日期置灰、选中日陶土描边）；右侧/下方按所选日展示已完成空间、座号、计划区间与完成分钟；常去空间按整月完整 sessions 的完成分钟降序、同值按 room_id 稳定排序；支持历史月份前后切换（未来月禁用）、URL 状态恢复与初始选日（本月最近有分钟日，否则范围末日）。
- **管理端运营分析 `/admin/statistics`**：复用 AdminLayout 侧栏/移动抽屉并新增“运营分析”入口；首排当前上座率松绿卡（仅表达此刻）与区间内预约总量/签到率/已完成学习时长三卡；第二排约 2:1 的每日趋势（预约量/分钟/签到率切换，选中日陶土色与精确同日数字）和热门座位（保留并列密集排名，明示前 5 行截断）；第三排全宽星期×小时热力图（0–23 时、五档颜色按当前最大值分档且 0 单独一档、文字单位/最大值/边界、点选精确读数）；期间未预约座位按房间分组弹窗并注明含停用/维修；页头显示起止日期与 API `meta.as_of` 采样时间；空间、7/30 天、历史整月/自定义日期、趋势指标与下钻上下文同步 URL 并在切换空间/区间时重置失效下钻。
- **统一图表与请求基础**：新增 `frontend/src/api/statistics.ts`、纯逻辑模块（日期/范围/格式/响应校验/热力分档/请求状态）、`frontend/src/stores/statistics.ts` 或同职责 composable 与 `frontend/src/components/statistics/` 图表/日历/热力/排行/未预约组件；沿用现有 Vue 3、vue-router、`apiRequest`、`createLatestGate`、`StatePanel`、`AppDialog`、`CampusHero`、`BrandMark`、`AppHeader`、`BottomNav`、`AdminLayout` 与 tokens。
- **明确排除**：不改后端接口/字段/错误码、M7.1 四视图、表/索引/触发器、数据库脚本；不新增 ECharts 或其他依赖、不安装包、不改锁文件；不实现 CSV、预测、学生排名、历史容量还原或任何写入；不把原型演练栏、固定数字、假图表、模拟成功或原型截图带入生产与证据。

## 实施方案

影响范围限于前端路由、布局导航、统计 API 客户端与状态、统计页面/图表组件、纯逻辑与浏览器测试、`frontend/package.json` 测试脚本清单及设计/README/任务材料；兼容现有 M5 学生端与 M6 管理端路由、权限、组件、28 套件 134 项前端测试与 130 项后端测试，不修改后端、SQL、数据库、Harness、Hooks 或依赖。

### 页面信息架构、视觉层级与 M5/M6 统一

- 学生端路由 `/statistics` 使用 `StudentLayout`（AppHeader + 底部导航 + 安全区）并新增“学习足迹”导航项；Hero 复用 `CampusHero` 松绿 #E4ECDD 背景、宋体标题、Georgia/等宽大数字与原创校园插画；正文 #19382E、背景 #F6F7F2、品牌 #126349、选中/强调 #B55834；卡片白底、细边框 #E0E6DF、16–21px 圆角、8px 节奏、影子与字体完全沿用 `tokens.css`。版式遵循参考 `student.png`/`student-mobile.png`/`student-small.png`：Hero 摘要与日历 2:1 主区、右栏选中日明细与常去空间；窄屏改上下布局，选日后可自然滚到明细并保留底部导航安全区。
- 管理端路由 `/admin/statistics` 挂在 `AdminLayout` 下，侧栏“预约管理”后新增“运营分析”（图标复用 stats 曲线图形），标题/面包屑为 运营分析；延续 220px 侧栏、1270px 内容宽度、桌面 4 卡/2:1 趋势排行/全宽热力图与移动抽屉、卡片两列、页边 14–16px 及参考 `admin.png`/`admin-mobile.png`/`heatmap.png`/`a16.png`/`heatmap-a16.png` 的构图和留白；不得退化为通用后台密集表格或默认蓝灰图表。
- 重新使用现有 `BrandMark`、`AppHeader`、`BottomNav`、`AdminLayout`、`CampusHero`、`AppIcon`、`StatePanel`、`AppDialog`、`RoomScene`、`timeQuery`、`adminFormat` 与 CSS 变量；只对 `AppHeader.vue`、`BottomNav.vue`、`AdminLayout.vue`、`router/index.ts`、`lib/sessionGuard.ts` 做必要导航/路由/重定向白名单扩展（`/statistics` 及 `from/to/day` 查询键），不复制第二套布局。
- 页面状态语义明确区分：加载使用 `StatePanel` 骨架/状态提示；空数据保留零卡、零柱、零分钟点、全零热力格；零分母比率显示“暂无数据”，分子 0 且分母正显示 0%，加载失败显示错误与重试，不把失败/未知伪装成 0。

### 图表实现方案与依赖选择

不新增前端依赖，使用现有 Vue 3 模板、CSS Grid/Flex 与内联 SVG 实现三类可视化；不引入 ECharts/Chart.js/图标包/CDN。原因是三类图形边界明确（柱状趋势、7×24 热力格、月历网格），需要与现有松绿/陶土 tokens、移动端热力图首列固定与内部横滚、键盘/读屏文本摘要和零值分档精确配合；新增图表库会增加依赖审批、包体/样式覆盖与可访问性适配成本，违反 M7 交接 `Contract.md` 的“不新增前端依赖”。若后续确需图表库须另行授权并补充依赖/体积/无障碍评估。

- `TrendBarChart.vue`：SVG/HTML 柱图以 7–31 个日期为横轴、按所选指标取原始日值，纵轴刻度自适应且零数据可读；选中日陶土色并展示同日精确摘要（预约数、分钟、签到/截止原始数），切换指标保留选中日；每柱提供 aria-label/焦点与键盘操作，另提供同口径文本表格摘要。
- `HeatmapGrid.vue`：7 行 ISO 星期 × 24 列小时 CSS Grid，按当前筛选结果最大值映射 5 档品牌绿（0 单独灰白档），保留原始 `seat_minutes` 文本与图例“少→多”；选择格显示“星期 时段时间范围 座分钟 · 最大值”说明；桌面完整展示，手机容器内部横向滚动且首列固定、页面本身不横滚，默认滚动到教学时段（约 08–22 时）；每格可聚焦/点按，提供表格或点选读数，密集格触控不足 44px 时提供等效大控件/键盘路径。
- `StudyCalendar.vue`：周一开头 7 列月历，前导/末尾空白补位不可点，零分钟为点，未到上海今日日期置灰不可选，按分钟强度分档（0 单列），选中日陶土描边并响应键盘左右/上下移动与 Enter/Space；移动端可提供前后日大按钮与自然滚动定位，不因密集格而不可操作。
- `TopSeatsPanel.vue` 与 `UnusedSeatsDialog.vue`：热门座位按 API 稳定顺序展示 5 行与并列 rank，明确“预约次数 · 前 5 席（按行截断，并列保留）”；未预约清单复用 `AppDialog` 按房间分组、说明含停用/维修且仅表示期间没有非取消预约，Esc/关闭归还焦点。

### 真实 API、时间快照与筛选上下文

- `api/statistics.ts` 仅请求相对路径 `/api/me/statistics`、`/api/admin/dashboard?include_heatmap=true`、`/api/admin/heatmap`（后者供对账/按需），使用现有 `apiRequest`（同源 Cookie/credentials、超时与 401 全局处理）与 AbortSignal；所有管理端页面同屏数据由单个 `dashboard?include_heatmap=true` 请求取得，保证 current/summary/days/top/unused/heatmap 同连接同快照同 T；不在前端拼接两次独立请求的快照，也不另调 heatmap 覆盖 dashboard 热力数据。
- 筛选默认与边界：API 必填 `from/to`，前端在 URL 缺省时计算——学生默认上海本月一日至今天，管理员默认含今天的近 7 天；提供 7 天/30 天快捷与历史整月/自定义 `YYYY-MM-DD`（跨度 1–31、倒序/未来/非法日期由前端阻止请求并提示 422 语义，或规范化到有效范围后同步 URL）。空间列表复用现有管理员房间列表全量分页读取并核对分页完整，选项含“全部空间”与全部可选空间（含停用空间用于历史查询）；未知/已删除空间收到 404 时显示“返回全部空间”，不静默改用其他空间。
- URL 同步：学生 `/statistics?from&to&day`，管理员 `/admin/statistics?from&to&room_id&day`；刷新、前进/后退恢复同一筛选、选中日与空间；非法 URL 参数安全回退默认值并重写规范 URL；`sessionGuard` 允许学生 `/statistics` 及其受控查询键，不放开任意重定向路径。
- 显示时间严格使用 API `meta.from/to/timezone/as_of/room_id` 与已注入 T：页头展示起止日期与 `as_of` 采样时间；当前上座率始终标注“此刻”且不随日期区间回放；课表/日历日期用上海自然日计算，不依赖浏览器本地时区；API 返回的 `+08:00` 时间点按 `adminTime`/受控格式化显示，避免显示字符串比较影响业务判断。
- 请求协调：以账号代次（user id/登录状态）、角色、冻结的筛选参数（from/to/room_id/include_heatmap）与递增请求序号组成请求键，每次筛选冻结参数快照，`createLatestGate`/AbortController 取消旧请求；迟到成功与迟到错误都按序号丢弃，旧响应不得覆盖新筛选；账号切换/登出/401 立即清空两页统计状态、选中日与请求；新筛选加载时隐藏旧结果但保留控件，避免不同角色/筛选/日期复用旧数字。
- 响应守卫：前端在应用数据前校验日期完整覆盖且无重复/有序、168 个唯一合法 weekday/hour 与非负整数分钟、occupied<=capacity、signed<=eligible、summary 与 days 合计一致、学生 sessions 与逐日/累计一致、零分母比率为 null、比率与原始计数自洽；`include_heatmap=true` 但缺少 heatmap 或其他内部不一致时，使用同一冻结参数最多完整重读一次，仍异常则进入错误重试态并保留筛选，不强制修正、不静默补零、不展示部分伪正常数据。后端 500 `STATISTICS_INCONSISTENT` 直接映射为明确错误提示，不重试掩盖为成功。
- 异常与权限：第一次 401 沿用全局会话失效跳转登录；403 显示无权限且不提供自动重试循环；404 未知空间提供返回全部；422 显示参数/范围提示；网络超时/断网显示错误与“重新加载”，重试复用同一筛选并重新发请求；加载失败、空数据、零分母和正常 0 值在 DOM 与文案上可区分。

### 独立验证、A16 三方对账与五视口视觉流程

- **先写失败测试**：先新增前端纯逻辑/API/状态测试并在实现前确认失败，覆盖日期默认/月历布局与未来日、URL 解析/规范化、百分比与分钟格式化、零分母/空值、热力分档（max 变化与 0 单独档）、168 格校验、响应一致性守卫、旧响应/旧错误丢弃、账号切换隔离、403/404/422/401 分流、最多一次完整重读与状态复位。
- **A16 三方独立对账**：在授权 `127.0.0.1:5432/quietseat_test` 用唯一标记临时空间/座位/学生/周计划/预约构造 A16 夹具与受控服务时钟 `2026-12-30T15:30:00+08:00`；分别保存 `database/examples/statistics.sql` 输出（Q1/Q2/Q3/Q4/Q5/Q6/Q7）、真实回环 API JSON（dashboard?include_heatmap=true、个人统计）与真实页面 DOM/截图，使用同一夹具映射与 7 天范围逐项核对 50%/0.5、66.7%/2/3、3 次、90 分钟、热门 A1=2/A02=1、热力 09/10/11/14/15 点 30/60/60/60/60 与其余 163 格 0/总计 270、S1 学习 1 天/1 场/90 分钟、S2 无完成且展示零值；期望由独立手算与基础明细给出，不依赖被测视图/接口/UI 自证，也不把两个共享错误实现的一致当正确性证明。页面展示的 66.7% 为一位小数，原始分子分母同时可核对；明确 SQL/API 已有基线与本轮三方的证据边界。
- **零数据与故障分层**：真实数据库空夹具/空范围验证零值、零分母“暂无数据”；受控 API/fetch 替身注入网络失败、超时、按序迟到成功/失败、缺 heatmap、非法响应、403/404/401/500，验证重试恢复与旧响应隔离；受控注入明确标为测试替身，不描述为真实数据库故障。
- **G08 正式证据**：`static`、`build`、`regression` 由 `task.py run` 自动采集（regression 含既有后端 130、前端 134+新增测试、类型检查与生产构建）；人工 `db`/`api`/`ui` 日志与截图先存本轮原始缓存再经 `task.py collect` 导入 `manual/`，禁止人工改写自动 `manifest.json`；每次变更源码后重开轮次，保留失败轮。
- **五视口真实浏览器流程**：采用与 M6.3 相同的两轮视觉流程——第一轮对照 `QuietSeat-M7.html` 与 8 张参考图自查构图、层级、字号、长文本、弹窗、热力滚动与移动端遮挡并限定迭代；冻结最终源码后第二轮采集正式证据。视口覆盖 1440×900、1024×768、768×1024、390×844、320×568，双端核心路径检查页面无横向溢出（热力图控件内部允许横滚且首列固定）、文字/插画矩形不重叠、长空间名与四位数换行、关键控件不小于 44px 或等效大控件、键盘焦点/激活/弹窗焦点归还、控制台与页面错误 0；保存真实 PNG/JPEG 及实际尺寸/DPR/scrollWidth/控件矩形/命中依据，原型或修改前截图不作最终证据。
- **清理与一致性**：夹具仅限 `quietseat_test` 唯一标记与精确归属清理，保留另一会话合法记录；清理前后用 `database/tests/views_digest.sql` 核对九表与对象稳定摘要，保持 M7.1 四视图与演示数据不变；不新增表/索引/DDL、不执行全库过期扫描、不持久化凭据；截图/日志脱敏，禁止 Cookie/令牌/密码。

## 验收标准

成功条件为：`/statistics` 与 `/admin/statistics` 在真实认证、真实 API 与完整 M5/M6 设计体系下可用，学生日历/汇总/明细/常去空间及管理指标卡/趋势/热力/热门/未预约全部由真实响应驱动；筛选、URL、时间快照、旧响应隔离与异常状态可靠；A16 SQL/API/UI 三方独立对账一致且五视口视觉与交互通过；既有 130 后端与 134 前端测试保留，新增前端测试、静态、类型检查、构建、完整回归与人工证据均通过，无未经授权依赖或后端/SQL 改动。具体判据见 AC01 至 AC10。

## 风险与应对措施

- **设计还原与退化为普通后台**：严格以参考图与原型为视觉基线，复用现有 tokens/字体/插画/卡片层级；首轮对照迭代覆盖双端桌面/手机/短屏，避免默认表格/蓝灰图表；图表使用自绘 SVG/CSS 保持品牌风格。
- **跨请求/旧响应串数据**：账号代次 + 冻结筛选 + 请求序号 + AbortController，迟到成功与错误都丢弃；切换账号/筛选隐藏旧数据并清状态；dashboard 同屏只用一个 include_heatmap=true 请求，独立 heatmap 不用于拼接同屏。
- **零值语义与显示舍入**：区分零数据、零分母 `null`、失败与加载；仅显示层比例保留至多一位小数，原始分子分母与 90 分钟/270 座分钟可核对；不在前端计算/修改后端统计口径或补假零。
- **响应异常与非阻塞后端事项**：前端一致性守卫覆盖结构/日期/热力/汇总/明细；`include_heatmap=true` 缺 heatmap（M7.2 已知非阻塞事项）按不一致错误处理，重读最多一次后报错；若协议问题需改后端，先停下报告，不擅自扩围。
- **移动端密集控件与长文本**：热力图内部横滚且首列固定、默认定位教学时段；日历/排行/弹窗提供键盘与大触控替代；320/390 检查长空间名、四位数、弹窗滚动与焦点归还，避免横向溢出和遮挡。
- **范围与依赖蔓延**：不新增图表库/依赖或锁文件变化，不改后端/SQL/视图/表/索引/触发器、Harness、Hooks 或历史证据；不实现 M7 范围外功能；视觉/性能判断基于真实证据，不以原型截图、固定数字或测试数量替代业务正确性。

## 待决策事项

请批准 M7.3 计划，并授权实施仅限前端源码/前端测试/`frontend/package.json` 测试脚本/相关文档与任务材料，以及 `127.0.0.1:5432/quietseat_test` 范围内既有统计 SQL/API 的只读验证、A16 唯一标记临时夹具与精确清理、临时回环 uvicorn/Vite 与 ego-browser 五视口真实联调。确认以下决策：1）不新增前端依赖，使用现有 Vue + CSS Grid/SVG 自绘图表，不引入 ECharts 等库；2）不改后端/SQL/数据库及 M7.2 非阻塞事项，前端对缺失 heatmap/不一致响应显式报错重试；3）既有 130 后端与 134 前端测试保留并新增前端测试，允许仅更新 `package.json` test 文件清单；4）不修改 Harness/Hooks/历史证据、不提交推送、不进入后续 M8。若需新增依赖或修复后端协议，应另行确认。

---

## 基线与依赖

分支 `feat/m7.3-statistics-ui` 由已同步 `develop` 的 `06b0f4071eae49801e2d38f60dee84227ed1d96d` 经 `task.py create` 创建；M7.1/M7.2 均已验收、推送、集成、发布并归档，当前无其他活动任务。M7.2 实际交付统计 API、只读 SQL 与 12 项统计测试；前端现有依赖 Vue 3.5.43、vue-router 4.6.5、Vite 7.3.6、TypeScript 5.9.3，28 套件 134 项测试，后端 130 passed；M7 设计交接包基于 `6c97b55`，经 M7.1/M7.2 后当前视图/API 已具备，原型仍为离线合成数据。依据：M7 交接包 `QuietSeat-M7.html`/`Visual.md`/`Contract.md`/`Acceptance.md`/`A16.json`/全部 8 张参考截图、M7.2 API/测试、现有 `frontend/src` 路由/布局/组件/tokens/请求一致性工具、`docs/requirements.md`、`docs/acceptance.md` A16 与 U01/U02、`docs/risk-guidance.md`；技能路由沿用 writing-plans、brainstorming（如需设计取舍）、tdd/test-driven-development、ego-browser、code-review。

## 文件与权限

本轮仅填写 `docs/tasks/active/M7.3/plan.md` 并运行计划校验/摘要，停在 PLAN_REVIEW；不修改业务源码、前端、数据库、测试、依赖或 Harness/Hooks，不连接数据库、不启动服务、不安装依赖、不提交推送。获批实施后允许新增/修改：`frontend/src/router/index.ts`、`frontend/src/layouts/AdminLayout.vue`、`frontend/src/components/AppHeader.vue`、`frontend/src/components/BottomNav.vue`、`frontend/src/lib/sessionGuard.ts`、`frontend/src/api/statistics.ts`（新增）、`frontend/src/lib/statistics*.ts`（新增纯逻辑）、`frontend/src/stores/statistics.ts` 或等价 composable（新增）、`frontend/src/components/statistics/`（新增图表/日历/热力/排行/未读弹窗组件）、`frontend/src/views/student/StudyStatistics.vue`（新增）、`frontend/src/views/admin/AdminStatistics.vue`（新增）、`frontend/src/styles/components.css` 与 `frontend/src/styles/admin.css` 或新增统计样式、`frontend/tests/statistics*.test.ts`（新增）、`frontend/package.json`（仅 test 脚本显式加入新测试文件，不新增依赖或改锁文件）、`docs/design.md`、`README.md` 与本任务材料/证据；不修改 `backend/**`、`database/**`、`scripts/**`、`AGENTS.md`、`docs/harness.md`、`docs/tasks/archive/**`、`docs/evidence/**`、`config/**`、`package-lock.json`、Git 配置或 Hooks。实施阶段数据库操作严格限定 `127.0.0.1:5432/quietseat_test`：只读统计 SQL/API 验证、A16 唯一标记临时夹具与精确清理、`views_digest.sql` 稳定摘要核对；临时回环 uvicorn/Vite 与 ego-browser 仅用于真实联调并在结束后停止；不得新建/重建/删除数据库、修改演示数据、清库、`TRUNCATE`、重置序列、全库过期扫描、访问其他数据库、修改系统时间、执行未批准 DDL、持久化凭据或将凭据/令牌/会话写入日志/截图/证据。

## 顺序步骤

1. 复核 M7 交接包、全部截图/原型走查、M7.2 API/测试与 M5/M6 路由/tokens/组件/请求工具，冻结页面信息架构、默认日期/URL 状态、图表方案与依赖决策。
2. 先编写前端纯逻辑与 API 客户端失败测试：日期默认/月历/未来日、URL 规范化、比例/分钟格式化、零分母/空值、热力分档与 168 格校验、响应一致性、迟到响应/账号切换与重试重读。
3. 暂不实现 UI 与依赖，确认新增测试在现有代码上失败可复现，记录基准失败输出与预期用例清单。
4. 实现 `frontend/src/api/statistics.ts`、统计纯逻辑模块与请求状态 composable/store：相对 `/api`、dashboard 同请求 `include_heatmap=true`、冻结筛选、账号代次/序号/AbortController 与响应守卫。
5. 扩展路由/导航/签名守卫：新增学生 `/statistics` 与管理端 `/admin/statistics`、学习足迹/运营分析导航项、URL 参数白名单与标题，保持既有路由与 134 项前端行为兼容。
6. 实现学生学习足迹页面与日历/明细/常去空间组件：复用 StudentLayout、AppHeader、BottomNav、CampusHero、StatePanel，覆盖月份切换、初始选日、零分钟点、未来日置灰与键盘交互。
7. 实现管理端运营分析页面与指标卡、SVG 趋势图、CSS Grid 热力图、热门与未预约弹窗：接入空间/7–30 天/历史整月筛选、指标切换、选中日/选中格、`meta.as_of` 展示与移动端热力内滚首列固定。
8. 完成筛选/错误/权限/重试恢复：401 会话过期、403 禁止重试、404 未知空间返回全部、422 参数提示、加载/空数据/零分母/失败可区分、旧响应与旧错误不覆盖新结果、不一致响应最多一次完整重读。
9. 第一轮视觉自查并限定迭代：使用 ego-browser 对照原型与 8 张参考图检查双端五视口构图、层级、长文本、热力滚动手感、弹窗焦点与遮挡；修正后冻结源码，更新 `frontend/package.json` test 清单与设计/README 文档。
10. 准备并记录 A16 三方可复现夹具、SQL/API/UI 对账映射、五视口截图清单与 G09 反例覆盖，复核差异范围、无新增依赖/敏感信息后等待统一验证轮次采集证据。

## 验收矩阵

| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 新增 `/statistics` 与 `/admin/statistics` 路由、学习足迹/运营分析导航与标题，学生 `/statistics` 重定向白名单与受控查询键生效；刷新/前进/后退恢复 from/to/room_id/day 筛选；既有学生/管理路由、权限与返回行为无回归 | static、regression、ui、人工复核 |
| AC02 | 学生端学习足迹基于真实 `/api/me/statistics`：本月累计分钟/学习日/完成场次/日均（floor）、周一开头日历（空白不可点/零分钟点/未来置灰/选中描边）、按日完成明细含空间座号计划区间与分钟、常去空间按完整 sessions 分钟降序与 room_id 稳定排序；月份前后切换与初始选日规则正确，未来月禁用 | api、ui、regression、人工复核 |
| AC03 | 管理端运营分析基于真实 `/api/admin/dashboard?include_heatmap=true`：当前上座率仅此刻且日期切换不回放、区间三维指标卡显示原始分子分母与正确百分比、趋势三指标切换保留选中日并显示精确同日摘要、热门座位并列 dense_rank 与前 5 行截断说明、168 格热力按最大值五档且 0 单独档与座分钟读数、未预约弹窗按房间分组并注明含停用/维修，空间/7–30 天/历史月筛选与 URL 同步 | api、ui、db、regression、人工复核 |
| AC04 | A16 固定夹具 SQL 示例、真实 API JSON 与真实浏览器 DOM/截图三方独立对账一致：50%/0.5、66.7%/2/3（原始 2/3 可核对）、3 次、90 分钟、热门 A01=2/A02=1、7 天补零、热力 09/10/11/14/15 点 30/60/60/60/60 与其余 163 格 0/合计 270、S1 1 天/1 场/90 分钟、S2 零完成；期望独立手算/基础明细，不以共享错误实现自证，区分 SQL/API 已有基线与 UI 三方证据 | db、api、ui、人工复核 |
| AC05 | 筛选请求冻结快照含账号代次/角色/空间/日期/序号，AbortController 丢弃迟到成功和错误，账号切换/登出清空状态；同屏只用 dashboard include_heatmap=true 不拼接独立热力请求；前端结构/日期/热力/汇总/明细/零分母守卫生效，缺 heatmap 或内部不一致最多完整重读一次后显式报错，不修正/补零/伪正常 | ui、api、regression、人工复核 |
| AC06 | 零数据、零分母（null 显示“暂无数据”）、分子 0 正分母显示 0%、加载/空态/失败重试、401 会话过期、403 禁止重试、404 未知空间返回全部、422 参数提示可区分且不混用旧数字；网络失败与恢复经真实页面/受控替身分别验证，受控故障不冒充真实数据库故障 | ui、api、regression、人工复核 |
| AC07 | 复用现有松绿/暖白/陶土 tokens、宋体标题、Georgia/等宽数字、BrandMark/AppHeader/BottomNav/AdminLayout/CampusHero/StatePanel/AppDialog 与 8px 体系；自绘 SVG/CSS 图表达到参考图构图与视觉完成度，不退化普通后台表格/默认图表，不新增依赖/锁文件变化 | static、build、ui、人工复核 |
| AC08 | 五视口 1440×900、1024×768、768×1024、390×844、320×568 真实浏览器证据：双端页面无横向溢出（仅热力容器内部横滚且首列固定并默认定位教学时段）、长名称/四位数换行、触控等效大控件、键盘焦点/选择/弹窗归还与低动态偏好，控制台/页面错误 0；记录 PNG/JPEG 实际尺寸、DPR、scrollWidth、矩形与命中，原型/修改前截图不作最终证据 | ui、build、人工复核 |
| AC09 | 既有 134 项前端与 130 项后端测试全部保留通过；新增前端测试由 `npm run test` 与 Harness regression 实际执行并核对套件/通过/失败/跳过数；类型检查、生产构建、静态检查与完整回归通过，无新增依赖或锁文件变化 | build、regression、static、人工复核 |
| AC10 | 真实夹具仅在授权 `quietseat_test` 使用唯一标记与精确归属清理并保留另一会话记录，`views_digest.sql` 清理前后稳定摘要一致、演示数据/四正式视图/触发器不变；未改后端/SQL/数据库/Harness/Hooks/历史证据，M7.3 不新增 Q7 或修改既有接口契约；M7.2 非阻塞事项仅由前端显式处理 | db、api、static、regression、人工复核 |

## 停止条件

本任务必测项为 api、build、db、regression、static、ui。本轮只填写计划并运行 `python scripts/task.py plan M7.3` 与 `python scripts/task.py summary M7.3`，随后停在 PLAN_REVIEW 等待 Codex 独立设计复核与用户批准；未获明确批准前不得 start、实施、修改前端/后端/数据库、安装依赖、连接数据库、启动服务、提交或推送，不进入 M8。获批后按批准顺序逐项执行，先验证失败测试再最小实现；testing 开轮后由 run 采集 static/build/regression，数据库、API 与真实 UI 日志/截图先存原始目录再经 collect 导入 manual/，禁止覆盖自动清单；之后按 preflight → verify → review 保存分轮证据并停在 ACCEPTANCE 等待独立复核，不得自行 accept、commit、push、merge 或进入下一项。若出现 A16 SQL/API/UI 不一致、旧响应覆盖、假数据/固定数字/原型控件进入实现、依赖或后端契约需变更、视觉明显退化、五视口溢出/遮挡、夹具清理越界、数据库/历史证据污染或真实浏览器证据不可复现，立即保留现场并 fail 或 block，不放宽断言、不用原型或模拟响应冒充实测，不自行扩大授权或范围。
