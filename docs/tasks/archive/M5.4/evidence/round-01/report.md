# 本轮验收

## 环境与变更
分支 feat/m5.4-e2e-polish（基线 e1fdb6f），按批准的 M5.4 计划与补充约束完成学生端端到端验收、五视口体验检查与材料整理。代码变更仅限 frontend/src/styles/components.css 的三条窄屏/短视口规则：max-width:360px 下时间查询栏换行、首页首屏内边距与插画宽度调整，以及 max-width:820px 且 max-height:700px 下地图确认区由吸附改为自然文档流；同步 docs/design.md、README.md、docs/README.md，并新增 docs/m5-acceptance.md（M5 阶段验收矩阵、端到端与并发证据、代表性截图索引、原型偏差与 5 分钟演示路线），以及本任务材料。未修改业务逻辑、请求协调器、Store、分页、状态机制、后端、数据库结构、scripts、Harness、依赖、package-lock.json、Git 配置或历史封存证据；未修改 M5.1–M5.3 历史截图或轮次。

验证使用 127.0.0.1:5432/quietseat_test、回环测试档案 uvicorn 127.0.0.1:8000 与绑定 127.0.0.1:5173 的 Vite（另用 localhost:5173 作为第二隔离来源）；唯一标记 m54x 的临时账号、会话、长名称房间 1109、周计划、座位与预约全部清理，9 表恢复基线。受控时钟、测试浏览器冻结时间、双身份同步屏障、慢响应/失败注入仅存在于临时脚本与浏览器新文档注入，结束后脚本删除，未进入产品；未修改系统时间；测试凭据仅运行时环境变量传入，不落盘或进入日志/截图。

## 实测结果
- 完整业务流程：1440×900 学生甲登录→首页→探索筛选/搜索长房间名→地图（3 座可选、A21 不符筛选、A22 维修）→确认弹窗→创建 201 id=21973→首页下一场→当前/详情→13:50 签到→14:15 学习中 15 分钟→15:00 提前结束学习 1 小时→历史→再次选座失效提示（无自动创建）；多条当前与历史记录下取消返回无副作用、确认后入库并进入历史。390×844 学生丙完整移动流程创建 21980、15:50 签到、16:05 学习中 5 分钟、17:00 提前结束学习 1 小时、创建并取消 21981，历史 2 条，无横向溢出。
- 真实双隔离浏览器身份并发（AC02/A13）：学生甲在 `127.0.0.1:5173`、学生乙在 `localhost:5173` 分别通过真实登录页登录不同临时学生账号，Cookie 按主机隔离且 `document.cookie` 为空；双方提交前均显示 3 座可选、电源筛选开启、A20 可选。测试页面 fetch 屏障确认两侧同时到达提交请求点后同时释放真实 POST：甲收到 409 SEAT_TIME_CONFLICT，页面保留 2026-12-30、19:30–20:30、power=1 与提示“座位刚被预约，已为你保留日期、时段与筛选。请重新选座。”，A20 当前不可选、计数 2、选择清除、确认禁用；乙收到 201 并跳转当前预约 id=21977。甲完整刷新后手动重选 A19 成功 201 id=21979。SQL 核对该座位该时段 BOOKED/CHECKED_IN 有效记录仅 1 条（21977），无重复或越权信息；并发脚本仅作补充，不是顺序请求。
- 关键回归与异常：101 项前端测试（round-02 原有 89 项 + M5.3 新增 12 项，旧测试未删除）与 76 项后端回归通过；真实浏览器验证加载骨架、空历史、受控断网读取失败与重试恢复、1.5s 慢旧响应不覆盖新时间查询结果、会话过期 401 跳转登录且不重放、前进/后退、刷新、详情与房间深链、键盘方向选座/Enter/Space、Esc 关闭确认弹窗并归还焦点；M5.2 跨接口一致性与 M5.3 分页/回执/待核对/存储失败反例保持通过。
- 五视口与问题修复：1440×900 与 390×844 完成完整业务流程及关键异常；1024×768、768×1024、320×568 检查布局、滚动、遮挡、触控与导航。发现并修复三处 P2：320 时间查询栏下拉截断（日期独占一行、起止并排，44px 高，文本完整）；320 首页 Hero 文案与插画重叠（调整内边距/插画尺寸，实测 muted bottom=194、art top=200 无重叠）；320×568 地图吸附确认栏遮挡 A18 并拦截点击（短视口改自然流式，aside y694–779、position=static，A18 可点击并打开弹窗，滚动到底确认区 bottom=472、导航 top=508 间距 36px，图例/缩放可达）。桌面与 390 普通选座、409 冲突设计保持不变。
- 截图与尺寸：37 张最终截图在采集前均设置视口并记录 innerWidth/innerHeight/devicePixelRatio/scrollWidth，采集后读取 PNG IHDR：16 张 1440×900、11 张 390×844、2 张 1024×768、3 张 768×1024、5 张 320×568，全部与声明一致；未缩放或修改历史截图。

