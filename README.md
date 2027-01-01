# 静隅 QuietSeat

[专项分析与经验回流](docs/risk-guidance.md) 汇总 M5、M6 的典型反例与独立核对方法。

新任务请先看[计划校验与审核摘要](docs/plan-validation.md)。新计划先说明建设目标和可观察的成果，再写执行契约。用 [审核示例](docs/communication.md) 快速核对计划和验收差异。

数据库原理实验五 · 第五题 · 校园自习室预约与管理系统

学生按时段选座，管理员维护空间和查询使用情况。课程重点是 PostgreSQL 时间范围排斥约束、事务并发、审计及查询优化。

**当前集成基线为 develop。** 通过 task.py list 查看归档状态。后续任务从 develop 经 task.py create 创建独立分支。已完成数据库初始化、演示数据、认证会话、房间与可用座位查询、预约与过期处理及触发器；M6.1 已提供管理端后端接口（管理员鉴权、空间与座位维护、周计划、临时闭馆、学生限制与解除、跨用户预约查询与管理取消，以及维护与预约的固定锁序和真实数据库并发测试）；学生端已提供 QuietSeat 静座登录页、首页、空间探索页、数据库驱动的 SVG 座位地图与学生预约闭环（真实地图提交、我的预约当前/历史、详情、取消、签到、提前结束、409 冲突重选、回执丢失与强制刷新只读核对及跨页面同步），并完成学生端端到端验收、五视口与窄屏体验打磨；M6.2 数据库审计触发器与管理员只读审计/违约查询后端已实现；M6.3 已提供真实数据驱动的管理端前端（ADMIN 登录进入 `/admin`，含工作台、空间与座位维护、七日计划、临时闭馆、预约管理取消、学生限制、违约与审计差异，旧 `/pending` 重定向兼容）；M7.1 已提供四个统计普通视图与独立反例，M7.2 已提供只读统计 SQL 示例与 `/api/me/statistics`、`/api/admin/dashboard`、`/api/admin/heatmap` 接口，M7.3 已提供学习足迹 `/statistics` 与运营分析 `/admin/statistics` 真实页面、统一请求协调/响应守卫及两轮五视口真实浏览器与 A16 三方对账验证；M7.1–M7.3 均已验收、集成并归档。实际验收状态见 [验收记录](docs/evidence/README.md)，M5 阶段验收矩阵、代表性截图与 5 分钟演示路线见 [M5 验收与演示索引](docs/m5-acceptance.md)；M6 阶段的三项任务交付/集成、A14/A15 依据、代表性截图索引、管理端答辩演示路线与已知边界见 [M6 管理端与审计阶段验收材料](docs/milestones/M6.md)；M7 视图、SQL/API、双端统计页面与 A16 三方对账材料见 [M7 统计与数据展示阶段验收材料](docs/milestones/M7.md)。

## 简短审核

用 `python scripts/task.py summary` 查看当前工作树的审核摘要。参见 [证据采集和预检](docs/delivery-checks.md) 与 [沟通规范](docs/communication.md)。

## 从这里开始

**Agent 必读**　[AGENTS.md](AGENTS.md) · [执行手册](docs/harness.md) · [Qoder 启动提示词](docs/qoder.md) · [Git 规范](docs/git.md) · [依赖隔离](docs/dependencies.md)

每次只计划一个任务，批准后逐步执行，技术验证 PASS 后等待用户验收。验收封存后通过脚本提交并推送任务分支。按[集成规程](docs/git.md)获授权后合入 develop、回归、发布并核验归档。干净克隆先看[回执恢复](docs/harness.md)。查看 [任务索引](docs/tasks/INDEX.md) 和 [Git Hooks 接入指南](docs/git-hooks.md)。项目仅提供入口，安装需另行授权。

```powershell
python scripts/task.py status
python scripts/task.py audit
python scripts/task.py list
python -m unittest discover -s scripts -p "test_*.py" -v
```

