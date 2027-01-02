# 本轮验收（round-03）

## 环境与变更

本轮为 M8.2 在 round-01 复核驳回后的限定返工最终轮次；round-01（初版验收轮）与 round-02（因早先红测失败轮保留现场导致既有 admin 日期计数失败）证据均原样保留。变更仅限 `backend/tests/test_transactions.py`、`README.md`、`docs/design.md` 与本任务材料；未修改生产业务代码、异常处理、API 契约、正式数据库结构/约束/索引/函数/触发器、前端、Harness、Hooks、依赖或 M8.1 已归档源码。`.cache` 临时回环辅助脚本已删除。凭据仅临时环境变量。

真实数据库仅操作 `127.0.0.1:5432/quietseat_test`；运行前与最终实际基线保持 `users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10002、violations=801、audit_logs=5、sessions=1`，用户人工体验数据与会话未改动。

## 实测结果

### 1. round-01 复核两项阻塞返工

- **清理归属越界**：先以现有实现复现执行路径反例——另一临时用户在本次临时房间座位 A01 上通过正常服务产生合法预约与审计后，原主清理将其一并删除（`external_reservation_exists=0`、`external_audit_exists=0`，RED_REPRODUCED=True；随后恢复基线）。修复后：夹具创建捕获精确归属清单（用户、房间、2 座位、7 周计划、10 条夹具审计主键）与预期会话数；测试新增预约/创建审计在 201 后立即按精确 operator/reason/record 登记主键；`_cleanup` 不再使用宽泛 OR 条件认领或 `fixture_record_ids/purge_audit_logs` 辅助清理，而是在同一事务中锁定本次用户/房间/座位/预约/计划/闭馆，查询实际关联预约、违约、座位、周计划、闭馆、会话数及关联审计，复用 M8.1 纯函数 `concurrency_checks.ownership_conflicts` 并逐条核验审计字段归属（夹具审计 operator 为空/INSERT/原因测试夹具/所属对象键；生成审计 operator 属于本夹具学生/INSERT/reservations/record_id 属于本次预约/原因学生创建预约），任何未登记或无法证明归属的外部关联记录立即回滚并保留现场。
- **共享资源反例（新增）**：`test_shared_seat_external_reservation_blocks_main_cleanup_and_recovers` 中另一临时用户在本次临时房间座位 A01 创建合法预约与审计；主清理抛出 `CleanupOwnershipError`（冲突含 `unregistered reservations` 与 `reservation ... outside owned users/seats`）并回滚，外部预约/审计、主夹具用户/房间/10 条夹具审计均保持完整（`shared_cleanup_blocked`）；随后外部夹具按自身归属（声明 `shared_seat_ids`）清理自身预约与审计且不删除主座位，再恢复主夹具清理，最终残留 0（`shared_cleanup_recovered`）。既有独立房间跨会话保护测试保留并通过（`cleanup_preservation`）。
- **清理前置条件与 DDL 残留**：`_cleanup_preconditions` 要求目标已验证、已跟踪主事务 PID 全部结束且无锁、无保留标记；受控测试验证 preserve/target/unsettled/DDL 四类阻断且安全状态允许（`cleanup_preconditions_controlled`）；`_drop_injected_ddl` 不再仅按名称正则删除，残留函数须 `prosrc` 含唯一标记与 `check_violation`、触发器须位于 audit_logs 且定义/函数源码含唯一标记方可精确删除，否则抛出归属错误阻止清理；正常路径仍依靠事务回滚撤销（实测 0 残留）。
- **严格目标守卫**：复用 M8.1 `validate_target` 建立 `validate_target_values`/`parse_target_config`/`strict_target_config`/`assert_target_ready`；首次写入、夹具创建、清理、外部夹具、测试 DDL、所有独立观察/清理连接及 psql 摘要（先核对 psql 实际连接库/地址/端口与配置一致）均严格限定 `127.0.0.1:5432/quietseat_test`。受控正反例覆盖 8 类非法值（其他库、非回环、端口 5433、::1、空库/空地址/空端口、字符串端口）与 7 类非法 URL（含 5433、10.0.0.5、其他库、缺失端口、::1、缺失库名、非法 URL），全部拒绝且不连接非法目标（`strict_target_guard`）。

