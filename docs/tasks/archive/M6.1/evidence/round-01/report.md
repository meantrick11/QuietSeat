# 本轮验收

## 环境与变更
分支 `feat/m6.1-admin-backend`（基线 `ac5f4677092dc2908fc5e98d85d87d7a68f12229`），严格按批准的 M6.1 计划及四项限定修订执行。新增 `backend/app/api/admin.py`、`backend/app/services/admin.py`、`backend/app/repositories/admin.py`、`backend/tests/test_admin.py`、`backend/tests/test_admin_concurrency.py`；有限修改 `backend/app/main.py`（挂载管理路由与 AdminError 处理器）、`docs/design.md`、`README.md` 及本任务材料。未修改 `database/`、DDL、触发器、前端页面、`scripts/`、Harness、Git Hooks、依赖或历史封存材料；`package-lock.json` 未变化。管理端写入口在事务内设置 `quietseat.operator_id` 与 `quietseat.audit_reason` 局部上下文，未创建审计触发器、未写 `audit_logs`（保持 0）。

验证使用 `127.0.0.1:5432/quietseat_test` 与唯一标记 `M61`/`m61` 临时管理员、学生、房间、周计划、座位、闭馆、预约、违约、限制与会话夹具；全部测试夹具逆依赖清理后九表恢复基线。受控时钟、独立数据库连接、同步屏障与测试专用钩子仅存在于测试代码，未进入产品，未修改系统时间或既有演示数据；测试凭据仅运行时传入，不落盘、不进入日志/截图。复验临时 UI 使用回环测试档案 uvicorn `127.0.0.1:8000` 与 Vite `127.0.0.1:5173`，结束后进程与账号已清理。

## 实测结果
- 鉴权与权限（AC01）：`tests/test_admin.py` 枚举全部 `/api/admin/*` 路由与方法，匿名、过期、停用返回 401，学生与受限学生返回 403 且无写入；有效管理员通过；伪造 operator_id/role、未知字段、角色修改请求返回 422 且无变化；鉴权先于对象存在性；跨站 Origin 拒绝、匹配 Origin 通过；响应无密码摘要、令牌、堆栈或 SQL（见 `logs/admin-api.txt`）。
- 空间、计划、闭馆与座位（AC02/AC03）：嵌套创建固定 DISABLED 房间、真实坐标座位与 7 天 nullable 计划；重复位置/座号/坐标/星期返回 409 DUPLICATE_RESOURCE，非法坐标/旋转/时段/字段/reason 返回 422，整笔回滚无残余；停用房间仍可配置；房间/座位 expected 旧值返回 409 STALE_WRITE 与白名单 current。对 BOOKED 与 CHECKED_IN 的座位维修/停用/房间停用均返回 409 ACTIVE_RESERVATION_CONFLICT；第 12 条冲突返回 conflict_count=12 且 conflicts 长度 10。座位恢复不误拒且保留既有记录。周计划缩短检查全部受影响上海星期，包含下一周同星期二预约；不同星期、其他房间及恰好 16:00 边界允许。单次闭馆下一周同星期不受影响，14–16 闭馆只命中 A01 冲突，16–17 相邻允许；重复起止返回 409 DUPLICATE_RESOURCE，重叠的不同合法闭馆均可创建（见 `logs/admin-api.txt`）。
- 管理取消与重新抢座（AC03/AC06）：待签到 BOOKED 在开始后 15 分钟前管理取消成功并可重新提交维修；已签到 CHECKED_IN 管理取消失败；学生甲预约成功 → 管理员维修被拒 → 管理取消甲 → 学生乙经真实创建服务重订成功 → 管理员重新维修再次 409 且冲突指向乙预约，独立查询确认乙预约完整保留、座位 ACTIVE、无维护写入。截止边界：`now = 14:15:00` 返回 409 待结算，`14:14:59` 允许；COMPLETED/NO_SHOW/CHECKED_IN 返回 409 RESERVATION_STATE_CONFLICT；重复取消返回原记录且不覆盖首次 `cancel_reason`、`cancelled_at`；超期取消未触碰其他过期 BOOKED 记录（见 `logs/admin-api.txt`）。
- 学生限制（AC05）：列表仅返回 STUDENT 字段；限制未来时间成功且保留预约与违约；过去/当前时间 422；管理员目标 404；额外字段 422；旧 `expected_updated_at` 返回 409 STALE_WRITE 与当前限制字段；解除保留全部违约且不删除预约；重复按用户调用过期处理不再次限制旧违约（见 `logs/admin-api.txt`）。
- 真实并发（AC04/AC05/AC06）：`tests/test_admin_concurrency.py` 20 项通过。独立连接与同步屏障下，同座维修、计划缩短、临时闭馆三类维护各自验证：学生先提交则 201，管理等待后 409 ACTIVE_RESERVATION_CONFLICT，active=1 且原配置不变；管理先提交则 200/201，学生等待后 422 INVALID_RESERVATION，active=0 且新配置生效；管理强制回滚则注入异常 500、学生 201、原配置保留、audit_logs=0。每次均记录 `lock_wait=1`、等待与释放顺序、HTTP 状态及独立对账 `anomalies=0`。两管理员座位/周计划 expected 并发得到 200/409 STALE_WRITE 且首值保留；相同闭馆并发得到 201/409 DUPLICATE_RESOURCE 且仅 1 行；不同合法闭馆并发均 201 且 2 行。限制与创建双向竞争分别得到 403 ACCOUNT_RESTRICTED 或保留既有预约；同一学生两管理员限制得到 200/409 STALE_WRITE。管理取消在截止前发起、等待锁期间跨过截止返回 409 待结算；等待期间签到/进入 NO_SHOW 返回 409；等待期间已 CANCELLED 幂等返回 200 且保留首次原因时间；用户限制等待期间时间到期返回 422 且未写入，旧值行更新返回 409 STALE_WRITE；签到与管理取消并发屏障仅一个合法转换生效。基线核对：`users=302`（学生 300、管理员 2、受限 60）、`study_rooms=5`、`seats=216`（维修 4）、`room_schedules=35`、`room_closures=0`、`reservations=10000`（BOOKED 300、CHECKED_IN 100、COMPLETED 8000、CANCELLED 800、NO_SHOW 800）、`violations=800`、`audit_logs=0`、`sessions=0`，触发器仅既有三个（见 `logs/admin-db.txt`）。
- 事务上下文（AC07）：直接连接验证 `set_write_context` 在同一事务内可见，提交与回滚后不泄漏；管理写未创建审计触发器、未写 audit_logs、未改 database/（见 `logs/admin-api.txt`）。
- 文档与范围（AC08）：`docs/design.md` 与 `README.md` 同步管理端接口、错误码白名单、取消截止/幂等、并集闭馆、锁顺序、锁后取时与 M6.1/M6.2/M6.3 边界；改动限于计划允许文件且无凭据或历史证据修改（见 `logs/static.txt`）。

