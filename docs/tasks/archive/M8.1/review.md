# 代码审查

## 差异范围

- 新增：`scripts/concurrency_checks.py`（纯函数判定器：并发度量、场景策略、锁证据、摘要比较、`ownership_conflicts` 归属分类）、`scripts/test_concurrency.py`（真实并发实验、机制锁等待、独立对账、清理前置条件、归属核验清理、共享对象反例、结构化报告）、`scripts/test_concurrency_checks.py`（44 项判定器错误候选与正例）、`scripts/test_concurrency_runner.py`（14 项实际执行路径受控测试，纯替身不连库）。
- 文档：`README.md`、`docs/design.md` 增加 M8.1 用法、证据、清理前置条件与归属核验说明。
- 限定测试修订（用户批准方案一）：仅 `backend/tests/test_admin.py::test_real_db_admin_date_query_bounds_and_calendar_edges` 与 `backend/tests/test_audit.py::test_admin_audit_and_violation_readonly_api` 两函数内部夹具、查询参数、预期值与断言；其余历史测试、生产业务实现、SQL/DDL、前端、Harness/Hooks、依赖未改。
- 返工（round-03 复核驳回后）：修复异常路径清理保护与共享业务对象清理归属风险；round-01～round-04 失败证据与正式报告原样保留。

## 审查结论与风险

- **风险：** 验证系统无法抵抗同时拥有数据库超级权限并直接改写审计/对象的行为；黑盒轮次短暂锁等待采样仅作辅助观测，数据库锁竞争由受控机制层精确 PID 证明；耗时不是性能结论，不宣称吞吐量、并发容量或 SLA；未验证跨主机/多实例、长时压测或绕过服务的直接 SQL。
- **风险：** 既有测试仍可能存在其他全局假设，未来出现新的用户手工数据可能再次暴露，需后续授权处理，本轮不扩大范围。
- **风险：** 清理归属核验依赖 manifest 记录与数据库锁定窗口；若外部进程被强制中断，现场以 `preserved` 保留并需按 manifest 与归属核验规则恢复；round-04 已验证该路径不会误删数据。
- **处置：** 新增统一 `cleanup_gate` / `require_settled` / `recover_unclosed` 前置条件（连接归属不明、settled=false、线程存活、后端残留、无法验证状态均阻止清理并标记 preserved）；清理改为锁定后分类核验夹具创建、请求/受控产生与外部关联对象及精确审计主键，未登记外部关联回滚并返回非零；新增共享临时座位外部预约反例与实际执行路径测试；普通断言失败在满足条件时仍精确清理。两项历史测试修订保持既有精确断言，未放宽或跳过。
- **未覆盖：** 无 ui 必测且未改前端/API 契约，未做真实浏览器联调；未执行用户验收、commit、push、merge 或 M8.2；用户人工体验数据、会话、预约、违约与审计全程保护，实际基线前后一致。

## 人工复核依据