## UI 联调
- 1440×900：home-desktop、explore-filtered-desktop、map-filtered-desktop、confirm-dialog-desktop、current-desktop、current-multiple-desktop、home-next-desktop、detail-desktop、checked-in-desktop、studying-desktop、history-desktop、reselect-expired-desktop、concurrency-winner-B-desktop、concurrency-loser-A-desktop、concurrency-loser-reselected-desktop、slow-old-response-desktop。
- 390×844：map-mobile、map-selected-mobile、confirm-dialog-mobile、current-mobile、checked-in-mobile、studying-mobile、history-mobile、loading-mobile、error-retry-mobile、empty-state-mobile、session-expired-mobile。
- 1024×768：map-1024x768、history-1024x768；768×1024：map-768x1024、history-768x1024、login-768x1024；320×568：home-320x568、map-320x568、confirm-dialog-320x568、history-320x568、login-320x568。
- 与高保真原型差异及理由已写入 docs/m5-acceptance.md：移除演练栏/时钟推进/异常情境/预选/演示身份/固定日期/示例历史；使用真实数据与真实服务裁决；桌面保留 M5.3 已认可横向票卡、主题插画与独立时间线；手机 390 保持紧凑布局，320 短屏确认区自然流式、查询栏换行与 Hero 间距为可用性修正；管理端与统计不在 M5 范围。

## 回归与风险
static PASS（exit=0, 208ms）；build PASS（vue-tsc 与 Vite，exit=0, 5537ms）；regression PASS（工程检查、backend pytest 76 passed in 128.77s、前端类型检查与构建，exit=0, 134144ms）；frontend 20 套件 101 项全通过。清理 m54x 夹具后 9 表计数 users=302（学生 300、管理员 2、受限 60）、rooms=5、seats=216（维修 4）、schedules=35、closures=0、reservations=10000（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、violations=800、audit_logs=0、sessions=0，与基线一致；序列未重置、演示数据未改；临时脚本、截图缓存、临时会话与回环服务已清理/停止。风险与局限：320×568 短视口确认区不吸附在底部导航上方，需要页面滚动到地图面板之后查看（换取座位点击与缩放控件不被遮挡）；慢请求/断网/回执丢失为本地受控注入，不等同真实外网故障；会话过期使用删除临时会话验证；真实浏览器仅覆盖 Chromium/ego lite 内核；管理端与统计后续任务未验证；最终视觉与技术结论由 Codex 独立复核并由用户验收。

## 用户复验
可查看本轮 37 张真实截图、logs/m54-browser-flow.txt、logs/m54-api-flow.txt、logs/m54-png-dimensions.txt、logs/frontend-logic.txt、logs/static.txt、logs/build.txt、logs/regression.txt，以及 docs/m5-acceptance.md 中的 M5 验收矩阵、截图索引与 5 分钟演示路线。临时提供 TEST_DATABASE_URL 与 PGPASSWORD 后可复跑 backend pytest；前端可执行 npm.cmd --cache .cache/npm --prefix frontend run test 与 build。临时 m54x 夹具已清理，quietseat_test 已恢复基线，临时脚本与回环服务已关闭。
