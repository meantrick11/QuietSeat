# 本轮验收

## 环境与变更

本任务在 `feat/m6.2-audit-triggers` 分支沿用原隔离测试库 `127.0.0.1:5432/quietseat_test` 与既有授权执行限定返工；未新增或修改数据库表、字段、索引，未清库、未重新导入全部演示数据、未新建数据库、未重置序列，未修改前端、Harness、Git Hooks、依赖或历史证据。round-01、round-02 全部历史证据保留不覆盖，本轮新增 round-03 证据。凭据仅通过临时进程环境变量传入，不写入仓库、日志或证据。

本轮限定返工变更：

- 一、审计清理越界修复：删除 `backend/tests/test_audit.py` 夹具清理中的 `DELETE FROM audit_logs WHERE id > %s`；完善 `backend/tests/audit_helpers.py::purge_audit_logs`，仅按明确归属的临时业务对象（用户/房间/座位/周计划/闭馆/预约/违约及其 JSON 业务引用）、临时操作者 `operator_id`、精确审计主键 `audit_ids` 与表名+`record_id` 精确键（含唯一标记）删除，不使用最大 ID、时间下界、全表范围或宽泛原因文本。核查全部后端测试与数据库验证脚本，无其他越界审计清理；`test_database.py` 仅按唯一 marker 与精确审计主键清除本身测试行。新增隔离反例 `test_fixture_cleanup_preserves_other_session_audit_rows`：测试开始后由另一独立连接以 SYSTEM 上下文创建带独立唯一标记的合法审计记录，执行当前测试夹具清理后本测试审计行与业务行已清除、另一会话记录全部字段完整不变且其房间仍在，最后由该独立夹具仅清理自己的房间与表名+record_id 精确审计行。演示导入回滚演练改为按临时业务对象与回滚前捕获的精确审计主键核对回滚后不存在，去除按最大 ID 推断。
- 二、全新初始化审计基线修正：按生成器实际产出与触发器覆盖重新独立核对：基础阶段 study_rooms INSERT 5 + seats INSERT 216 + room_schedules INSERT 35 = 256（users 为 INSERT 不设审计触发），预约阶段 reservations INSERT 10000 + violations INSERT 800 + users `restricted_until` UPDATE 60 + seats `MAINTENANCE` UPDATE 4 = 10864，完整预期审计总数为 **11120**（原 11116 为算术错误）。已修正 `database/README.md`、`README.md`、`docs/design.md`、`docs/data-dictionary.md` 与本报告口径，并明确 11120 是依据现有生成规则与触发器覆盖离线计算的预期基线，不是真实全量导入实测结果，继续披露未执行真实全新空库重建；当前测试库清理后既有基线仍为演示数据原样且 `audit_logs=0`。`test_audit.py` 不再直接检查固定数字字符串，而是由 `_expected_demo_audit_baseline` 调用实际 `build_plan`/`build_reservation_plan`/`validate_reservation_plan` 计算并断言各组成项（5/216/35/10000/800/60/4）、基础 256、预约 10864 与总数 11120，并核对文档包含由计算得到的数值且不再含错误值、保留隔离事务中真实审计增量与回滚验证。已批准计划与 round-01/round-02 历史证据保持原样。
- 三、旧测试全局空审计依赖修复：`test_admin.py::test_real_db_admin_context_transaction_local_and_no_audit_writes` 不再断言 `audit_logs` 全表为 0；测试前插入一条带唯一标记的合法既有审计基线行形成非零基线，断言测试前后目标操作者（42/43）无新增、总审计增量为 0、既有审计行集合逐行不变且基线行完整保留，结束时仅按精确审计主键清理该夹具行。核查其他后端测试与数据库脚本：夹具快照均为相对基线比较，清理仅按明确归属对象/操作者/唯一标记/精确主键；`baseline.sql` A05 不计 `operator_id` 为 NULL 的孤儿引用；无其他依赖 `audit_logs` 全局为空的通用断言。
- 文档与测试辅助同步：`database/README.md` 补充通用测试不得依赖全局空审计表与清理归属边界；`docs/design.md`、`docs/data-dictionary.md`、`README.md` 同步 11120 预期基线组成与披露。

## 实测结果