### 2. T01～T05 完整重新验证（9 项测试全部通过）

定向执行 `9 passed in 18.14s`（`manual/m82-transactions.txt`）。既有 6 项测试能力全部保留，仅增强登记与清理保护，未删除或放宽断言：

| 实验 | 实际结果 |
|---|---|
| T01 正常提交 | ASGI 201 后新独立只读 `REPEATABLE READ` 连接见 1 条 BOOKED 预约与 1 条创建审计（字段/归属/白名单正确）；真实 TCP 回环 uvicorn 登录 200、创建 201 并独立连接核对 1/1（`T01_loopback_tcp`）；会话 1、违约 0 |
| T02 INSERT 前故障 | 命中 `before_insert` 并抛 `InjectedTransactionFailure`；服务层原样传播；ASGI（进程内非 TCP，`raise_app_exceptions=False`）500 不含 token/Traceback；独立新连接预约/审计/范围 0、会话 1、无过期货副作用；T05 同键重订 201 且独立见 1/1 |
| T03 INSERT 后提交前故障 | 同一未提交主事务内预约 1/审计 1 字段正确、状态 `INTRANS`、主事务 `read committed`；独立观察连接不同 PID、`read committed`、提交前 0/0/0；服务层原样传播与 ASGI 500 分别验证；回滚后全新 RR 连接（不同 PID）0/0；序列 `reservations_id_seq` 前进未重置；T05 重订 201 见 1/1 |
| T04 审计触发器失败 | 同一主事务内严格目标守卫与名称不存在、事务局部 `lock_timeout=3s`/`statement_timeout=10s`、唯一测试函数与 `BEFORE INSERT ON audit_logs` 触发器创建后事务内可见且 `INTRANS`；捕获原始 CheckViolation（SQLSTATE=23514、唯一标记、目标来源）；未命中成功分支抛 `FaultNotTriggered`；服务层转换 `ReservationValidationError`（422 `INVALID_RESERVATION` 通用消息）；ASGI 422 仅 `{code,message}`，不泄漏 SQLSTATE/23514/check_violation/psycopg/Traceback/对象名/标记；独立新连接 0/1；回滚后 DDL 0 残留、正式触发器 10/视图 4、对象摘要一致、主 PID 已收尾；T05 重订 201 见 1/1 |
| T05 各路径恢复 | T02、T03、T04 各自回滚后分别同用户同座同段重订 201，各自新快照独立核验 1 条有效预约与 1 条创建审计 |

### 3. 事务/连接边界、独立观察与测试 DDL

鉴权只读事务、按需过期独立提交事务、主预约事务、夹具/清理独立事务边界延续前轮结论；T03 主事务与观察连接、回滚后新连接均记录不同 PID/隔离级别/阶段；终局不复用旧快照；T04 测试 DDL 随正式事务回滚撤销，残留时须证明归属；序列前进视为允许项不判失败。

### 4. 错误候选与严格守卫有效性

受控错误候选测试继续拒绝预约/审计残留、故障未命中、注入点未命中却提交、异常吞掉/错误转换、T04 非目标故障、同连接对账、旧快照误判、序列重置、审计归属错误、边界副作用、DDL 残留与正式清单变化；新增严格目标守卫 8 值/7 URL 拒绝与清理前置条件 4 类阻断正反例，全部通过。

### 5. 数据库最终一致性与清理结果

每轮夹具前后核对九表计数、序列仅前进、正式触发器 10 个/视图 4 个与 `views_digest.sql` 稳定摘要（`stable_match=true`、`sequences_not_reset=true`、`counts_match=true`）；精确清理删除计数与清理触发 DELETE 审计数量一致（夹具 10 条夹具审计 + 生成审计 1 条 + 清理触发 11 条，或纯夹具 10+10），对象与审计残留 0；共享座位反例验证主清理阻断保留与外部自身清理恢复；最终实际基线 `302/5/216/35/10002/801/5/1`。

### 6. 历史能力复用与已知局限

