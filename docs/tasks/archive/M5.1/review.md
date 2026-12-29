# 代码审查

## 范围与结论
- 变更限于 frontend/README/docs/design.md/本项任务材料：新增 api、components、composables、layouts、lib、router、stores、styles、views 与 tests，修改 App.vue、main.ts、index.html、package.json、package-lock.json、docs/design.md、README.md；未改后端、数据库、scripts、Harness 与历史证据。
- 职责分层清晰：api/client.ts 统一请求、超时、错误解析与 401 通知；api/auth.ts 与 api/rooms.ts 仅封装接口；stores/auth.ts 管理会话状态与曾登录标记；lib/timeQuery.ts、dataFlow.ts、sessionGuard.ts、illustrations.ts 为无副作用纯逻辑与插画生成；router/index.ts 负责守卫与角色分流；views 与 components 仅负责呈现和交互，未堆入 App.vue，无巨型组件。
- 风险等级：低到中。主要风险是视觉回归与真实数据长度适配、会话过期边界及默认晚间时段，均已通过双视口截图、交互记录与纯逻辑测试覆盖；未发现阻塞交付的缺陷。

## 逐项人工复核
- AC01：检查 tokens.css、base.css、components.css、11 个组件与插图生成函数，品牌统一为 QuietSeat 静座并从原型提取 SVG；全局搜索确认产品源码无演示口令、固定用户、模拟数据、虚假统计或冲突开关；未开放入口未渲染。
- AC02：核对 package.json 与 package-lock.json 差异，仅新增直接依赖 vue-router@4.6.5 与必要传递依赖 @vue/devtools-api 6.6.4，无其他新增或升级；未使用全局安装。
- AC03：逐张核对六张核心截图与关键状态截图；浏览器指标确认两视口无水平溢出、手机底部导航不遮挡内容、触控高度不小于 44px、键盘焦点环可见；对比文字与背景对比度后调整辅助文字色满足 4.5:1；原型差异与原因已在报告逐页列明。
- AC04：核对 browser-flow.txt 中登录错误、匿名访问不误报过期、登录回跳白名单、管理员与学生分流、加载/空结果/错误重试、快速切换最终一致、运行时与刷新会话过期记录；核对 authFlow.test.ts、redirect.test.ts 与 requestGate.test.ts 断言覆盖。
- AC05：核对 m51-api.txt 中认证与房间接口状态码、Cookie 仅输出会话名与属性摘要、时间与设施参数对账、分页覆盖、会话清理与最终基线；页面余座与接口及 availability 一致记录见 browser-flow.txt。
- AC06：核对 static、build、regression 日志与交付预检结果；确认完整回归 76 passed、测试后与清理后 9 表关键计数、角色、受限人数、维修座位、BOOKED 与 sessions 均回到基线，序列未重置；变更文件均在计划允许范围。
- AC07：核对 frontend/tests 下 7 个用例文件与 logs/frontend-logic.txt 中 tests 30、pass 30、fail 0、exit=0；覆盖上海时区跨日、日期时段与查询参数、余座空值与零、分页完整性、旧请求丢弃、返回地址白名单以及匿名首次访问与真实会话过期区分；该项未接入 Harness 且本轮未修改 Harness。

## 剩余风险与未覆盖
- 截图中的“林同学/陈管理员”来自已清理的临时测试账号，用于贴近原型可读性；产品代码不含固定用户，真实登录显示服务端 real_name。
- 本机浏览器扩展浮层在截图时通过临时样式隐藏，未改变应用界面；系统字体渲染存在平台差异。
- 未编写 Vue 组件级单测；交互与响应式通过 ego-browser 真实运行验证，纯逻辑通过 Node 测试覆盖，未覆盖浏览器历史前进后退的独立历史栈证据。
- 选座、预约写入、我的预约、学习统计与管理端有意排除，未留下可点击的假入口。