流程测试仅使用标准库与项目 .cache/ 下的一次性本地 Git 仓库，不会推送项目分支。

| 目的 | 文档 |
|---|---|
| 选择下一项任务、核对阶段门槛 | [实施计划与任务清单](docs/superpowers/plans/2026-12-21-quietseat.md) |
| 核对工程基线、联调截图与数据库阶段入口 | [M0 验收单](docs/milestones/M0.md) · [M2 验收单](docs/milestones/M2.md) |
| 核对管理端与审计阶段验收、A14/A15 与答辩演示材料 | [M6 阶段验收材料](docs/milestones/M6.md) · [M5 演示索引](docs/m5-acceptance.md) |
| 查看文档索引与验收流程 | [docs](docs/README.md) |
| 确定业务边界 | [需求与业务规则](docs/requirements.md) |
| 核对接口、事务和页面设计 | [技术设计](docs/design.md) |
| 初始化独立测试库 | [数据库说明](database/README.md) |
| 核对异常场景和答辩材料 | [验收用例](docs/acceptance.md) · [交付说明](docs/delivery.md) |
| 接手开发 | [AGENTS.md](AGENTS.md) |

## 本地启动

从 quietseat 根目录打开 PowerShell。当前机器检测到 Python 3.13、Node.js 24、psql 18 客户端。健康检查无需数据库。以下环境准备命令仅供确认安装后执行。

```powershell
# 仅预览，不安装
python scripts/bootstrap.py
# 以下命令须获得明确安装授权
python scripts/bootstrap.py --install
```

首次安装后保留 frontend/package-lock.json，后续脚本自动选择 npm ci。不要提交 .venv、node_modules、.cache 或 .env。

终端一启动 API。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

终端二启动前端。

```powershell
npm.cmd --cache .cache/npm --prefix frontend run dev
```

