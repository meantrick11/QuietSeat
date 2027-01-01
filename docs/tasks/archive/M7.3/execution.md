# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 复核 M7 交接包、8 张参考截图与原型走查、M7.2 API/测试及 M5/M6 路由/tokens/组件/请求工具；冻结学生端默认本月 1 日至上海今天、管理员默认近 7 天、URL from/to/room_id/day、自绘 CSS Grid/SVG 零新增依赖与统一统计请求/守卫方案。

- [x] S02 编写 `frontend/tests/statisticsLogic.test.ts` 与 `frontend/tests/statisticsRequest.test.ts`，覆盖日期/月历/闰日/URL 规范化、格式化/零分母/热力分档/等量换格、响应守卫与缺失 heatmap、迟到成功/错误/401、账号切换、403/404/422/500、最多一次完整重读、`suppressUnauthorized` 与重定向白名单。

- [x] S03 在未实现统计模块时运行两项新测试，确认因缺少 `frontend/src/api/statistics.ts` 与 `frontend/src/lib/statistics.ts` 失败（`ERR_MODULE_NOT_FOUND`），建立可复现红基线并保留原始输出于 `.cache/m73_red.txt`。

- [x] S04 实现 `frontend/src/api/statistics.ts`、`frontend/src/lib/statistics.ts`、`frontend/src/lib/statisticsRequest.ts` 与 `frontend/src/stores/statistics.ts`：相对 `/api`、dashboard 固定同请求 `include_heatmap=true`、冻结上下文、账号代次/请求序号/AbortController、`suppressUnauthorized`、仅当前有效 401 触发现有失效、响应结构守卫与最多一次完整重读；新增 21 项测试由红转绿。

- [x] S05 扩展路由/导航/签名守卫：`router/index.ts` 新增 `/statistics` 与 `/admin/statistics`，`AppHeader`/`BottomNav`/`AdminLayout` 新增学习足迹/运营分析入口与标题，`sessionGuard.ts` 仅放开 `/statistics` 与 `from/to/day` 查询键；既有路由与权限行为保持，前端套件增至 35 套件 155 项通过。

- [x] S06 实现 `StudyStatistics.vue`、`StatisticsCalendar.vue` 与明细/常去空间：复用 StudentLayout、AppHeader、BottomNav、CampusHero、StatePanel、AppDialog；实现默认范围、月份切换/未来月禁用、周一月历/零分钟点/未来日置灰/选中描边/方向键、移动端前后日大按钮、选中日完成明细与违约场次读数（S2 `no_show_count=1` 可见）、按完整区间汇总常去空间与 `meta.as_of` 展示。

- [x] S07 实现 `AdminStatistics.vue`、`TrendBarChart.vue`、`HeatmapGrid.vue`、`TopSeatsPanel.vue` 与 `UnusedSeatsDialog.vue`：复用 AdminLayout；四指标卡、趋势三指标切换保留选中日与精确同日读数、热门座位 dense_rank 前 5 席说明、168 格热力五档与 0 档/文本读数、未预约按空间分组并注明含停用维修、7/30 天与自定义日期/空间筛选及 URL 同步，移动端热力内部横滚、首列 sticky、默认定位 08 时并提供 44px 步进按钮与键盘路径。

- [x] S08 完成异常与隔离：真实页面配合受控 fetch 替身验证断网错误与重试恢复、缺 heatmap 最多一次完整重读后显式错误、首次缺 heatmap 重读成功、403 无重试、404 未知空间返回全部、422/本地非法日期提示、当前有效 401 过期跳转、跨账号退出/重登后迟到 401 与迟到成功均丢弃；筛选/空间切换关闭旧未预约弹窗并重置失效选中日/热力格，用户显式点选 0 值热力格保留真实读数。

- [x] S09 第一轮视觉对照与限定迭代：用 ego-browser 在固定时钟 `2026-12-30T15:30:00+08:00` 下对照 `student.png`、`admin.png` 与移动/热力/A16 参考图检查五视口与 A16；据此修复学生详情卡等高、320px Hero 标题换行/插画重叠、热力默认滚动偏移并验证首列固定、长房间名换行、移动端关键控件 ≥44px；`docs/design.md` 与 `README.md` 已同步 M7.3 实现与原型差异，源码冻结。

- [x] S10 完成开发轮 A16 三方可复现夹具与核对：固定时钟 `2026-12-30T15:30:00+08:00`，管理端 `2026-12-24..2026-12-30` 过滤夹具空间、学生端 `2026-12-01..2026-12-30`，独立核对 SQL/API/UI 的 current 1/2=0.5、预约 3、90 分钟、签到 2/3=66.7%、热门 A01=2/A02=1、热力 09/10/11/14/15 时 30/60/60/60/60 共 270 与其余 163 格 0、S1 1 天/1 场/90 分钟、S2 0 场/0 分钟/0 天且 `no_show_count=1`、常去空间整月汇总；夹具精确清理后保留另一会话、`views_digest.sql` 数据/对象摘要与基线一致，并完成干净库后端 130 项回归；正式轮次证据在 round-01 重采并封存。

补充记录：round-01 自动项 static/build/regression 均通过，但正式 UI 证据发现 390/320px 学生端月份切换按钮 40px、日历格 43px、指标说明链接 30px 低于 AC08 触控门槛；按 Harness 执行 fail 保留失败轮，仅调整 `frontend/src/styles/statistics.css` 移动端触控高度为 44px 后 retry，在 round-02 重新通过 backend 130 与 frontend 155 回归并重采全部人工证据；round-01 证据与 round-02 自动清单均保留未改。

限定返工记录（round-03）：按用户原话执行 reject → retry，保留 round-01 与 round-02 全部历史证据；仅修复 P1 房间列表跨账号/生命周期隔离（可选 suppressUnauthorized + 辅助控制器）、P2 学生月度范围规范化与深链/历史导航一致、320px 上座率文案 nowrap，并补充 168 格逐坐标对账与最终源码五视口截图；前端 38 套件 162 项、后端 130 项、static/build/regression 与人工证据全部通过，夹具精确清理且摘要与基线一致，回环服务与临时 PostgreSQL 已停止，停在 ACCEPTANCE 等待复核与验收。
