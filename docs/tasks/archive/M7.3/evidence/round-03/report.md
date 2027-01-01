# 本轮验收（round-03 限定返工）

## 环境与变更

- 任务：M7.3 统计可视化前端限定返工；分支 `feat/m7.3-statistics-ui`；按用户原话执行 `reject → retry`，round-01 失败轮与 round-02 全部历史证据（含报告、自动/人工清单与截图）保持未改，本轮新增 round-03。仅处理 Codex 复核的三项范围：P1 跨账号辅助请求隔离、P2 学生月度统计范围一致性、证据补充（168 格逐坐标对账、两轮截图区分、浏览器前进后退、320px 上座率辅助文案）。未扩大业务范围，未修改后端、SQL、视图、表、触发器、索引、Harness、Hooks、依赖或锁文件；未进入 M8。
- 本轮源码变更仅限：
  - `frontend/src/api/admin.ts`：`fetchAdminRooms`/`fetchAllAdminRooms` 增加可选 `AdminRoomFetchOptions { suppressUnauthorized?: boolean }`（默认 false，M6 既有调用方行为不变），分页内每个页面请求统一携带该选项。
  - `frontend/src/lib/statisticsRequest.ts`：新增 `StatisticsAuxiliaryRequestController<T>`，以账号键、请求序号、AbortController 与 disposed 生命周期隔离辅助请求，返回 `success/unauthorized/error/stale`；仅当前有效 401 调用传入的失效处理。
  - `frontend/src/views/admin/AdminStatistics.vue`：移除 `roomsAbort` 与直接 `fetchAllAdminRooms` 调用，改用辅助控制器与 `fetchAllAdminRooms(signal, { suppressUnauthorized: true })`；账号切换/卸载使旧房间请求失效、清空旧列表并按新账号重新加载；仅当前账号成功/普通错误可更新；筛选/选中日/房间等用户操作改用 `router.push`，规范化与自动补日保持 `replace`；初始挂载保留 URL `day`；上座率辅助文案中“· 此刻”使用 `stat-nowrap` 防止 320px 孤立末字换行。
  - `frontend/src/lib/statistics.ts`：`buildStudentRangeFromQuery` 将学生范围规范化为单个月份——历史月为完整自然月，当前月为上海当月首日至今天；同月或跨月（按结束日期所在月）统一规范化，跨月、部分月份、未来月份与无效/越界 `day` 标记 `hadInvalid` 供页面重写规范 URL；管理端 `buildAdminRangeFromQuery` 未改，自定义跨月/部分区间保持原样。
  - `frontend/src/views/student/StudyStatistics.vue`：月历月份严格取规范化范围月份；选中日与月份切换使用 `router.push`，规范化和自动补日使用 `replace`；修正初始账号 watcher 清空 URL `day` 的问题，深链与刷新可保留选中日。
  - `frontend/src/styles/statistics.css`：仅新增 `.stat-nowrap`；未重设计页面。
  - `frontend/tests/statisticsLogic.test.ts`、`frontend/tests/statisticsRequest.test.ts`：新增 7 项反例（前端由 155 项增至 162 项/38 套件）；同步更新 `docs/design.md` 与 `README.md`。`frontend/package.json` 与锁文件本轮未改。
- 先失败反例：P1 在实现前以真实 `fetchAllAdminRooms` + `apiClient` 链路、第 1 页 200、第 2 页受控延迟 401 JSON 解析测试，旧实现失败 `unauthorized 1 !== 0`（`manual/red-p1.txt`）；P2 在实现前新增跨月/部分月份/闰月/跨年规范化测试，旧实现未规范化而失败（`manual/red-p2.txt`）。修复后全部通过。

## 实测结果

