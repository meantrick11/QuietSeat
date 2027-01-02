# 本轮验收（round-01）

## 环境与变更

本轮在 `feat/m8.2-transaction-atomicity`（基线 `develop 3a05cf7`，M8.1 已归档）执行 M8.2 事务原子性与故障注入实验。变更仅新增 `backend/tests/test_transactions.py`，同步 `README.md`、`docs/design.md` 与本任务材料；未修改生产业务代码、异常处理、API 契约、正式数据库结构/约束/索引/函数/触发器、前端、Harness、Hooks、依赖或既有历史测试。`.cache` 下临时回环辅助脚本已删除，不进入提交。凭据仅通过运行时临时环境变量使用。

真实数据库仅操作 `127.0.0.1:5432/quietseat_test`，实际合法基线保持 `users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10002、violations=801、audit_logs=5、sessions=1`，用户人工体验数据与会话未改动；所有夹具按唯一标记创建并按精确归属与审计主键清理。

## 实测结果

### 1. T01～T05 实际执行结果

测试文件 `backend/tests/test_transactions.py` 共 6 项（T01、T02、T03、T04、受控错误候选、清理保留），定向执行 `6 passed in 11.02s`（`manual/m82-transactions.txt`、`manual/m82-api.txt`、`manual/m82-db.txt`）。

| 实验 | 实际结果 |
|---|---|
| T01 正常提交 | ASGI 真实登录与 POST 返回 201，`status=BOOKED`、响应不含 `user_id`；提交后新建独立只读 `REPEATABLE READ` 连接（不同 backend PID）同时看到 1 条 BOOKED 预约与 1 条对应创建审计（operator 为夹具学生、operation INSERT、reason `学生创建预约`、record_id 精确对应、old_data 为 null、new_data 为白名单字段且值一致）；会话 1 条、违约 0、用户状态 ACTIVE/无限制 |
| T02 INSERT 前故障 | 包装器命中标记记录 backend PID 与阶段 `before_insert` 后抛 `InjectedTransactionFailure`，未执行原 INSERT；服务层直接调用精确捕获同类型异常且 token 匹配（未被转换/吞掉）；ASGI（`raise_app_exceptions=False`，进程内非 TCP）返回 500 且响应不含 token/Traceback；独立新连接确认预约 0、审计 0、目标范围 0、违约 0、用户状态不变、登录会话仍 1；随后 T05 重订 201 且独立新快照见预约 1 条与审计 1 条 |
| T03 INSERT 后、COMMIT 前故障 | 同一未提交主事务内调用原 INSERT 后：基础表查询证实预约 1 条（BOOKED、用户/座位/起止正确）与对应创建审计 1 条（字段/归属/白名单正确），事务状态 `INTRANS`、主事务隔离级别 `read committed`；提交前另一独立新连接（不同 PID、`read committed`）看到预约 0、审计 0、目标范围 0；抛 `InjectedTransactionFailure`（服务层原样传播；ASGI 500 响应层不含 token）由正式 `database.transaction` 回滚；回滚后全新独立连接（新事务快照、PID 不同于主事务与观察连接）确认预约 0、审计 0、违约 0、会话保持 1；`reservations_id_seq` 31418→31419 仅前进；随后 T05 重订 201，新快照见预约 1 条与审计 1 条 |
| T04 审计触发器失败 | 同一主事务内先核验 `current_database/host/port=quietseat_test/127.0.0.1/5432`、测试函数/触发器名称不存在，设置 `SET LOCAL lock_timeout='3s'`、`statement_timeout='10s'`，用生产连接创建唯一测试函数与 `BEFORE INSERT ON audit_logs` 触发器（WHEN 严格限定目标表/操作/operator_id/学生创建原因/夹具用户与座位），同事务内 `pg_proc/pg_trigger` 各 1、状态仍 `INTRANS`；原 INSERT 触发后包装器捕获原始 `CheckViolation`：SQLSTATE=`23514`、唯一标记命中、来源为本次测试触发器，记录非敏感信息后原样重抛；服务层按正式契约抛出 `ReservationValidationError`（`status_code=422`、`code=INVALID_RESERVATION`、通用消息不含标记/对象名）；ASGI API 返回 422 `{code:INVALID_RESERVATION, message:预约数据不符合约束}`，响应不含 SQLSTATE、23514、check_violation、CheckViolation、psycopg、Traceback、测试函数/触发器名称或故障标记；独立新连接确认预约 0、审计 0、违约 0、会话保持 1；回滚后全新连接确认测试函数/触发器 0 残留、正式触发器 10 个、正式视图 4 个、对象稳定摘要一致、主事务 PID 无残留活动事务/锁；随后 T05 重订 201 且新快照见预约 1 条与审计 1 条 |
| T05 各路径恢复 | T02、T03、T04 各自回滚后分别以相同用户、座位 A01 与 10:00～11:00 时段通过正常入口重订 201，**每条路径独立**使用新独立只读连接核验目标范围恰 1 条有效预约与 1 条创建审计（原因/operator/record_id 正确）；未以一个通用成功场景代替 |

