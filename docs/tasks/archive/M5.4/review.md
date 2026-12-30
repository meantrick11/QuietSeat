# 代码审查

## 范围与结论
- M5.4 代码改动仅 frontend/src/styles/components.css 的三条响应式/窄屏规则，配合 docs/design.md、README.md、docs/README.md 与新增 docs/m5-acceptance.md；未新增业务模块、依赖、接口、数据库结构或状态逻辑，未修改协调器/Store/分页/业务状态、后端、Harness 或历史证据。
- 真实浏览器端到端流程、双隔离身份并发、关键回归、异常状态与五视口均实测；发现 3 处影响窄屏体验的 P2 问题并完成限定修复与截图复验；无 P1 业务/数据缺陷。前端 101 项、后端 76 项、构建、静态与证据预检全部通过；等待 Codex 独立复核与用户验收。

## 逐项人工复核
- AC01：核对 1440×900 学生甲完整闭环（创建 21973、签到 13:50、14:15 学习、15:00 提前结束 60 分钟、当前/历史/详情/首页下一场/再次选座失效提示）与 390×844 学生丙完整移动闭环（21980 完成 60 分钟、21981 取消、历史双记录）；取消弹窗返回无副作用、确认后入库；截图与真实数据库状态一致（见 logs/m54-browser-flow.txt、logs/m54-api-flow.txt、current-ticket/current-desktop/history 系列截图）。
- AC02：核对两个真实隔离浏览器身份（127.0.0.1 与 localhost 分别登录 user 2284/2285）提交前 3 座可选与 A20 可选；同步屏障释放后真实响应为 409 SEAT_TIME_CONFLICT / 201；失败方保留日期 2026-12-30、时段 19:30–20:30、power=1、清除选择、A20 不可选、计数 2、确认禁用，完整刷新后手选 A19 成功 201；SQL 核对同座同段有效记录仅 1 条；并发脚本仅补充（见 logs/m54-browser-flow.txt、logs/m54-api-flow.txt、concurrency-*.png）。
- AC03：既有 M5.2/M5.3 关键反例随 101 项前端测试与 76 项后端回归继续通过；真实浏览器复核慢旧响应不覆盖新查询（1.5s 延迟且旧响应错误质量仍保持 4 座可选与 21:00）、受控断网错误重试恢复、会话过期不重放、存储失败/回执/分页逻辑未改动且测试全绿（见 logs/frontend-logic.txt、logs/m54-browser-flow.txt、logs/regression.txt、slow-old-response-desktop.png）。
- AC04：真实页面验证加载骨架、真实空历史、断网错误与重试、慢请求乱序、删除临时会话后 401 跳转登录显示会话过期、浏览器 history.back/forward、刷新、详情/房间深链、键盘方向选座/Enter/Space、确认弹窗 Esc 关闭与焦点归还；均无未处理异常与横向溢出（见 logs/m54-browser-flow.txt、loading/error/empty/session-expired/reselect/slow 截图）。
- AC05：1440×900 与 390×844 完整流程；1024×768、768×1024、320×568 检查布局/滚动/遮挡/触控/导航：1024 scrollWidth=1009≤1024，768 scrollWidth=768，320 scrollWidth=320；320 修复查询栏换行（日期 271px 独占行、时间 133px 并排、44px 高）、Hero 文案与插画无重叠（bottom194/top200）、短视口地图确认区流式位于面板后（滚动到底 bottom472/导航 top508）；320 历史按钮 130×44、登录按钮高 54、详情按钮高 44；五视口截图全部与声明尺寸一致（见 logs/m54-browser-flow.txt、logs/m54-png-dimensions.txt 与五视口截图）。
- AC06：逐页审视登录、首页、探索、地图、我的预约当前/历史与详情，记录并修复 3 处 P2（窄屏下拉截断、Hero 文本插画重叠、320×568 确认栏遮挡 A18 点击），保持 M5.3 桌面横向票卡/主题插画/独立时间线与 390 紧凑布局；原型偏差与处理写入 docs/m5-acceptance.md；未进行大规模重构（见 logs/m54-browser-flow.txt、docs/m5-acceptance.md）。
- AC07：37 张最终截图均在采集前设置视口并记录 innerWidth/innerHeight/devicePixelRatio/scrollWidth，采集后读取 PNG IHDR 全部一致：16×1440×900、11×390×844、2×1024×768、3×768×1024、5×320×568；未缩放图片、未修改历史截图或伪造尺寸（见 logs/m54-png-dimensions.txt、logs/m54-browser-flow.txt）。
- AC08：docs/m5-acceptance.md 使用实际存在的 A13 与路线图 M5.1–M5.4（无 D5），包含阶段验收矩阵、端到端与并发证据、37 张 M5.4 代表截图与 M5.1–M5.3 归档复用链接、原型偏差、约 5 分钟答辩路线（登录、探索筛选、动态地图、双用户并发、预约签到提前结束、数据库对账、异常备用，逐项注明操作/页面/实际表与约束函数触发器/证据/数据条件/备用），所有 28 个归档相对链接当前有效，M5.4 当前证据采用证据编号+文件名说明避免 active→archive 断链；数据库机制逐项核对 database/02_constraints.sql、05_functions.sql、06_triggers.sql 与 repositories/reservations.py，未虚构机制（见 docs/m5-acceptance.md、static 日志链接检查）。
- AC09：问题按严重程度分类并记录（3 处 P2 已修复并复验，无 P1；视觉/加载/断网/慢请求等轻微观察不改大型设计），仅做限定 CSS/文档修正；已通过机制回归 101+76 无回退（见 round-01 report.md 与 logs/frontend-logic.txt、logs/regression.txt）。
- AC10：前端 20 套件 101 项（round-02 原有 89 项 + 新增 12 项，旧测试未删）通过；后端 76 passed in 128.77s；static/build/regression PASS；package-lock.json 未变化、无新增依赖；无后端/数据库结构/Harness/历史证据改动；清理 m54x 后 9 表与基线一致（users=302、rooms=5、seats=216、schedules=35、reservations=10000、violations=800、sessions=0、audit_logs=0），序列未重置，临时脚本与服务关闭清理（见 logs/static.txt、logs/build.txt、logs/regression.txt、logs/m54-api-flow.txt）。

## 剩余风险与未覆盖
- 320×568 短视口确认区为流式布局，用户需滚动到地图面板后确认（换取座位/图例/缩放控件不被遮挡）；其他超短视口未单独截图，沿用现有滚动与底部导航安全区规则。
- 慢响应、断网、写后回执丢失与分页异常为本地受控注入并明确标注，不等同真实外网服务商故障；会话过期通过删除临时会话验证真实 401 路径。
- 浏览器验证覆盖当前 ego-browser 内核；其他浏览器/设备字体与原生下拉外观可能存在细微差异；管理端与统计功能不属于 M5.4，未验证。
- 最终视觉与技术结论待 Codex 独立复核与用户验收；未执行 accept、commit、push、merge 或进入 M6。