- **自动项（round-03）**：`static` PASS（exit=0, 203ms）；`build` PASS（exit=0, 4203ms，`vue-tsc --noEmit` + `vite build`）；`regression` PASS（exit=0, 265722ms），前端 38 套件 **162 项**全部通过（保留原 155 项并新增 7 项），后端 130 项全部通过（真实数据库用例通过），无失败/跳过/待办，依赖与锁文件未变。日志 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt`；自动 `manifest.json` 未人工编辑。
- **P1 单元与真实请求链反例（`manual/red-p1.txt` 与 `logs/regression.txt`）**：确认旧实现迟到分页 401 会触发全局 unauthorizedHandler（1 ≠ 0）；修复后验证：默认 M6 `fetchAllAdminRooms()` 401 仍触发全局处理（兼容不变）；辅助控制器下当前有效 401 仅调用本地失效回调 1 次且全局 0 次；迟到成功、迟到 500 错误、全部分页第 2 页迟到 401 在切号/卸载后均返回 `stale`，不调用本地或全局失效处理；新账号随后正常加载房间列表。
- **P1 真实浏览器受控延迟（`manual/ui-roomlist-isolation.txt`、`ui-r3-roomlist-b.png`、`ui-r3-roomlist-expired.png`）**：真实回环固定时钟 Vite/API；管理员 A 打开 `/admin/statistics` 触发真实房间列表请求 `GET /api/admin/rooms?page=1&page_size=100`，受控响应已返回但 `response.json()` 解析挂起（`requested=true,jsonStarted=true`，`cards=false` 加载中）；A 卸载（退出）并切换管理员 B 登录，B 的运营分析页正常显示卡片与 8 个空间选项（`adminName=M73admin2, roomOptions=8`）；解析旧 A 的延迟 401 后 500ms，页面仍停留 B 的 `/admin/statistics`，`adminName=M73admin2`、`roomOptions=8`、`cards=true`、`onLogin=false`、`errors=[]`，未清 B 会话、未跳登录、未污染房间下拉；另以当前有效房间列表 401 预加载替身验证会正常跳转 `/login?reason=expired` 并显示“会话已过期，请重新登录。”。
- **P2 学生月度范围单元反例（`manual/red-p2.txt`、`logs/regression.txt`）**：覆盖当前月部分范围 `2026-12-05..10 → 2026-12-01..2026-12-30`（day 保留/越界清理）、历史部分月份 → 完整自然月、历史完整月保留、未来月份回退当前月、无效 day 清理；跨月当前 `2026-11-25..12-05 → 2026-12-01..12-30`、跨月历史 `2024-02-25..03-05 → 2024-03-01..03-31`、跨年 `2025-12-20..2026-01-05 → 2026-01-01..01-31`；闰月部分 `2024-02-10..20 → 2024-02-01..02-29` 且 2024-02-30 无效；管理端 `2026-11-25..12-05`、`2026-12-05..10` 原样保留。
- **P2 真实浏览器规范化、刷新与历史导航（`manual/ui-month-history.txt`、`ui-r3-student-normalized-1440x900.png`、`ui-r3-student-leap-1440x900.png`、`ui-r3-admin-custom-1440x900.png`）**：
  - 学生跨月当前深链 `from=2026-11-25&to=2026-12-05&day=2026-12-05` 规范为 `from=2026-12-01&to=2026-12-30&day=2026-12-05`，实际请求 `/api/me/statistics?from=2026-12-01&to=2026-12-30`，标题“十二月的自习时光”、30 日 90 分钟明细、90 分钟常去空间、选中日 5 日一致；部分闰月 `2024-02-10..20&day=2024-02-15` 规范为 `2024-02-01..2024-02-29&day=2024-02-15`，标题二月、29 格、无 2 月 30 日、0 摘要/空常去空间；跨月历史规范为 2024-03 整月、31 格、选中 5 日；跨年规范为 2026-01 整月、31 格、选中 31 日；当前部分范围规范为当月 1–30 日并保留 7 日；所有请求参数、标题、日历、选中日、摘要与常去空间一致，`bodyHasNaN=false`。
  - 深链刷新 `day=2026-12-05` 后仍保持 URL/选中日 5 日/摘要/日历/常去空间；选中日 30→点击 29（push）→后退恢复 30→前进恢复 29→刷新仍保持 29；月份切换 12 月→上月 11 月(push)→后退回 12 月 30 日→前进回 11 月 30 日，标题/URL/日历一致。
  - 管理员自定义区间保持 `from=2026-11-25&to=2026-12-05`、请求同范围、11 根趋势柱、选中日 12-05；管理端 A16 页 7 天→近 30 天→近 7 天→选中 29 日链路中，连续后退 3 次依次恢复“7 天 30 日 / 30 天 30 日 / 7 天 30 日”，前进 3 次依次恢复“30 天 30 日 / 7 天 30 日 / 7 天 29 日”，柱数与选中日精确一致；S2 仍显示 `违约 1 场` 且无 NaN。
- **A16 三方对账与 168 格逐坐标（`manual/db-a16-sql-s1.txt`、`db-a16-sql-s2.txt`、`api-a16.txt`、`a16-heatmap-168.txt`、`ui-r3-visual.txt`）**：授权库唯一标记 `m733b9f5e3e`，A16 空间 `5288`（静思自习室 A01/A02）、辅助长名称空间 `5289`，固定 T=`2026-12-30T15:30:00+08:00`。SQL（`rid=5288,uid=14529`）输出 Q1 1/2=0.5、Q2 2026-12-30 3/90/1/2/3/0.666… 其余 6 天 0、Q3 90 分钟 1 场/预约 27910 A02 09:30–11:00、Q4 168 格 5 非零合计 270、Q5 A01=2/A02=1、Q6/Q7 0；S2（`uid=14530`）0 分钟/0 完成/no_show=1。真实 API 完整 JSON 与断言一致，另确认真实 `GET /api/admin/rooms?page=1&page_size=100` 200 且含夹具空间、匿名 401/越权 403/未知空间 404/非法参数 422。浏览器 DOM 采集全部 168 个 `.stat-heat__cell` 的 `data-heat` 坐标与 `aria-label/title` 读数（解析并校验 weekday/hour/分钟与坐标一致），三方逐坐标表确认：SQL/API/DOM 各自唯一坐标 168、非零 5、零值 163、合计 270；唯一非零坐标 `3-9=30, 3-10=60, 3-11=60, 3-14=60, 3-15=60`；168 行逐坐标 `match=true`、`mismatch_count=0`、`A16_HEATMAP_168_ASSERTIONS=PASS`，不仅比较总数。热力 DOM 读数摘要 `周三 10:00–11:00 60 座分钟 · 最大值 60 座分钟`；管理端四卡 50%/3/66.7%/1.5 小时（90 分钟）、热门 A01=2/A02=1、未预约 0；学生 S1 `1 小时 30 分/1 天/1 场/日均 90 分钟`、30 日 90 分钟、常去空间 90 分钟。
- **五视口最终源码复核（`manual/ui-evidence-index.txt`、`ui-r3-visual.txt` 与 17 张 `ui-r3-*.png`）**：1440×900/1024×768/768×1024/390×844/320×568 双端最终源码截图均为实际像素尺寸、DPR≈1，`scrollWidth <= innerWidth`（桌面含滚动栏内宽 1425/1009/753，移动端等于 390/320），无页面横向溢出与页面错误；学生 Hero 文本与插画 Range 矩形 `heroOverlaps=0`，标题单行；移动端 768/390/320 `controlsBelow44=[]`、学生日历格最小高度 44px；热力首列 `position: sticky`，390/320 默认首可见小时 08（`hour8Left=73 > stickyRight=69`）；320px 管理端上座率辅助文案“1 座使用中 / 2 座开放 · 此刻”中“· 此刻”为单行 nowrap span（高 14px/宽 26px），无孤立末字换行，页面宽 320 无溢出。管理端 1440/1024 与学生端 1440/1024 的桌面指针控件仍按桌面设计小于 44px（非触控视口），移动端关键控件统一 ≥44px，密集热力/日历格由 44px 步进/前后日按钮与键盘方向键提供等效路径。
- **两轮/历史截图区分**：第一轮视觉走查原始截图与问题记录保留在 round-02 `manual/ui-round1-*.png` 与 `ui-round1-summary.txt`（历史未改）；round-02 为对应旧源码的第二次证据（含 round-01 失败轮）；本轮 `ui-r3-*.png`（17 张）为限定返工后最终源码新采集截图，未覆盖或改写 round-01/round-02 任何文件。
- **数据库清理与边界（`manual/db-cleanup.txt`、`db-digest-*.txt`、`env-cleanup*.txt`）**：夹具清理前 5 主账号、2 空间、6 预约与 1 个 other 会话；显式主夹具清理后 `other_session_preserved=true`、剩余 marker 用户 1（other）、空间 0；清理 other 后夹具计数全 0；`views_digest.sql` 稳定数据/对象段与基线一致（`DIGEST_STABLE_MATCH=true`），最终基线 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，4 正式视图、10 触发器保留，marker 0。临时回环 API/Vite 已停止（8000/5173 不监听），临时 PostgreSQL 已 `pg_ctl stop -m fast` 停止（5432 不监听），未新增表/DDL/索引，未清库、重置序列、修改演示数据或执行全库过期扫描。

## UI 联调

- 真实浏览器全部使用 ego-browser，经临时回环 Vite 5173 代理固定测试时钟 API（test 档案，T=`2026-12-30T15:30:00+08:00`）；测试浏览器通过受控测试脚本注入固定 Date 仅用于本地回环验证，生产代码无固定时钟、固定样本或模拟状态；截图前仅隐藏第三方浏览器词典图标 `#saladict`，不修改页面内容。
- P1 验证聚焦房间列表请求本身（`/api/admin/rooms?page=1&page_size=100`）的延迟 401 解析场景，而非仅 dashboard/个人统计；同时验证当前有效房间 401 仍正常过期登录。
- P2 覆盖跨月、部分月份、闰月、跨年、当月、深链刷新与历史导航；页面月份、请求范围、日历、选中日、摘要、常去空间一致；管理端自定义区间与既有行为不变。
- 受控 fetch 延迟/替身与真实 HTTP/DB 结果分开说明：P1 浏览器延迟 401 与当前 401 使用受控响应，不描述为真实数据库故障；A16 数据、真实 API 200/401/403/404/422、SQL 与夹具均来自真实回环服务与授权数据库。

