# 本轮验收（round-05）

## 环境与变更

本轮为 M8.1 在 round-03 复核驳回后的限定返工最终轮次；round-01（既有测试全局假设冲突）、round-02（端口关闭探测竞态）、round-03（异常清理保护与共享对象归属风险被驳回）、round-04（外部 PostgreSQL 进程被后台启动任务超时终止而触发保留现场）历史证据均原样保留。授权基线 `develop c65e0e3`，任务分支 `feat/m8.1-concurrency-lab`；真实数据库仅操作 `127.0.0.1:5432/quietseat_test`，实际合法基线 `users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10002、violations=801、audit_logs=5、sessions=1`（含用户人工体验数据，全程保护，未删除或修改）。

变更范围：新增 `scripts/test_concurrency.py`、`scripts/concurrency_checks.py`、`scripts/test_concurrency_checks.py`、`scripts/test_concurrency_runner.py`（执行路径受控测试）；同步 `README.md` 与 `docs/design.md`；按用户方案一限定修订 `backend/tests/test_admin.py::test_real_db_admin_date_query_bounds_and_calendar_edges` 与 `backend/tests/test_audit.py::test_admin_audit_and_violation_readonly_api` 两函数内部（历史测试文件内容自 round-03 起未再改动）；本轮返工仅修改实验脚本、判定器测试与文档。未修改生产业务实现、数据库结构/约束/触发器/索引、锁策略、隔离级别、前端、Harness、Hooks、依赖或其他历史测试函数。

返工内容（round-03 复核两项阻塞）：
- **异常路径清理保护**：新增 `PreserveRequired / OwnershipUnproven / CleanupBlocked / OwnershipConflict` 统一异常语义与 `cleanup_gate` 前置条件、`require_settled` 与 `recover_unclosed` 最外层门禁。连接归属无法证明、`settle_server` 返回 `settled=false`、工作线程未结束、目标后端仍存在或无法验证后端状态时，一律阻止业务数据清理并在 manifest 标记 `preserved` 与原因，保留归属、未知请求与恢复依据，不标记 cleaned；最外层恢复调用同一门禁，不绕过内层保护。允许关闭本次自有回环服务、回滚释放自有连接/事务；不凭 `PGAPPNAME` 批量终止连接。普通断言失败在满足前置条件时仍按精确归属完成清理。
- **共享对象清理归属**：`cleanup_owned` 不再以临时 `user_id/seat_id` 的 OR 条件直接发现待删主键。清理事务先锁定本次用户、房间、座位、预约与相关计划/闭馆行，再分别核验本次夹具创建对象、本次请求/受控事务产生对象与外部关联对象的预约、违约、座位、周计划、闭馆、会话数与审计主键；仅凭临时座位、房间或宽泛 `operator_id` 不能认领外部记录；发现未登记或无法证明归属的关联记录立即回滚并抛出 `OwnershipConflict`（非零、保留现场）；仅删除精确归属主键，删除自身触发的 DELETE 审计精确计数并清除，提交前再次核验关联残留覆盖检查到删除之间的并发窗口。新增共享临时座位外部会话预约反例段，验证主清理被阻止且外部预约/审计保留，再由外部自身归属流程精确清理，主夹具随后正常清理。

## 实测结果

### 1. 各场景真实实验结果与原始证据

正式运行 `run_id=m81-20270102T062145Z-0bc2f9`（目标日上海今天加 2 天），退出码 0，总判定 PASS。`manual/m81-api.txt` 保存逐请求记录，`manual/m81-db.txt` 保存独立对账、归属清单与清理结果，`manual/m81-run.txt` 为摘要，`manual/m81-judge-tests.txt` 为 44 项判定器 + 14 项执行路径测试输出。