- 后端完整回归 118 passed（108 项既有测试全部保留且未删除、未跳过、未弱化业务断言；新增 1 项隔离反例后共 10 项 audit 测试），耗时 258.04s；目标真实数据库证据 18 passed（45.61s），日志明确显示 `test_fixture_cleanup_preserves_other_session_audit_rows PASSED` 与 `test_real_db_admin_context_transaction_local_and_no_audit_writes PASSED`。
- 真实数据库：`psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/06_triggers.sql` 重复应用退出码 0，正式 10 个触发器（既有 3 + 7 审计）与 3 个函数保留；`database/tests/integrity.sql` 退出码 0、`A03 A04 integrity checks passed`、残留计数 0 0 0；`database/examples/baseline.sql` 输出 `a05 = PASS` 且 5 类异常模拟 `matches_expected=t`。
- 最终测试库核对：九表 users=302、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000（BOOKED 300/CHECKED_IN 100/COMPLETED 8000/CANCELLED 800/NO_SHOW 800）、violations=800、audit_logs=0、sessions=0；受限用户 60；正式触发器 10 个；`proname LIKE 'm62%'` 0、`tgname LIKE 'm62%'` 0、`relname LIKE 'm62%'` 序列 0、`m62%` 临时用户与 `M62%` 临时房间 0；序列仅正常前进未重置；回环 uvicorn/Vite 已停止，8000/5173 无监听。
- 隔离反例结果：独立连接产生的合法审计行在 `_cleanup(scenario)` 后按全部字段逐列比对与清理前完全一致且业务房间仍存在；本测试夹具审计与业务行已清理；随后独立夹具仅删除自身房间与表名+record_id 精确审计行并核对无残留。
- 全新初始化审计基线计算：生成器 `build_plan` 产出 5 房/216 座/302 账号，`build_reservation_plan` + `validate_reservation_plan` 产出 10000 预约（COMPLETED 8000/CANCELLED 800/NO_SHOW 800/BOOKED 300/CHECKED_IN 100）、800 违约、受限 60、维修座位 4；按触发器覆盖（users 仅 UPDATE restricted_until）得基础 256 + 预约 10864 = 11120。**披露：未获授权清空现有测试库、重新导入演示数据或创建其他数据库，未执行真实全新空库重建；11120 属于按现有生成规则与触发器覆盖离线计算的预期基线，不是真实全量导入实测结果；兼容性由静态核对、隔离事务夹具、导入路径测试与回滚演练验证。**
- 回环 API 联调：临时测试档案 uvicorn 8000 真实 HTTP 验证匿名 401、学生 403、管理员登录 200、管理维护 200、学生预约 201、按用户范围系统结算 1 条 NO_SHOW；审计查询 ADMIN/SYSTEM 字段与原因正确，违约查询按 reservation_id 返回 1 条最小学生标识与业务时间 `2027-01-01T10:15:00+08:00`；非法表名与 `to=9999-12-31` 返回 422 `VALIDATION_ERROR`；响应无 `scrypt$`/`token_hash`/`password_hash`，未输出 Cookie 或令牌；精确清理后 demo 基线九表计数完全恢复（`demo_baseline_restored=true`）。

## UI 联调

本轮未修改前端，仍按 Harness 必测 `ui` 执行既有页面只读真实烟测。通过临时回环 Vite 5173（代理 `/api` 到测试档案 uvicorn 8000）与真实 ego-browser，使用唯一标记临时管理员/学生账号：

1. 管理员登录后进入既有 `/pending` 占位页，显示“管理端即将开放”，1440×900 下 innerWidth=1440、scrollWidth=1440、无横向溢出；点击退出登录返回登录页。
2. 学生登录后进入 `/home`，加载既有演示自习室（hasRooms=true）；桌面 1440×900 与移动 390×844 均无横向溢出，移动端底部导航文字“首页探索空间我的预约”，Page 错误事件 errorEvents=0。
3. 保存三张真实 PNG 并核对 IHDR：`admin-pending-1440.png` 1440×900、`student-home-1440.png` 1440×900、`student-home-390.png` 390×844；脱敏交互与结果见 `logs/audit-ui.txt`。
4. 清理临时账号与会话后 remaining=0、audit_logs=0；停止本次回环进程，未清理全局浏览器数据，未修改演示账号或演示数据。

## 回归与风险

- 完整后端 118 passed；前端 20 套件 101 项 101 pass / 0 fail；Harness `static`、`build`、`regression` 全部 PASS。
- 清理边界：所有审计清理均按明确归属的临时业务对象、临时操作者、精确审计主键或表名+record_id 精确键执行；删除被测试删除对象（如临时违约/预约/闭馆/计划）的审计行时，通过显式登记的表名+record_id 精确键或业务引用归属完成，不依赖 ID 范围、时间范围、全表范围或宽泛原因文本；跨会话独立审计行保留反例通过。
- 基线通用性：夹具快照为相对基线比较，`test_admin` 上下文隔离用例在非零既有审计基线下通过；在全新导入演示数据产生 11120 条既有审计的合法基线上，通用断言不依赖全局空审计表；当前测试库仍要求清理后无临时审计残留并核对九表与演示快照一致。
- 未覆盖与披露：未执行真实全新空库重建（未获授权清库、重新导入或建库）；11120 为离线计算的预期基线而非真实全量导入实测；M6.2 不改前端，UI 仅既有占位页与首页只读烟测，管理界面、审计展示界面与 M7 统计留待后续任务。
- 历史材料：round-01、round-02 全部证据未原地修改；已批准计划文本中的历史算错表述未改写，由本轮返工记录与当前文档/报告口径明确修正为 11120。

## 用户复验

1. 在项目根目录设置临时 `PGPASSWORD` 与 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test`，在 `backend/` 运行 `../.venv/Scripts/python.exe -m pytest -q`，预期 118 passed（含 `test_fixture_cleanup_preserves_other_session_audit_rows`）。
2. 在项目根目录运行 `psql -X -v ON_ERROR_STOP=1 -1 -h 127.0.0.1 -d quietseat_test -f database/06_triggers.sql` 可重复执行；`database/tests/integrity.sql` 退出码 0 且残留计数 0 0 0；`database/examples/baseline.sql` 输出 `a05 = PASS`。
3. 运行 `npm.cmd --cache .cache/npm --prefix frontend test` 预期 20 套件 101 项通过；`npm.cmd --cache .cache/npm --prefix frontend run build` 通过。
4. 核对 `docs/tasks/active/M6.2/evidence/round-03/` 中 results.json、report.md、logs/audit-db.txt、logs/audit-api.txt、logs/audit-ui.txt、logs/frontend-tests.txt 与三张 PNG，确认 11120 预期基线组成与披露、清理归属边界、测试库九表与 audit_logs=0 基线、正式 10 触发器与无临时对象残留。