## 回归与风险

- 回归：原 155 项前端测试全部保留，新增 7 项反例（P1 房间分页延迟 401/辅助控制器 3 项；P2 月度规范化 3 项等）实际执行，前端 38 套件 162 项全通过；后端 130 项保留通过；`vue-tsc --noEmit`、`vite build`、`check_project.py` 通过；`frontend/package.json` 与锁文件未变；未改后端/SQL/Harness/Hooks/历史证据。
- 风险与边界：前端响应/请求守卫为结构与生命周期防御，不能证明后端业务语义；A16 语义正确性由独立 SQL/API/UI 逐坐标与关键字段三方对账确认。受控 fetch 延迟/401/403 替身仅验证前端处理路径，真实 API 的 401/403/404/422 由真实回环服务单独验证。前端 URL `room_id` 仍按安全正整数解析，后端 M7.2 bigint 边界契约未改；管理端桌面指针控件小于 44px 为指针场景设计，移动端触控均 ≥44px，密集网格提供等效大控件/键盘路径。`fetchAllAdminRooms` 的 `suppressUnauthorized` 为可选参数且默认 false，M6 既有调用方兼容由单元测试确认；统计页通过辅助控制器在当前有效 401 时仍执行会话失效。
- 视觉最终质量由用户与 Codex 复核；本轮未做额外页面重设计。