| 场景 | 轮数 | 每轮 HTTP 结果 | 独立对账要点 |
|---|---|---|---|
| C01 20 人同座同段 | 5/5 PASS | 1×201、19×409 `SEAT_TIME_CONFLICT`，无 500/超时/异常 | 库内 1 条新有效预约、逐字段对应、1 条创建审计、失败无残留；最大在途 20、重叠比例 1.0、发送跨度 0.629～3.609ms |
| C02 同用户不同座同时段 | 5/5 PASS | 1×201、1×409 `USER_TIME_CONFLICT` | 1 条新增有效、无用户重叠、无多余审计；最大在途 2、比例 1.0、跨度 0.077～0.114ms |
| C03 每日额度竞争 | 5/5 PASS | 1×201、1×409 `DAILY_QUOTA_EXCEEDED` | 合法 7 小时前置加 1 小时成功，当日恰 480 分钟、无 9 小时、失败无新增；最大在途 2、比例 1.0、跨度 0.066～0.113ms |
| C04 同房不同座正向 | 5/5 PASS | 5×201 | 新增 5 条逐条对应；最大在途 5、比例 1.0、跨度 0.184～0.484ms |
| C05 同座相邻时段 | 5/5 PASS | 2×201 | 两条相邻有效无重叠；最大在途 2、比例 1.0、跨度 0.06～0.146ms |
| C06 重复提交 | 5/5 PASS | 并发 1×201、1×409 `SEAT_TIME_CONFLICT`；顺序重复 409 `SEAT_TIME_CONFLICT` | 最终 1 条有效与 1 条创建审计，顺序重复无新增；业务码属于允许集合 `{SEAT_TIME_CONFLICT, USER_TIME_CONFLICT}`，无幂等键表述 |

每轮独立核对：同座/同用户有效重叠 0、违约与用户状态变化 0、夹具审计（14/17 条）与竞争创建审计（等于 201 数）分别精确核算且无未归属审计、三类审计不混算；失败请求无预约与审计残留。

### 2. 并发度与实验有效性

阈值实施前固定于判定器与单元测试（C01 最大在途 ≥10、重叠比例 ≥0.5、发送跨度 ≤2000ms；C04 ≥3/≥0.5/≤2000ms；C02/C03/C05/C06 最大在途 2、比例 1.0、跨度 ≤1000ms；全部要求屏障到达人数等于参与者、实际发送全部、无超时/异常）。5 轮全部满足；逐请求原始 `request_start`、`request_end`、`duration_ms`、屏障首个/最后到达与释放时间保留在 `manual/m81-api.txt`。客户端并发、服务端请求重叠观测与数据库机制锁竞争三层证据分开陈述，未用重叠替代锁竞争证明。

### 3. 数据库实际锁等待及保护机制

B01～B05 所有子场景 3/3 PASS，明细见 `manual/m81-db.txt`：B01 提交/回滚均观测 `Lock/transactionid/ShareLock` 且 waiter/blocker PID 精确匹配（relation 为空被允许），提交返回 409 `SEAT_TIME_CONFLICT`、回滚返回 201；B02 用户行锁等待后提交返回 409 `DAILY_QUOTA_EXCEEDED` 且当日 480 分钟、回滚返回 201 且 480 分钟；B03 显式 `users FOR UPDATE` 后插入路径提交释放后返回 409 `USER_TIME_CONFLICT`；B04/B05-A/B05-B 无目标等待且在持有事务仍打开时返回 201。无关锁等待反例由判定器拒绝，未修改生产代码与延迟。

### 4. 独立判定器与执行路径反例有效性

`manual/m81-judge-tests.txt`：`test_concurrency_checks.py` 44 项通过（E1～E6、E5a～E5d、响应契约与不含 `user_id` 归属映射、C06 业务码集合、机制显式锁序与无关等待、摘要与序列规则等），`test_concurrency_runner.py` 14 项通过（实际执行器受控路径：OwnershipUnproven 阻止清理、`settled=false` 阻止清理、工作线程未存活门禁、外层恢复不绕过保留、普通断言失败可安全清理、清理门禁对存活线程与未完成 settle 与已存在保留原因的阻断、归属分类器拒绝共享座位外部预约/外部审计/违约/会话/座位/计划/闭馆并允许外部自有共享座位预约）。测试使用受控替身与临时目录，不连接或操作真实数据库。首轮红测已复现原缺陷（三种异常路径 `cleanup.call_count == 1`，期望 0）。

### 5. 数据库最终一致性与清理结果

- 最终 `views_digest`：`stable_match=true`、`mismatched_sections=[]`、`sequences_not_reset=true`、`new_sequences=[]`；8 序列仅前进；前后九表计数一致（上列基线）；`external_change_detected=false`。
- 全部 30 轮黑盒、24 轮机制、隔离核对及共享归属反例的清理均 `ownership_verified=true`；对象与审计残留均为 0；清理自身触发的 DELETE 审计共 929 条精确计数并随清理移除。
- 共享临时座位归属反例：主清理按预期抛出 `OwnershipConflict`（冲突含未登记预约 `31168` 及其不属于本清单用户/座位）并回滚，主夹具与外部预约/审计全部保留（`reservation/audit/main_room/main_user` 均为 true）；外部自身归属清理成功，主夹具随后正常清理成功，最终 `ownership_counterexample=PASS`。
- 另一会话独立夹具保留：快照前后哈希一致（`preserved=true`）并按自身归属清理；服务器已停止、临时端口 57592 已关闭；非敏感清单保留于 `.cache/m81/m81-20270102T062145Z-0bc2f9/manifest.json`，不含口令、Cookie 或 Token。