访问[学生端登录页](http://127.0.0.1:5173)、[API 文档](http://127.0.0.1:8000/docs) 或 [健康检查](http://127.0.0.1:8000/api/health)。登录页通过 Vite 代理 /api 到 8000，使用真实账号登录后可进入首页、空间探索页、自习室座位地图与我的预约；地图确认区提交真实预约，409 冲突保留时段与筛选重新选座，回执丢失或强制刷新时只读核对已有记录而不自动重发。停止后端时接口失败并显示重试提示。按 Ctrl+C 停止对应服务。

## 数据库配置

后端连接由 backend/app/database.py 统一读取根目录 .env 的 DATABASE_URL 与 TEST_DATABASE_URL，进程环境变量优先。TEST_DATABASE_URL 仅允许回环地址 127.0.0.1 或 ::1 的 quietseat_test，缺失时不回退 DATABASE_URL 并拒绝 service、多主机、非回环 hostaddr 与附加查询参数；DATABASE_URL 不得指向 quietseat_test。缺失或不合规配置会明确报错且不泄露口令。口令不写入 .env 或仓库，运行时通过临时环境变量 PGPASSWORD 提供，.env 已被忽略。

服务层通过 transaction() 上下文使用连接：正常退出提交，异常回滚并原样抛出异常，退出后关闭连接。健康检查仍不依赖数据库。运行真实数据库测试前需在进程环境临时提供 TEST_DATABASE_URL 与 PGPASSWORD；未提供时 pytest 明确失败而不跳过。

## 认证接口

后端提供 POST /api/auth/login、POST /api/auth/logout 与 GET /api/auth/me。登录校验 M2.1 的 scrypt 哈希，并通过 quietseat_session Cookie 维持数据库会话；Cookie 为 HttpOnly、SameSite=Lax，仅 HTTPS 部署加 Secure，会话默认 12 小时，sessions 仅保存令牌摘要。未知账号、错误口令、停用账号与失效会话返回 401，学生访问管理员保护范围返回 403，错误体包含 code 与 message，响应不含密码摘要或令牌摘要。

## 房间与可用座位

房间只读接口需要已登录会话：GET /api/rooms、GET /api/rooms/{id}、GET /api/rooms/{id}/schedule、GET /api/rooms/{id}/seats 与 GET /api/rooms/{id}/availability，返回房间资料、周开放计划、布局配置、座位可用状态与可用数量。可用座位由 database/05_functions.sql 的 get_available_seats 统一计算，依据房间与座位启用、周开放区间、临时闭馆及 BOOKED、CHECKED_IN 预约的左闭右开区间重叠，维修与停用座位不可选，邻接时段自动释放，响应不包含其他学生身份。

## 预约接口

认证用户可通过 POST /api/reservations 创建预约，GET /api/reservations 分页查看本人预约（page、page_size，返回 items 与 total），GET /api/reservations/{id} 查看本人详情，POST /api/reservations/{id}/cancel、check-in、check-out 执行取消、签到与签退。创建成功返回 201 与预约表示且不含内部归属字段；规则错误 422，停用或受限 403，座位与用户冲突及额度 409，未登录 401，他人记录或不存在 404；重复取消、签到、签退返回 200 当前记录且不改变终态与首次时间戳，跨状态动作 409。预约接口的当前时间由服务端提供，客户端不能指定。

## 过期处理与学习时长

database/05_functions.sql 提供 calculate_study_minutes 与 process_expired_reservations。未签到预约在开始后 15 分钟截止时刻记违约并释放，滚动 30 天内第 3 次违约设置 7 天限制；已签到预约到期按计划结束时间结算，重复扫描幂等。创建预约前会按当前用户按需处理过期记录；周期任务默认关闭，仅当进程环境变量 `QUIETSEAT_EXPIRY_INTERVAL_SECONDS` 为正整数时随应用生命周期按间隔全量扫描，避免对演示或测试数据按真实时间自动改写。R05 已完成时长统一调用 calculate_study_minutes；管理员限制与解除由 M6.1 管理端接口提供，原因与前后值审计由 M6.2 触发器记录。

## 状态机与更新时间触发器

database/06_triggers.sql 在数据库层阻止预约非法状态转换与终态回退：仅允许 BOOKED 转 CHECKED_IN、CANCELLED、NO_SHOW 与 CHECKED_IN 转 COMPLETED，COMPLETED、CANCELLED、NO_SHOW 终态行拒绝任何更新，非法操作返回 check_violation 且原记录不变。users 与 reservations 的更新时间触发器在 UPDATE 未显式指定 updated_at 时设为当前时间，显式指定值保持不变。

M6.2 在同一脚本追加 write_audit_log() 与七表审计触发器，按显式白名单记录 INSERT/UPDATE/DELETE 前后字段（UPDATE 仅实际变化字段），排除 password_hash、令牌、会话、layout_config、image_url；sessions 与 audit_logs 不设审计触发器。ADMIN、STUDENT、SYSTEM 上下文通过事务局部 set_config 绑定并由触发器校验身份、角色匹配与业务归属，SYSTEM 使用空 operator_id 与明确原因；契约、直接 SQL 上下文与演示数据导入兼容说明见 [数据库说明](database/README.md)，可信边界与 operator_role 推导局限见 [技术设计](docs/design.md)。演示数据生成器在实际写入事务内绑定 SYSTEM 原因“演示数据初始化”；按生成器实际产出与触发器覆盖离线计算，全新初始化并导入演示数据的预期审计基线为 11120 条（基础阶段 256：study_rooms 5、seats 216、room_schedules 35，users 为 INSERT 不设审计触发；预约阶段 10864：reservations 10000、violations 800、users 限制更新 60、seats 维修状态 4；operator_id 全为 NULL），该值不是真实全量导入实测结果；当前测试库清理后的既有基线为 audit_logs=0，本轮未执行真实全新空库重建。

## 统计数据库视图

M7.1 在 `database/04_views.sql` 提供四个只读普通视图：`v_reservation_details`（每预约一行）、`v_room_capacity`（每空间一行并保留空房）、`v_user_study_stats`（每学生每上海日一行）与 `v_daily_room_stats`（每空间每上海日一行）。两个日聚合保持稀疏且不固化当前时钟、比率或历史容量；仅取消日保留行且非取消计数/完成分钟为 0，无预约日不生成行；`study_date` 固定按 `Asia/Shanghai`，`deadline` 为绝对时间点。`init.sql` 在 `05_functions.sql` 后、`06_triggers.sql` 前加载 `04_views.sql`，存量库单事务安装与重复执行说明及 `database/tests/views.sql` 独立反例见 [数据库说明](database/README.md)；A16 四条明细只能证明下游可推导性，M7.3 页面不在本项范围。

## 统计 SQL 与只读接口

M7.2 提供 `database/examples/statistics.sql`（Q1–Q7 只读参数化示例，`rid=0` 仅示例内部使用）与三个只读 GET 接口：`GET /api/me/statistics`（学生本人日历、汇总与已完成明细）、`GET /api/admin/dashboard`（管理员当前上座、趋势签到、热门座位、期间未预约与可选同快照热力图）和 `GET /api/admin/heatmap`（168 格星期×小时座分钟）。三个接口均要求 `from`/`to` 必填 `YYYY-MM-DD`、跨度 1–31 天、不倒序且不晚于上海今天，严格拒绝未知/重复/越权查询参数、`user_id` 与 `as_of`，`room_id` 仅管理端可选正整数且 0 返回 422、合法不存在空间返回 404；超长或超过 PostgreSQL bigint 上限的数字参数在进入统计仓储前返回 422，不触发 500。匿名/失效/停用 401、角色越权 403。服务端每次请求采样一个带时区 T，鉴权后另开 `REPEATABLE READ READ ONLY` 统计连接并在首条业务查询前设置隔离，所有指标与同请求附带热力图共用同一连接与快照；独立 heatmap 请求不承诺跨请求并发一致。服务层对内部响应执行内存一致性守卫，检查占用不超容量、签到不超分母、日期完整有序、168 格热力唯一合法、个人明细与累计一致及汇总与逐日一致，失败返回 500 `STATISTICS_INCONSISTENT` 脱敏错误，不修正数值或静默补零；分母 0 返回 `null`，缺失日由 SQL 补零，Q6 包含停用/维修座位且排除取消，Q7 仅作示例 SQL/课程验证不新增 HTTP 字段。口径、响应字段、边界与性能基线见 [技术设计](docs/design.md) 与 [数据库说明](database/README.md)；M7.3 前端日历、看板、热力图与完整三方 UI 对账不在本项范围。

## 统计可视化界面（M7.3）

M7.3 提供真实 API 驱动的学生学习足迹 `/statistics` 与管理员运营分析 `/admin/statistics`：学生端展示本月完成分钟、学习日、完成场次、日均分钟、违约场次读数、周一起始月历（未来月禁用、月份切换、键盘方向与移动端前后日按钮）、选中日完成明细与按完整区间汇总的常去空间；管理端展示此刻上座率与区间预约量/签到率/学习时长、可切换指标并保留选中日的每日趋势、前 5 席热门座位与未预约弹窗、7×24 热力图及 7/30 天与自定义日期/空间筛选；页头显示区间与 API `meta.as_of` 采样时间。统计客户端仅请求相对 `/api`，使用 `suppressUnauthorized` 与账号代次/请求序号/AbortController 隔离迟到成功、错误与 401，仅当前有效会话的真实 401 触发现有时段失效跳转；管理端房间列表及全部分页请求通过同一账号/生命周期隔离控制器使用可选 `suppressUnauthorized`（默认行为保持 M6 兼容），迟到房间分页成功、普通错误与迟到 401 不污染新账号。学生统计范围规范为单个月份：历史月为完整自然月、当前月为上海当月首日至今天，跨月/部分月份/无效 day 自动重写规范 URL；筛选、选中日与月份切换写入浏览器历史并支持前进/后退恢复，管理端自定义区间保持原样。响应应用前核对 `meta` 上下文、日期覆盖、汇总/逐日/明细自洽、比例分子分母与 168 格热力，缺 heatmap 或内部不一致最多完整重读一次后显式报错。图表使用现有 Vue 3、CSS Grid/Flex 与内联 SVG 自绘，不新增依赖；原型离线演练栏、固定样本与模拟状态未进入生产，生产新增月份切换、违约读数、`as_of`、日期输入与移动端热力/日期大按钮等差异见 [技术设计](docs/design.md)。口径、接口字段与 A16 对账见上文统计 SQL/接口及任务证据；M7.1–M7.3 均已验收并归档，阶段汇总、代表性截图与演示路线见 [M7 统计与数据展示阶段验收材料](docs/milestones/M7.md)，M7 阶段本身待用户单独确认。

## 管理端接口

M6.1 提供 `/api/admin` 后端接口，全部要求有效管理员会话：匿名、过期或停用返回 401，学生返回 403；请求禁止额外字段与非授权字段，写操作要求非空白 reason 并核对同源写请求。接口包括房间与座位查询/创建/修改、周计划与临时闭馆、学生列表与限制/解除、跨用户预约查询与管理取消；房间创建固定初始 DISABLED 并使用真实坐标座位，房间与座位使用 expected 锁内逐字段比较，周计划检查全部未来同星期有效预约，闭馆按并集检查；管理取消仅允许 BOOKED 且在取得预约锁后重新读取的服务端当前时间早于开始后 15 分钟，已签到与过期待结算拒绝。维护写与既有学生创建按房间固定锁序互斥。M6.2 追加管理员只读 GET /api/admin/audit-logs 与 GET /api/admin/violations（白名单筛选、上海日期闭包、安全日期边界与稳定分页，匿名/过期/停用 401，学生 403，无写入口）。M6.3 管理端界面在 `/admin` 系列路由接入上述真实接口：工作台真实汇总口径、统一管理错误解析、冲突总数与草稿恢复、写入前审计基线与意图保护、回执未知只读核对（区分已证明成功与仅状态满足，含新建空间座位数量核对）、管理写请求确认快照与提交期间控件禁用及五视口真实浏览器验收，原型偏差与实现细节见 [技术设计](docs/design.md)。

## 验证

```powershell
python scripts/check_project.py
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location
npm.cmd --cache .cache/npm --prefix frontend run build
```

前端纯逻辑用例覆盖时间、分页、会话、座位、预约与管理写入恢复。G08 起，任务与集成回归均核对 frontend/tests 下的测试文件和 package.json 的显式清单，并使用同组 Node 测试。新增测试文件须同步更新清单。正式规则见[测试采集与交付预检](docs/delivery-checks.md)。本地可单独运行：

```powershell
npm.cmd --cache .cache/npm --prefix frontend run test
```

第一条只使用 Python 标准库。第二组验证后端，其中数据库、认证、房间、预约、过期与触发器用例按上文临时提供 TEST_DATABASE_URL 与 PGPASSWORD，仅连接 quietseat_test，认证与预约用例会创建并清理本轮临时测试账号、房间与预约数据。最后一条执行类型检查与生产构建。数据库独立验收，不随启动自动建表；健康检查不读取数据库配置。

## 目录

- frontend/ 存放 Vue 3、TypeScript 和 Vite 工程。
- backend/ 存放 FastAPI 应用及 pytest 测试。
- database/ 存放 PostgreSQL 脚本和初始化说明。
- scripts/ 存放工程检查及后续演示、并发工具。
- docs/ 存放设计、任务、验收证据和交付要求。