## UI 联调
本项不改前端，按批准范围仅执行既有页面真实浏览器回归烟测。真实 ego-browser 以临时管理员登录进入既有 `/pending` 占位页（“管理端即将开放”可见，1440×900，scrollWidth=1440，无横向溢出）；退出后以临时学生登录 `/home`，真实房间“静思自习室/求知自习室”加载完成，1440×900 与 390×844 均无横向溢出且 390 下底部导航文字为“首页探索空间我的预约”；重新加载首页的错误监听结果为 `homeErrors=[]`。采集三张真实 PNG 并读取 IHDR：`admin-pending-1440.png` 1440×900、`student-home-1440.png` 1440×900、`student-home-390.png` 390×844，与采集前设置的视口一致；管理界面交互明确留待 M6.3（见 `logs/admin-ui.txt` 与对应 PNG）。

## 回归与风险
- Harness 自动证据：`static` PASS（工程检查 511 个文件、10 个阶段、20 组用例、链接与 SQL 引入通过）；`build` PASS（vue-tsc 与 Vite 生产构建，4455ms）；`regression` PASS（工程检查、backend pytest 105 passed in 200.70s、vue-tsc 与 Vite 构建，206495ms）。前端独立基线 `npm.cmd --cache .cache/npm --prefix frontend run test` 20 套件 101 项全部通过；后端基线由 M5 的 76 项增至 105 项（新增管理 API 9 项与并发 20 项，无跳过、旧测试未删除）；无新依赖、package-lock 未变化。
- 已知边界与风险：房间/座位无版本列，只用锁内 expected 逐字段比较，不能检测值改回原值的历史；跨表维护互斥依赖所有写入口遵守同一房间锁序，直接 SQL 写入不在服务保护范围；管理取消与签到竞态已验证，但既有学生创建服务仍在请求入口取时间，本项未修改其语义；闭馆同一房间相同起止判重复，不同重叠闭馆按并集检查；审计日志写入与触发器留待 M6.2，管理页面与 A14/A15 浏览器端到端留待 M6.3，统计留待 M7；真实数据库测试需临时提供 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败不跳过。
- 清理：临时 UI 账号、会话与测试夹具全部按标记逆依赖清理，九表计数/角色/演示快照恢复一致，序列未回退未重置；临时辅助脚本、回环服务与浏览器空间已关闭清理；源文件哈希未在自动采集后发生变化。

## 用户复验
查看 `docs/tasks/active/M6.1/evidence/round-01/report.md`、`results.json`、`logs/admin-api.txt`、`logs/admin-db.txt`、`logs/admin-ui.txt`、`logs/static.txt`、`logs/build.txt`、`logs/regression.txt` 与三张 PNG。复跑时临时提供 `TEST_DATABASE_URL` 与 `PGPASSWORD`，在 `backend/` 下执行 `.venv` 的 `pytest -q tests/test_admin.py tests/test_admin_concurrency.py` 与完整 pytest；前端执行 `npm.cmd --cache .cache/npm --prefix frontend run test` 与构建；可只读核对 `quietseat_test` 当前九表基线一致、`audit_logs=0` 且触发器仍只有既有三个。