### 6. 新发现的工程风险和未证明事项

- **验证系统自身风险已部分治理但仍有边界**：清理前置条件、归属核验与共享对象反例覆盖了本轮指出的异常路径与外部关联记录；仍无法抵抗同时拥有数据库超级权限并直接改写审计/对象的行为；黑盒轮次不强制采样短暂锁等待，锁竞争由机制层证明；耗时仅观测，不宣称吞吐量、并发容量或 SLA；未验证跨主机/多实例、长时压测或绕过服务的直接 SQL。
- **既有测试全局假设风险**：round-01 仅按授权修订两函数；其他历史测试未来遇到新人工数据可能再次暴露，本轮不扩大范围。
- **环境风险**：round-04 表明外部数据库进程中断时脚本会按设计保留现场而非误删；恢复需按 manifest 精确归属并核验补充审计归属后执行精确清理。凭据仅临时环境变量，摘要依赖本机 `psql`，缺失即阻塞退出码 2。
- **未运行项**：无 ui 必测且未改前端/API 契约，未做浏览器联调；未执行 accept、commit、push、merge 或 M8.2。

## UI 联调

本项未修改前端页面、路由或 API 契约，必测项不含 ui；未启动浏览器联调。前端 162 项测试、`vue-tsc --noEmit` 与 Vite 生产构建在 round-05 regression 中通过，既有页面不受脚本与文档变更影响。

## 回归与风险

- round-03 复核驳回项已修复：异常路径统一 `cleanup_gate` 与 `recover_unclosed`（OwnershipUnproven、settled=false、线程存活、后端残留、无法验证状态均阻止清理并标 preserved；普通断言失败满足条件仍清理）；清理归属从宽泛关联改为锁定后分别核验夹具创建、请求/受控产生与外部关联对象及精确审计主键，未登记外部关联记录回滚保留并返回非零；新增共享座位外部预约反例与 14 项执行路径测试；round-03 认可的业务实验、机制实验、判定器与历史测试修订保持不变。
- round-04 环境中断说明：外部 PostgreSQL 进程被后台启动任务超时终止，脚本按新保护逻辑阻止清理并保留现场，未误删数据；重启实例后按 manifest 精确归属恢复基线，本地完整 5/3 复测 PASS 后重开 round-05 正式采集。
- round-05 实测：static PASS（238ms）；regression PASS（211156ms），前端 162 pass/0 fail、后端 130 passed（204.90s）、`vue-tsc` 与 Vite 构建通过（1.39s）；判定器 44 项与执行路径 14 项通过；官方并发实验退出码 0，全部场景/机制/隔离/归属反例/摘要/清理 PASS。
- 风险与未覆盖见上节；用户人工体验数据、会话、预约、违约与审计全程保留；round-01 至 round-04 证据原样保留，未授权操作均未执行。

## 用户复验

1. 在项目根目录临时提供 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test` 与 `PGPASSWORD` 后运行 `.\.venv\Scripts\python.exe scripts/test_concurrency.py`，预期退出码 0：C01～C06 各 5/5、B01～B05 各 3/3、`isolation_check=PASS`、`ownership_counterexample=PASS`、`stable_match=True`、前后计数一致、58 项单元测试通过。
2. 分别运行 `python -m unittest discover -s scripts -p "test_concurrency_checks.py"` 与 `python -m unittest discover -s scripts -p "test_concurrency_runner.py"`，预期 44 项与 14 项全部通过（后者无需数据库）。
3. 在 `backend/` 临时提供凭据后运行两项目标测试预期 2 passed，完整 `pytest -q` 预期 130 passed。
4. 核对 `docs/tasks/active/M8.1/evidence/round-05/` 的 `results.json`、`report.md`、`logs/static.txt`、`logs/regression.txt`、`manual/m81-run.txt`、`manual/m81-api.txt`、`manual/m81-db.txt`、`manual/m81-judge-tests.txt`、`manual/external.json` 与 `.cache/m81/m81-20270102T062145Z-0bc2f9/manifest.json`；确认 round-01～round-04 证据未改、实际基线数据与用户会话未变。