## 用户复验

1. 项目根目录运行 `npm.cmd --cache .cache/npm --prefix frontend run test`（预期 38 套件 162 项全通过）、`npm.cmd --cache .cache/npm --prefix frontend run typecheck`、`npm.cmd --cache .cache/npm --prefix frontend run build`；临时提供 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test` 与 `PGPASSWORD` 后在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`（预期 130 passed）。
2. 核对 `docs/tasks/active/M7.3/evidence/round-03/` 的 `results.json`、`report.md`、自动 `manifest.json`、`logs/` 与 `manual/`：`red-p1.txt`/`red-p2.txt` 失败反例，`ui-roomlist-isolation.txt` 房间列表延迟 401 与当前有效 401，`ui-month-history.txt` 月度规范化与前进后退，`a16-heatmap-168.txt` 全 168 坐标 SQL/API/DOM 表，`ui-r3-visual.txt` 与 `ui-evidence-index.txt`/17 张 `ui-r3-*.png`，`db-cleanup.txt` 与摘要/基线。
3. 在回环环境按报告步骤重现 A16 参数（夹具空间 5288，SQL 参数见 `db-a16-sql-s1.txt`，固定 T=2026-12-30T15:30:00+08:00）与房间列表受控延迟 401 场景；确认 round-01、round-02 历史目录与文件哈希未改，round-03 自动清单未被人工编辑。
4. 核对服务清理：`env-cleanup.txt` 显示 8000/5173 不监听，`env-cleanup-pg.txt` 显示 PostgreSQL 停止与 5432 不监听，无夹具或服务残留。