复用 M6.2 故障注入与审计上下文、M8.1 `concurrency_checks.validate_target` 与 `ownership_conflicts` 纯函数、清理锁定前置与摘要比较；未复制并发实验框架，tests 仅复用两个纯函数与摘要解析。已知局限：自动化故障注入 API 使用 ASGI 进程内响应层证据（`raise_app_exceptions=False`）而非 TCP；真实 TCP 仅 T01 回环补充；不宣称生产故障注入或性能；超级权限对抗、跨主机/多实例不覆盖。

### 7. 可直接用于课程报告与答辩的结论

1. 预约创建与审计触发器在正常提交时原子同时可见；INSERT 前故障、INSERT 与审计已生成提交前故障、审计触发器失败三种路径均整单回滚、无部分提交，同键可立即重订成功。
2. 同事务内可见性 + 独立连接不可见 + 回滚后新连接零新增三重证据排除“未执行/旧快照”假通过；序列前进不是回滚失败。
3. 审计触发器失败由正式服务统一转换为 422 `INVALID_RESERVATION`，API 不泄漏数据库内部异常与测试对象；回滚同时撤销事务内测试 DDL，正式对象与摘要保持不变。
4. 清理必须基于精确归属与字段核验；仅凭临时房间/座位/用户关联认领会误删外部合法记录，共享座位反例证明主清理能阻断保留并由外部自身归属清理恢复。

## UI 联调

本项无 ui 必测项，未修改前端页面、路由或 API 契约，未启动浏览器联调；前端 162 项测试、`vue-tsc --noEmit` 与 Vite 生产构建在 regression 中通过。

## 回归与风险

- round-02 失败与恢复：round-02 中既有 admin 日期计数测试失败，根因为早先红测失败轮按清理保护保留的夹具 `m82sbd6c72db` 仍存在（验证了未登记审计归属会阻止清理）；已按精确归属（10 条夹具审计 + 1 条生成审计 + 1 条预约 + 1 条会话 + 精确对象）恢复基线，并增强 T01～T04 在 201 后立即登记创建审计，保证普通失败也可安全清理；round-02 证据保留。
- round-03 Harness 实测：`static` PASS（228ms）；`regression` PASS（286484ms），后端 139 passed（130 既有 + 9 新增，280.28s）、前端 162 pass/0 fail、`vue-tsc --noEmit` 与 Vite 构建通过（1.29s）；M8.1 44+14=58 项专项独立通过（`manual/m82-m81-tests.txt`）；定向事务 9 项通过；真实 TCP 回环 T01 通过；无新增依赖或锁文件变化。
- 人工证据：`manual/m82-transactions.txt`、`manual/m82-api.txt`、`manual/m82-db.txt`、`manual/m82-loopback.txt`、`manual/m82-m81-tests.txt` 与 `manual/external.json`；自动清单未手工改写。
- 剩余风险：既有测试其他全局假设、ASGI 与 TCP 边界、超级权限对抗不在本项范围；T04 若发现必须独立提交测试 DDL 或修改生产代码应停止报告（本轮未发生）；用户数据与会话保持基线，未授权 accept/commit/push/merge 或进入 M8.3。

## 用户复验

1. 在 `backend/` 临时提供 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test` 与 `PGPASSWORD` 后运行 `..\.venv\Scripts\python.exe -m pytest -q -s tests/test_transactions.py`，预期 9 passed 并输出 T01～T05、共享资源阻断/恢复、严格守卫、清理前置条件与清理摘要的 M82_EVIDENCE 行。
2. 运行 `python -m unittest discover -s scripts -p "test_concurrency_checks.py"` 与 `-p "test_concurrency_runner.py"`，预期 44/14 通过。
3. 完整 `pytest -q` 预期 139 passed；前端预期 162 pass；`python scripts/check_project.py` 通过。
4. 核对 `docs/tasks/active/M8.2/evidence/round-03/` 的 `results.json`、`report.md`、`logs/static.txt`、`logs/regression.txt`、`manual/m82-*.txt`、`manual/external.json`，并只读核对九表基线（users=302、reservations=10002、violations=801、audit_logs=5、sessions=1）与正式触发器 10/视图 4 未变。