### 2. 故障注入位置与命中证明

- T02 命中由包装器在调用原 `insert_reservation` 前记录 `hit`、backend PID、阶段并抛专属异常证明；若未命中则不会出现该异常/命中记录，测试失败。
- T03 命中由同一未提交事务内基础表查询预约与审计各 1 条、字段核对通过、另一独立连接不可见、事务状态 `INTRANS` 与专属异常共同证明。
- T04 命中由包装器在同一主事务内确认测试 DDL 可见、原 INSERT 抛出 `CheckViolation` 且 SQLSTATE=23514、唯一标记位于异常文本、来源为本次测试触发器共同证明；若触发器未命中而原 INSERT 成功，包装器主动抛出 `FaultNotTriggered` 造成回滚并判失败，阻止意外提交。SQLSTATE 正确但消息不含唯一标记或来源非目标夹具不判命中（受控错误候选 C6）。
- 仅测试代码使用 `pytest monkeypatch` 包装仓储，无生产故障参数、环境变量旁路、调试接口或测试后门。

### 3. 数据库事务与连接边界

鉴权只读事务与按需过期结算事务均在主预约事务之前以独立连接/独立提交执行，T01～T05 夹具预约均为未来时段，独立查询确认无过期结算副作用且登录会话跨失败保留；主预约事务内按 `users FOR UPDATE → rooms/seat FOR SHARE → 校验 → INSERT → AFTER INSERT 审计 → COMMIT/ROLLBACK` 执行，异常由 `database.transaction` 回滚并关闭连接；夹具创建/清理为独立 SYSTEM 事务；`reservations_id_seq`、`audit_logs_id_seq` 等序列前进不可回滚，测试单列为允许项且不重置。

### 4. 提交前后独立观察与快照

T03 记录主事务 PID、`read committed` 隔离级别、阶段 `INTRANS`、同事务内可见的预约/审计 id；独立观察连接记录不同 backend PID、隔离级别与提交前不可见结果（0/0/0）；回滚后终局使用全新连接与新事务快照核对 0/0（不复用旧 `REPEATABLE READ` 快照），T01/T05 提交后同样使用新连接核对。错误候选专门验证同连接对账与旧快照误判会被判定器拒绝。

### 5. 审计原子性与测试 DDL 回滚

T02/T03/T04 失败后预约与对应创建审计均无新增，无部分提交、无多余审计或违约；T04 测试函数与触发器在同一主事务内创建，随正式事务回滚撤销，从未独立提交或持久化；回滚后新连接验证对象 0 残留、正式触发器仍 10 个、正式视图 4 个、对象稳定摘要与测试前一致、主事务 PID 完成收尾，无锁/未结束事务残留。

### 6. 序列变化与稳定摘要

各失败场景序列仅前进（如 T03 31418→31419）且未重置，按允许项处理；每个 `scenario` 夹具前后核对九表计数、8 序列仅前进、正式触发器/视图清单与 `views_digest.sql` 稳定摘要完全一致（`stable_match=true`、`sequences_not_reset=true`、`counts_match=true`）；定向测试与回环证据均恢复实际基线，无对象或审计残留。

### 7. 错误候选有效性

`test_atomicity_oracle_error_candidates_controlled` 使用受控输入（不连接数据库）验证判定器 `evaluate_atomicity_observation`：正例通过；拒绝预约残留、审计残留、故障未命中、注入点未命中却意外提交、异常吞掉、异常错误转换（服务类型/状态/码错误）、服务层泄漏标记、API 状态/业务码错误、API 泄漏内部信息、T04 非目标故障或 SQLSTATE 不符、同连接对账、旧快照复用、审计字段/归属错误、序列重置、认证会话丢失、过期货边界副作用、测试 DDL 残留、正式清单变化；序列前进本身不判错。实际 DB 测试亦调用同一判定器核对终局观察，验证强度未降低。

