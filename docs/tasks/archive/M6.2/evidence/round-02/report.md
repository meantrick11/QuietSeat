# 本轮验收

## 环境与变更

本任务在 `feat/m6.2-audit-triggers` 分支实施（round-01 采集后预检仅发现测试文件末尾多余空行，规范化后按流程 fail/retry 并开启 round-02 重新采集全部自动与数据库/前端证据；round-01 材料保留），基线为已同步 develop `0412d01048b5586f8903e5f219eae58a485a180f`。真实数据库为本机回环 `127.0.0.1:5432` 的专用测试库 `quietseat_test`，PostgreSQL 18.4；测试与联调凭据仅通过临时进程环境变量提供，不写入仓库、日志或证据。未新增或升级依赖，未修改前端、`init.sql`、`01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、Harness、Git Hooks 或历史封存材料。

变更文件：

- 数据库：`database/06_triggers.sql` 追加 `write_audit_log()` 与 7 个幂等审计触发器（users 仅 UPDATE restricted_until；study_rooms、seats、room_schedules、room_closures、reservations、violations 覆盖 INSERT/UPDATE/DELETE），保留既有状态守卫与更新时间触发器；`database/tests/integrity.sql` 在回滚事务内绑定 SYSTEM 测试上下文；`database/README.md` 更新安装、重跑、失败回滚、上下文、双基线与可信边界说明。
- 后端：新增 `backend/app/repositories/audit.py`（设置名、`bind_actor`、只读快照与审计 SQL）与 `backend/app/services/audit.py`（上下文助手、参数校验与审计查询）；`repositories/admin.py` 委托上下文与快照并在只读仓储增加违约查询；`services/admin.py` 新增 `list_violations`；`services/reservations.py` 在创建/取消/签到/提前结束事务内绑定 STUDENT 本人上下文；`services/expiry.py` 在结算事务内绑定 SYSTEM 空操作者与固定原因；`api/admin.py` 新增只读 `GET /api/admin/audit-logs` 与 `GET /api/admin/violations`。
- 演示数据：仅对 `scripts/generate_demo_data.py` 增加写事务内 `bind_system_audit_context`（SYSTEM、空 operator_id、原因“演示数据初始化”），未修改生成规则、随机种子、数量或业务分布，保持默认预览不连接数据库、空库与基础数据完整性检查、仅回环 `quietseat_test` 写入及 `--inject-failure` 整体回滚；无缺失上下文降级、无跳过审计开关、未禁用触发器。
- 测试：新增 `backend/tests/test_audit.py`（9 项）与 `backend/tests/audit_helpers.py`（夹具上下文绑定与逻辑清理）；适配 `test_admin.py`、`test_admin_concurrency.py`、`test_expiry.py`、`test_reservations.py`、`test_reservations_api.py`、`test_rooms.py`、`test_triggers.py` 的临时写入上下文、审计行清理与触发器清单断言。
- 文档：`docs/design.md`、`docs/data-dictionary.md`、`README.md` 与 `database/README.md` 同步审计白名单、上下文与业务归属、演示初始化兼容与两条审计基线、DDL 安装/重跑/失败恢复、`operator_role` 推导历史局限、应用事务上下文可信边界、不承诺抵抗任意数据库权限操作者及 reason/description/cancel_reason 自由文本处理原则。

## 实测结果

- 真实数据库基线安装：单事务 `psql -X -v ON_ERROR_STOP=1 -1 -f database/06_triggers.sql` 退出码 0；库内触发器 10 个（`reservations_state_guard`、`reservations_updated_at`、`users_updated_at` 与 7 个 `audit_*`），函数 3 个（`guard_reservation_transition`、`set_updated_at`、`write_audit_log`），`sessions` 与 `audit_logs` 无任何触发器；九表结构与列未变更（`audit_logs` 仍为 9 列，基础表 9 张）。
- 新增 `tests/test_audit.py` 9 项全部通过：显式白名单与 changed-only UPDATE、INSERT/DELETE 完整白名单、无变化不写、敏感哨兵（`SENTINEL`、`scrypt$`、`password_hash`、`token_hash`、`layout_config`、`image_url`）不进入审计 JSON；缺失/空白/未知角色、角色与用户不匹配、不存在操作者、SYSTEM 携带旧 operator_id、学生修改空间/计划/用户限制/写入违约、学生操作他人预约均抛出 `check_violation` 且业务与审计无变化；同连接管理员甲→管理员乙→系统→学生切换与回滚后上下文不泄漏；两管理员并发屏障隔离；管理写 ADMIN、学生本人写入 STUDENT、过期结算 SYSTEM 归属正确；正常提交、业务与审计后主动抛错、审计插入失败与多行中途失败均经独立连接核对业务行、审计行数与敏感字段；故障注入仅在隔离测试事务内创建唯一命名临时函数/触发器/序列并随事务回滚，`pg_trigger`/`pg_proc`/`pg_class` 与既有 10 个触发器无残留；演示数据导入路径在回滚事务内验证 SYSTEM 演示初始化上下文与 7 类审计（含基础、历史、违约、限制、维修座位），无上下文写入被拒并整批回滚；DDL 重复执行与事务内失败回滚验证通过；审计与违约只读查询权限、筛选、分页、日期闭区间边界（上海日 00:00 含、次日 00:00 不含）、非法参数与 9999-12-31 返回 422、只读方法 405 及敏感扫描全部通过；`operator_role` 推导随当前 users.role 变化的历史局限有专门用例与说明。
- 历史测试适配：完整后端 117 passed（108 项既有测试全部保留，无删除、无跳过、无断言降级；9 项新增），耗时 224.05s。`test_admin_concurrency.py` 原管理员维护回滚后 `audit_logs` 全表为 0 断言替换为对象/操作者/record_id/operation 与前后基线核对：回滚管理员操作新增审计 0、成功学生预约恰好新增 1 条 `operator=学生`、`operation=INSERT`、`table_name=reservations`、`record_id=预约 id`、`reason=学生创建预约` 的白名单审计、原基线行逐行不变、其他记录不受影响。旧断言调整原因与替代依据见 `execution.md` 的“旧断言调整说明”。
- 完整性脚本与查询基线：`database/tests/integrity.sql` 退出码 0，输出 `A03 A04 integrity checks passed`，回滚后残留计数 `0 0 0`；`database/examples/baseline.sql` 输出 `a05 = PASS`，9 张表汇总 users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000（COMPLETED 8000/CANCELLED 800/NO_SHOW 800/BOOKED 300/CHECKED_IN 100）、violations=800、audit_logs=0、sessions=0，受限用户 60，异常模拟 5 类 `matches_expected=t`。
- 演示数据导入兼容与基线区分：当前既有 `quietseat_test` 在本轮全部测试清理与最终核对后保持演示数据原样且 `audit_logs=0`。全新初始化并按既定参数（种子 20261225、基准日期 2026-12-25、基准时刻 14:00）导入演示数据后的预期审计基线为 11116 条（基础阶段 256：study_rooms 5 + seats 216 + room_schedules 35；预约阶段 10864：reservations 10000 + violations 800 + users 限制更新 60 + seats 维修状态更新 4），operator_id 全为 NULL、原因“演示数据初始化”。**披露：本轮未获授权清空现有测试库、重新导入演示数据或创建其他数据库，因此未执行真实全新空库重建，不能宣称已完成真实全新初始化验证；兼容性通过静态规则核对、隔离事务夹具、导入路径测试、事务回滚演练（含 `--inject-failure` 等价的写路径回滚与触发器保持启用）验证。**
- 回环 API 联调：临时测试档案 uvicorn 监听 `127.0.0.1:8000` 与 Vite `127.0.0.1:5173`，真实 HTTP 验证匿名 401、学生 403、管理员 200；管理员 PATCH 座位、学生 POST 预约、按临时用户范围过期结算产生 ADMIN/STUDENT/SYSTEM 三类审计与 1 条违约；审计查询按表/操作者过滤与违约查询返回脱敏字段；非法 table_name 与 `to=9999-12-31` 返回 422 `VALIDATION_ERROR`；响应不含 `scrypt$`、`token_hash`、`password_hash`，日志不输出 Cookie 或令牌；清理后九表与审计基线恢复。原始输出见 `logs/audit-api.txt` 与 `logs/audit-db.txt`。

## UI 联调

M6.2 不修改前端、不建设管理界面，Harness 必测 `ui` 仅执行既有页面只读真实烟测。通过临时回环服务（Vite 5173 代理 `/api` 到测试档案 uvicorn 8000），使用唯一标记临时管理员与学生账号在真实 ego-browser 中：

1. 管理员登录后进入既有 `/pending` 占位页，页面显示“管理端即将开放”，1440×900 视口 innerWidth=1440、scrollWidth=1440、无横向溢出；点击“退出登录”返回 `/login`。
2. 学生登录后进入 `/home`，真实房间列表加载完成（含既有演示自习室），桌面 1440×900 与移动 390×844 均无横向溢出，移动端底部导航文字为“首页探索空间我的预约”，Page 错误事件数为 0。
3. 保存三张真实 PNG 并核对 IHDR：`admin-pending-1440.png` 1440×900、`student-home-1440.png` 1440×900、`student-home-390.png` 390×844；脱敏交互与结果记录见 `logs/audit-ui.txt`。
4. 烟测后删除本轮临时账号与会话（`remaining=0`、`audit_logs=0`、`sessions=0`），停止本次回环 uvicorn 与 Vite 进程，确认 8000/5173 无监听；未清理全局浏览器数据，未修改演示账号或演示数据。

## 回归与风险

- 后端完整回归 117 passed；前端 20 套件 101 项 101 pass / 0 fail；Harness `static`、`build`（vue-tsc + vite build）、`regression` 全部 PASS；`check_project.py` 通过；`git diff --check` 由预检核对。
- 事务原子性：审计写入与业务 DML 在同一事务、同一连接；审计触发器不捕获或吞掉异常；业务后抛错、审计写入失败与多行中途失败均回滚业务与审计；故障注入对象仅存在于隔离测试事务并已确认回滚无残留。
- 身份与归属：ADMIN/STUDENT 必须对应真实用户且角色匹配，SYSTEM 必须空 operator_id 与非空原因；空间维护与用户限制仅 ADMIN/SYSTEM，违约仅 SYSTEM，学生仅能操作本人预约；透明说明 SYSTEM 仅用于演示初始化、系统过期结算与测试夹具，不冒充业务用户。
- 可信边界：`operator_role` 由查询时 `users.role` 左连接推导，不新增角色快照列，用户角色变化会影响旧审计行推导角色；事务上下文由应用服务层设置并经触发器校验存在性、角色匹配与归属，触发器无法证明设置来源，审计不承诺抵抗拥有任意数据库权限（可改函数、禁用触发器或直接改审计表）的操作者；reason、description、cancel_reason 等自由文本原样保存与返回，已明确不得写入口令/令牌/会话/无关敏感信息及纯文本展示原则。
- 兼容与未实测范围：未执行真实全新空库重建（未获授权清库或建库），以隔离夹具、导入路径与回滚演练替代并如实披露；旧测试调整仅涉及上下文绑定、逻辑清理、触发器清单期望与回滚精确对账，未弱化业务断言；回环联调仅验证既有占位页与首页只读烟测，管理端页面、审计展示界面与 M7 统计仍留待后续任务。
- 测试库最终状态：九表计数与演示快照一致，`audit_logs=0`、`sessions=0`，序列仅正常前进未重置，10 个正式触发器保留，无临时函数/触发器/序列残留，回环进程已停止；本轮测试专用临时表数据与临时审计记录已清理。

## 用户复验

1. 在项目根目录设置临时 `PGPASSWORD` 与 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test`，在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`，预期 117 passed。
2. 在项目根目录运行 `psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/06_triggers.sql` 可重复执行；`psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/integrity.sql` 退出码 0 且残留计数 0 0 0；`database/examples/baseline.sql` 输出 `a05 = PASS`。
3. 运行 `npm.cmd --cache .cache/npm --prefix frontend test` 预期 20 套件 101 项通过；`npm.cmd --cache .cache/npm --prefix frontend run build` 通过。
4. 核对 `docs/tasks/active/M6.2/evidence/round-01/logs/` 与三张 PNG，确认 `results.json` 中 api/db/ui 人工结果与自动 static/build/regression 证据一致，测试库 `audit_logs=0` 与九表基线未变。
