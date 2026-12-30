# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对 M6 交接条目 08～10、路线图、docs/design.md、database/01_schema.sql、06_triggers.sql、M6.1 服务与 108 项后端基线，冻结七表白名单、users 仅 restricted_until、sessions/audit_logs 不设触发器、三类事务上下文、room_id:weekday 记录键、只读审计/违约接口与双基线口径。
- [x] S02 先编写失败反例与正反测试 test_audit.py：缺失/空白/未知角色、角色与用户不匹配、SYSTEM 携带旧 operator_id、学生操作他人预约、非管理员空间维护、敏感哨兵、无变化与重复更新、状态守卫与审计失败回滚，初始运行失败后按最小实现修复。
- [x] S03 新增 test_audit.py 覆盖管理员维护、学生创建/取消/签到相关写入、系统结算、多行嵌套创建与复合键定位、连接复用切换管理员甲→乙→系统→学生与回滚泄漏、两管理员并发屏障隔离。
- [x] S04 新增演示导入路径兼容用例与生成器静态核对：无上下文写入被拒、bind_system_audit_context 在三个写事务内生效、原因“演示数据初始化”、注入失败整批回滚、生成规则/种子/数量/分布不变、基础预览无数据库。
- [x] S05 在 database/06_triggers.sql 追加 write_audit_log() 与七个幂等审计触发器：显式白名单 jsonb_build_object、UPDATE 仅变化字段、INSERT/DELETE 完整白名单、room_id:weekday 记录键、上下文校验与业务归属校验；在 quietseat_test 单事务安装成功（10 触发器、3 函数）。
- [x] S06 新增 repositories/audit.py（设置名、bind_actor、只读快照与审计 SQL）与 services/audit.py（上下文助手、参数校验、审计查询）；repositories/admin.py 委托 set_write_context/begin_read_snapshot，服务层复用管理校验助手，无循环依赖。
- [x] S07 接入管理写 ADMIN 委托、预约服务创建/取消/签到/提前结束事务内 STUDENT 本人上下文、过期服务 SYSTEM 空操作者与固定原因“系统过期结算”；审计查询只读事务不设置上下文。
- [x] S08 仅对 scripts/generate_demo_data.py 增加实际写事务内 SYSTEM 演示初始化上下文绑定，未改任何生成规则、随机种子、数量或分布，保留预览、空库检查、数据库隔离与注入失败整体回滚，无跳过审计或禁用触发器开关。
- [x] S09 适配历史测试夹具上下文与逻辑清理：test_admin/test_admin_concurrency/test_expiry/test_reservations/test_reservations_api/test_rooms/test_triggers 的临时写入绑定上下文并在删除用户前按夹具标识与本轮基线清理审计行；test_admin_concurrency 全表零断言改为按对象、操作者、record_id、operation 与前后基线核对（回滚管理员新增 0、学生预约新增 1 条正确审计、其他记录不变）；触发器清单更新为 10 个并保留 sessions/audit_logs 无触发器的负向断言；database/tests/integrity.sql 在回滚事务内绑定 SYSTEM 上下文。未删除、跳过或弱化原断言。
- [x] S10 实现管理端只读 GET /api/admin/audit-logs 与 GET /api/admin/violations：复用 require_admin、白名单筛选、上海日期闭区间与安全上界、同 REPEATABLE READ 快照、created_at DESC/id DESC 稳定分页、最小字段与 operator_role 推导、422 VALIDATION_ERROR。
- [x] S11 新增查询权限与脱敏测试：匿名/过期/停用 401 且鉴权先于参数、学生/受限学生 403、管理员 200、审计与违约筛选/分页/日期边界（含 00:00 与次日 00:00 排除、单边 from/to）、非法参数与 9999-12-31 返回 422、POST/PUT/PATCH/DELETE 405、响应无密码摘要/令牌/会话/堆栈。
- [x] S12 新增事务原子性与真实故障注入用例：管理员正常提交独立连接可见；业务与审计后主动抛错共同回滚；事务内临时函数/触发器使审计插入失败导致业务回滚且 pg_proc/pg_trigger 无残留；多行 UPDATE 中途失败使用事务内序列计数确认第二条审计失败后两行业务与审计零提交；另有多行重复座号整语句回滚。
- [x] S13 验证 DDL 幂等与失败回滚：psql 单事务连续两次应用 06_triggers.sql 成功且九表/触发器/函数/审计行数稳定；事务内重新应用后删除 audit_seats 并创建临时函数/触发器后 SELECT 1/0 失败，整体回滚恢复 audit_seats 且临时对象、序列无残留；init.sql 顺序保持 01/02/05/06。
- [x] S14 运行完整回归与框架测试：后端 117 passed（108 既有 + 9 新增，198.34s）；前端 20 套件 101 项通过；database/tests/integrity.sql 退出码 0 且测试记录回滚为 0 0 0；database/examples/baseline.sql 输出 a05 = PASS 与全部异常判定 matches_expected=t；静态检查通过。
- [x] S15 启动临时回环 uvicorn 测试档案与 Vite，真实 HTTP 验证匿名 401、学生 403、管理员 200、管理维护—学生预约—系统结算审计链与违约查询及 422；ego-browser 以临时管理员/学生真实登录完成退出登录、管理员 /pending 占位页与首页 /home 桌面 1440×900、移动 390×844 只读烟测，无横向溢出、无错误事件，保存三张真实 PNG 并核对尺寸；测试后清理临时账号、会话与辅助文件，停止本次回环进程。
- [x] S16 同步 database/README.md、docs/design.md、docs/data-dictionary.md 与 README.md 的审计白名单、上下文与归属、演示初始化兼容与 11116 条全新导入预期基线/当前 audit_logs=0 基线、DDL 安装/重跑/失败回滚、operator_role 历史局限、上下文可信边界、不承诺抵抗任意数据库权限与自由文本原则；核对差异与测试库基线，准备报告、证据与逐项人工复核依据后停在 ACCEPTANCE。