### 8. 历史能力复用与已知局限

复用 M6.2 事务内临时故障触发器注入经验、`audit_helpers` 精确归属清理、`test_reservations_api` ASGI 与夹具模式、`test_database` 事务边界测试、M8.1 `views_digest` 摘要与清理保护思想；未重复实现 M6.2 管理维护原子性用例。已知局限：自动化故障注入 API 响应使用 `httpx.ASGITransport(raise_app_exceptions=False)` 进程内调用真实 FastAPI 与真实 PostgreSQL，仅证明 HTTP 响应层而非真实 TCP 网络联调；T01 另以 `127.0.0.1` 真实 uvicorn TCP 回环补充 201 与独立连接核对（`manual/m82-loopback.txt`）；不宣称生产故障注入能力或性能结论；未验证跨主机/多实例或同时拥有数据库超级权限直接改写数据的对抗场景。

### 9. 可直接用于课程报告与答辩的实验结论

1. 预约创建在正常提交时预约行与创建审计原子同时可见；在 INSERT 前故障、INSERT 与审计已生成但提交前故障、审计触发器失败三种路径中，预约与审计均整体回滚、无部分提交，同用户同座同段可立即重新预约成功。
2. 同事务内可见性证明故障确已执行到目标位置，另一独立连接不可见与回滚后新连接零新增共同排除“未执行/旧快照”假通过。
3. 审计触发器失败被正式服务转换为统一的 422 `INVALID_RESERVATION`，API 不泄漏 SQLSTATE、数据库异常文本或测试对象；回滚同时撤销事务内测试 DDL，正式触发器/视图/摘要保持不变。
4. 序列前进属于数据库正常独立副作用，不是事务回滚失败；主预约事务与鉴权、按需过期、夹具/清理事务边界清楚，原子性判定仅针对主事务数据变更。

## UI 联调

本项无 ui 必测项，未修改前端页面、路由或 API 契约，未启动浏览器联调；前端 162 项测试、`vue-tsc --noEmit` 与 Vite 生产构建在 regression 中通过。

## 回归与风险

- Harness 原生 `static` PASS（231ms）、`regression` PASS（224397ms）：`logs/regression.txt` 显示后端 136 passed（原有 130 项 + 新增 6 项，218.50s）、前端 162 pass/0 fail、`vue-tsc --noEmit` 与 Vite 构建通过（1.30s）；无新增依赖或锁文件变化。
- M8.1 已归档 58 项并发专项测试独立复核通过：44 项判定器 + 14 项执行路径（`manual/m82-m81-tests.txt`）。
- 人工证据：`manual/m82-transactions.txt`（完整定向 pytest 输出）、`manual/m82-loopback.txt`（真实 TCP T01）、`manual/m82-api.txt`、`manual/m82-db.txt`、`manual/m82-m81-tests.txt` 与 `manual/external.json`；自动清单未手工改写。
- 风险：既有测试其他全局假设、ASGI 与 TCP 边界、黑盒/对抗性数据库权限不在本项证明范围；T04 DDL 依赖事务回滚，若发现必须独立提交或修改生产代码应停止报告（本轮未发生）；用户人工体验数据与会话保持基线，未授权 accept/commit/push/merge 或进入 M8.3。

## 用户复验

1. 在 `backend/` 临时提供 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test` 与 `PGPASSWORD` 后运行 `..\.venv\Scripts\python.exe -m pytest -q -s tests/test_transactions.py`，预期 6 passed，并输出各 T01～T05 的 M82_EVIDENCE 行、清理摘要 stable_match=true。
2. 运行 `python -m unittest discover -s scripts -p "test_concurrency_checks.py"` 与 `-p "test_concurrency_runner.py"`，预期分别 Ran 44/14 tests OK。
3. 完整 `pytest -q` 预期 136 passed；前端 `npm.cmd --cache .cache/npm --prefix frontend run test` 预期 162 pass；工程 `python scripts/check_project.py` 通过。
4. 核对 `docs/tasks/active/M8.2/evidence/round-01/` 的 `results.json`、`report.md`、`logs/static.txt`、`logs/regression.txt`、`manual/m82-transactions.txt`、`manual/m82-api.txt`、`manual/m82-db.txt`、`manual/m82-loopback.txt`、`manual/m82-m81-tests.txt`、`manual/external.json`，并只读核对九表基线（users=302、reservations=10002、violations=801、audit_logs=5、sessions=1）与正式触发器 10/视图 4 未变。