- AC01：对照 `backend/app/api/reservations.py`、`services/reservations.py`、`repositories/reservations.py`、`services/expiry.py`、`services/audit.py`、`repositories/audit.py`、`database.py` 与 `database/01_schema.sql`、`02_constraints.sql`、`05_functions.sql`、`06_triggers.sql` 核对机制说明：鉴权独立事务、按需过期独立事务、主事务 READ COMMITTED、`users FOR UPDATE → study_rooms FOR SHARE → seats FOR SHARE`、额度依赖用户行锁与锁后重读、两条部分排斥约束与约束名映射、审计同事务与固定原因、响应不含 `user_id`、`now` 单次采样；未修改任何策略。
- AC02：核对 `manual/m81-api.txt`/`manual/m81-db.txt` C01 5 轮：屏障 20/20、最大在途 20、重叠比例 1.0、发送跨度 0.629～3.609ms；每轮 1×201、19×409 `SEAT_TIME_CONFLICT`，库内 1 条有效、1 条创建审计、失败无残留；阈值与计算在实施前固定于判定器与单元测试。
- AC03：核对 C02 5 轮：两会话独立登录与连接、最大在途 2、比例 1.0、跨度 0.077～0.114ms，1×201、1×409 `USER_TIME_CONFLICT`，仅 1 条有效、无重叠、无多余审计。
- AC04：核对 C03 5 轮：合法 7 小时前置（3+3+1，单段 ≤4 小时、不重叠、开放时段）、并发两条不重叠 1 小时，1×201、1×409 `DAILY_QUOTA_EXCEEDED`，独立 SQL 计算当日恰 480 分钟，无 9 小时，失败码与无对应行双重确认。
- AC05：核对 C04 5 轮 5×201、最大在途 5/比例 1.0；C05 相邻时段 5 轮均 2×201 且库内两条相邻无重叠；C06 5 轮并发 1×201、1×409 且并发与顺序重复均为 `SEAT_TIME_CONFLICT`（属于允许集合），最终 1 条有效与 1 条创建审计，无幂等键表述。
- AC06：核对 `manual/m81-db.txt` 机制观测：B01/B02/B03 各 3 轮均证明 waiter/blocker PID 精确匹配、`wait_event_type=Lock`、`wait_event=transactionid`、`locktype=transactionid`、`mode=ShareLock`、relation 为空被允许；B04/B05A/B05B 各 3 轮均在持有事务仍打开时返回 201 且无目标等待；显式锁序与无关锁等待反例在测试中被验证。
- AC07：核对独立连接对账与审计分类：响应字段集合不含 `user_id`，归属按会话身份、参与者映射与库行 `user_id` 核对；夹具、竞争新增（固定原因 `学生创建预约`）与清理触发审计分别核算；`manual/m81-judge-tests.txt` 显示判定器 44 项 + 执行路径 14 项全部通过，覆盖 E1～E6、E5a～E5d、响应契约/映射、残留写入、机制锁序、清理门禁各异常路径、外层恢复不绕过保留、普通断言失败安全清理与归属分类反例。
- AC08：核对清理与隔离：写入前目标守卫正反例阻塞退出码 2；非敏感归属清单显式区分三类对象并记录夹具/生成审计主键、预期会话数、提交结果、未知请求、清理进度与保留依据；`cleanup_owned` 先锁定本次对象再核验关联预约、违约、座位、周计划、闭馆、会话数与审计主键，未登记或无法证明归属即回滚保留并返回非零；共享临时座位外部预约反例 `ownership_counterexample=PASS`（冲突含未登记预约 31168，主清理被阻断且外部预约/审计与主夹具保留，外部自身归属清理后主夹具正常清理）；独立他会话保留 `preserved=true`；清理触发 DELETE 审计共 929 条精确计数并移除；提交前复核并发窗口残留；`views_digest` 稳定段一致、序列仅前进、前后计数一致。
- AC09：核对报告与退出码：`report.json`、`manual/m81-api.txt`、`manual/m81-run.txt` 含全部要求字段与汇总，含三层并发与锁证据、异常轮与保留现场记录、共享归属反例、清理证明与局限；全通过退出码 0，低于轮数/失败/阻塞返回非零，无凭据输出。
- AC10：核对 Harness `static` PASS、`regression` PASS：`logs/regression.txt` 显示前端 162 pass/0 fail、后端 130 passed（204.90s）、`vue-tsc --noEmit` 与 Vite 构建成功；无新增依赖或锁文件变化；除授权两测试函数外未改生产/SQL/Harness/Hooks/前端；无 UI 必测；未进入 M8.2，未自行提交推送。
- AC11：核对限定测试修订（round-03 已认可，本轮未再改动测试文件）：日期测试限定 `room_id` 与精确预约 id 并含跨房间同日/跨年/下一日干扰反例；审计分页使用唯一 `record_id` 5 条夹具（含同时间戳 `id DESC`）与干扰行，精确断言 total/分页/顺序/越界/日期过滤；违约审计按精确 `record_id` 与夹具用户/日期断言并含独立 SYSTEM 违约干扰；验证强度未降低、无断言放宽或跳过；round-05 证据 `results.json`、`report.md`、`logs/static.txt`、`logs/regression.txt`、`manual/*` 与 `manual/external.json` 完整，round-01～round-04 证据未改。