## 旧断言调整说明

- 夹具直接 SQL：新增审计触发器后，被审计表任何直接写入都要求合法上下文；各测试夹具在自身事务内绑定 SYSTEM/ADMIN/STUDENT 临时上下文，并在清理阶段按夹具用户/房间/座位/计划/闭馆/预约/违约标识与 operator_id 逆依赖删除临时审计行，删除用户前完成清理，保持 `audit_logs=0` 与九表计数基线。替代依据：test_audit 拒绝用例证明缺失上下文写入被拒，其余 108 项原业务断言保持不变。
- 并发原始连接：test_admin_concurrency 持有锁连接中的直接更新在原事务内绑定对应学生或管理员上下文；清理同时删除夹具记录与关联审计。
- 触发器清单：test_admin 与 test_triggers 由“仅三个既有触发器”更新为 10 个（既有 3 个 + 7 个审计触发器），新增 sessions/audit_logs 无任何触发器的负向断言，替代原“无审计触发器”检查。
- test_admin_concurrency 回滚断言：原“管理员维护回滚且学生预约成功后 audit_logs 全表为 0”在新语义下不再成立；改为记录操作前后基线，断言已回滚管理员操作与原因新增审计为 0、目标表/record_id/operation 无新增、唯一新增为成功学生预约的 INSERT 审计（operator=该学生、reason=学生创建预约、new_data 为预约白名单且含正确 user_id/seat_id/status）、原有基线审计行逐行不变、其他记录不受影响。
- integrity.sql：在回滚事务开头绑定 SYSTEM 上下文与独立原因“完整性测试夹具”，保持 A03/A04 断言与回滚语义不变。

## 轮次记录

- round-01：static/build/regression 采集通过，`test_audit.py` 共 9 项与全部 117 后端测试通过；采集后预检发现 `backend/tests/test_audit.py` 末尾多余空行，规范化后源码摘要变化，按流程 fail/retry 并以 round-02 重新采集。
- round-02：static/build/regression 重新采集通过（后端 117 passed in 224.05s），重新生成 audit-db 原始日志并导入 audit-db/audit-api/audit-ui/frontend-tests；API/UI/前端测试与 round-01 记录一致且产品代码未变，round-01 证据保留不覆盖。

## 限定返工记录（round-03）

- 返工一（审计清理越界）：删除 `test_audit.py` 夹具清理中的 `DELETE FROM audit_logs WHERE id > baseline`；增强 `audit_helpers.py::purge_audit_logs`，仅按明确归属的临时用户/房间/座位/周计划/闭馆/预约/违约业务对象、临时操作者 operator_id、精确审计主键 `audit_ids` 与表名+record_id 精确键（含唯一标记）删除；已核查全部后端测试与验证脚本无其他最大 ID、时间下界或全表范围审计清理（`test_database.py` 仅按唯一 marker 与精确主键清除本身测试行）。新增隔离反例 `test_fixture_cleanup_preserves_other_session_audit_rows`：独立连接以 SYSTEM 上下文创建带独立唯一标记的合法房间审计记录，执行当前夹具清理后本测试审计与业务行已清除、另一会话记录全部字段完整不变、其房间仍在；最后由该独立夹具仅清理自己的房间与精确审计行。另将演示导入回滚演练验证改为按临时业务对象与捕获的精确审计主键核对回滚后不存在，去掉按最大 ID 推断。
- 返工二（全新初始化审计基线）：核对生成器实际产出与触发器覆盖：基础阶段 study_rooms INSERT 5 + seats INSERT 216 + room_schedules INSERT 35 = 256（users 为 INSERT 不设审计触发）；预约阶段 reservations INSERT 10000 + violations INSERT 800 + users restricted_until UPDATE 60 + seats MAINTENANCE UPDATE 4 = 10864；完整预期审计总数为 11120（此前 11116 为算术错误）。已修正 `database/README.md`、`README.md`、`docs/design.md`、`docs/data-dictionary.md` 与当前任务报告口径，明确 11120 是离线按生成规则计算的预期基线、不是真实全量导入实测，并继续披露未执行真实全新空库重建。`test_audit.py` 不再直接断言仓库文档中的固定数字字符串，而是由 `_expected_demo_audit_baseline` 调用实际 `build_plan` / `build_reservation_plan` / `validate_reservation_plan` 计算并验证各组成（5/216/35/10000/800/60/4）、分阶段 256/10864 与总数 11120 及文档一致性，保留隔离事务内真实审计增量与回滚验证。已批准计划与 round-01/round-02 历史证据保持原样不改。
- 返工三（旧测试全局空审计依赖）：`test_admin.py::test_real_db_admin_context_transaction_local_and_no_audit_writes` 不再断言 `audit_logs` 全表为 0；测试前插入一条带唯一标记的合法既有审计基线行形成非零基线，断言测试前后目标操作者（42/43）无新增、审计增量 0、既有行集合逐行不变且基线行完整保留，结束时仅按精确审计主键清理该夹具行。核查其他后端测试与数据库脚本：夹具快照均为相对基线比较，清理仅按明确归属对象/操作者/唯一标记/精确主键；`baseline.sql` A05 不计 operator_id 为 NULL 孤儿；无其他全局空审计表前提。
- 验证：目标 `tests/test_audit.py` 10 项通过（新增隔离反例），完整后端 118 passed（108 既有 + 10 audit）；round-03 重新采集 static/build/regression、数据库/API/UI/前端测试证据并执行 preflight/verify/review；round-01、round-02 全部历史证据保留不覆盖。
