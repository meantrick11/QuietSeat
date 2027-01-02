# 本轮验收（round-03）

## 环境与变更

本轮为 M8.1 并发竞争实验的最终交付轮次；round-01（既有回归测试全局假设冲突）与 round-02（脚本端口关闭自检瞬时竞态）失败证据原样保留，未回写。授权基线 `develop c65e0e3`，任务分支 `feat/m8.1-concurrency-lab`；真实数据库仅操作 `127.0.0.1:5432/quietseat_test`，实际合法基线 `users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10002、violations=801、audit_logs=5、sessions=1`（含用户人工体验数据与 1 条会话，全程保护，不清库、不重置序列、不删除或覆盖）。

变更范围：新增 `scripts/test_concurrency.py`、`scripts/concurrency_checks.py`、`scripts/test_concurrency_checks.py`；同步 `README.md` 与 `docs/design.md`；按用户批准的方案一限定修订 `backend/tests/test_admin.py::test_real_db_admin_date_query_bounds_and_calendar_edges` 与 `backend/tests/test_audit.py::test_admin_audit_and_violation_readonly_api` 两个函数内部夹具、查询参数、预期值与断言（加入独立归属干扰反例）；另将脚本端口关闭自检改为有界轮询等待。未修改生产业务实现、数据库结构/约束/触发器/索引、锁策略、隔离级别、前端、Harness、Hooks、依赖或任何其他历史测试函数；未新增依赖或锁文件变化。

## 实测结果

### 1. 各场景真实实验结果与原始证据

正式运行 `run_id=m81-20270102T033627Z-efa67b`（目标日 `2027-01-04`，上海今天加 2 天），退出码 0，总判定 PASS。`manual/m81-api.txt` 保存逐请求原始记录，`manual/m81-db.txt` 保存独立数据库与审计对账，`manual/m81-run.txt` 为运行摘要，`manual/m81-judge-tests.txt` 为判定器单元测试输出。

| 场景 | 轮数 | 实际 HTTP 结果（每轮） | 独立对账要点 |
|---|---|---|---|
| C01 20 人同座同段 | 5/5 PASS | 1×201、19×409 `SEAT_TIME_CONFLICT`，无 500/超时/异常 | 库内仅 1 条新有效预约，与 201 逐字段对应；同座/同用户重叠 0；创建审计恰 1 条，失败请求无预约与审计残留 |
| C02 同用户不同座同时段 | 5/5 PASS | 1×201、1×409 `USER_TIME_CONFLICT` | 仅 1 条新增有效预约，无同用户重叠，无多余创建审计，两会话行与身份匹配 |
| C03 每日额度竞争 | 5/5 PASS | 1×201、1×409 `DAILY_QUOTA_EXCEEDED` | 3 条前置 7 小时加 1 条新增，当日计入恰 480 分钟，无 9 小时，失败无新增行与审计 |
| C04 同房不同座正向对照 | 5/5 PASS | 5×201 | 新增 5 条有效预约，逐条对应，无冲突 |
| C05 同座相邻时段 | 5/5 PASS | 2×201 | 两条相邻有效、无重叠，半开区间语义成立 |
| C06 重复提交 | 5/5 PASS | 两会话并发 1×201、1×409 `SEAT_TIME_CONFLICT`；顺序重复请求 409 `SEAT_TIME_CONFLICT` | 最终仅 1 条有效预约与 1 条创建审计，顺序重复未新增记录/审计，不宣称幂等键语义（`SEAT_TIME_CONFLICT` 属于允许集合 `{SEAT_TIME_CONFLICT, USER_TIME_CONFLICT}`，按实际约束判定记录） |

每轮另核对：`seat_overlap_pairs=0`、`user_overlap_pairs=0`、`side_effects` 中违约与用户状态变化均为 0、夹具审计（14 条，C03 为 17 条）与竞争新增审计（等于 201 数）分别精确核算且无未归属审计；夹具创建、竞争新增与清理触发三类审计不混算，学生创建审计原因固定 `学生创建预约`。

### 2. 并发度与实验有效性

阈值在实施前固定于 `scripts/concurrency_checks.py` 与 44 项单元测试：C01 要求最大同时在途 ≥10、请求对重叠比例 ≥0.5、发送跨度 ≤2000ms；C04 最大在途 ≥3、比例 ≥0.5、跨度 ≤2000ms；C02/C03/C05/C06 要求最大在途 2、比例 1.0、跨度 ≤1000ms；所有轮次要求屏障全部到达（20/20、5/5、2/2）、全部实际发送、无超时或连接异常。5 轮实测范围：C01 最大在途 20、重叠比例 1.0、发送跨度 2.491～7.701ms；C02 最大在途 2、比例 1.0、跨度 0.077～0.201ms；C03 最大在途 2、比例 1.0、跨度 0.09～0.21ms；C04 最大在途 5、比例 1.0、跨度 0.543～1.202ms；C05 最大在途 2、比例 1.0、跨度 0.075～0.225ms；C06 最大在途 2、比例 1.0、跨度 0.085～0.63ms。原始记录含每请求 `request_start`、`request_end`、`duration_ms`、屏障首个/最后到达与释放时间；三层证据区分客户端并发、服务端请求重叠（`pg_stat_activity` 活动会话观测为辅助）与数据库锁竞争（机制层精确证明），未用客户端重叠直接宣称锁竞争。

### 3. 数据库实际锁等待及保护机制

`manual/m81-db.txt` 逐轮记录机制观测，全部子场景 3/3 PASS：

| 机制 | 观测到的锁等待与结果（每 3 轮） |
|---|---|
| B01 座位排斥（提交/回滚） | waiter/blocker PID 精确匹配，`wait_event_type=Lock`、`wait_event=transactionid`、`locktype=transactionid`、`mode=ShareLock`、`relation` 为空；持有连接先显式 `users FOR UPDATE` 后插入；提交释放返回 409 `SEAT_TIME_CONFLICT` 且仅持有行 1 条；回滚释放返回 201 且仅 HTTP 行 1 条 |
| B02 用户行锁与额度重读（提交/回滚） | 真实请求阻塞在持有事务的 `users FOR UPDATE`（精确 PID，`transactionid` 等待）；持有者提交后请求读取 8 小时返回 409 `DAILY_QUOTA_EXCEEDED`、当日 480 分钟；回滚后请求成功 201、当日 480 分钟，无 9 小时 |
| B03 同用户冲突路径 | 持有连接显式 `SELECT users ... FOR UPDATE` 后插入 S1，同用户另一会话提交 S2 同时段在用户行锁等待；提交释放后经排斥约束返回 409 `USER_TIME_CONFLICT`，仅 1 条有效记录 |
| B04 相邻区间 | 持有事务插入 14:00～15:00 未提交，竞争请求 15:00～16:00 在持有事务仍打开时实际成功返回 201；提交后两条相邻有效，无目标锁等待 |
| B05-A 同房不同座共享锁 | 持有房间与 S1 的 `FOR SHARE` 且不提交，另一学生预约 S2 在持有事务仍打开时实际返回 201，无目标锁等待 |
| B05-B 同座行共享锁 | 持有房间与 S1 的 `FOR SHARE` 且不插入预约，另一学生预约 S1 在持有事务仍打开时实际返回 201，证明座位行共享锁兼容，冲突由排斥约束而非座位行锁承担 |

判定器还以无关锁等待反例证明不会把全局 Lock 等待误判为目标阻塞；机制实验未修改生产代码、未注入服务端延迟。

### 4. 独立判定器的反例有效性

`manual/m81-judge-tests.txt` 显示 `Ran 44 tests ... OK`，与脚本内自检 44 项一致。受控输入覆盖 E1 成功数正确但多条有效预约、E2 错误业务码或 C06 越界码、E3 额度超过 480 分钟、E4 审计缺失/重复/归属错误/混算、E5a 顺序或无重叠、E5b 少量重叠或并发不足、E5c 屏障未全部到达或参与者缺失、E5d 未实际发送或发送跨度超限、E6 超时计为冲突，以及响应契约与不含 `user_id` 的归属映射、失败请求残留写入、依赖不存在字段、稳定摘要变化/缺失/序列重置、机制显式锁序缺失与无关锁等待等候选，同时最小正例通过；单元测试不写数据库、不破坏真实约束。

### 5. 数据库最终一致性与清理结果

- 最终 `views_digest`：`stable_match=true`、`mismatched_sections=[]`、`sequences_not_reset=true`、`new_sequences=[]`；8 个序列仅前进未重置（如 `reservations_id_seq` 29827→30065、`audit_logs_id_seq` 98466→100262）；运行前后九表计数完全一致（上列实际基线）；`external_change_detected=false`。
- 全部 30 个黑盒轮次与 24 个机制轮次清理后：对象残留与审计残留均为 0；共计数清理自身触发的 DELETE 审计 871 条并按精确对象键随清理移除；`manual/m81-db.txt` 保留每轮归属清单、删除计数与核对。
- 另一会话保留：独立连接以自身唯一标记创建学生/房间/座位/预约/审计，主清理后业务行与审计快照哈希一致（`preserved=true`），随后按自身归属清理并残留 0。
- 资源：回环测试档案 uvicorn 已停止、临时端口 64445 已关闭（`stopped=true`、`port_closed=true`）；非敏感归属清单保留在 `.cache/m81/m81-20270102T033627Z-efa67b/manifest.json`，不含口令、Cookie 或 Token。

### 6. 新发现的工程风险和未证明事项

- **既有测试全局假设风险**：round-01 失败根因是两项既有测试依赖全局库无外部合法数据；本轮仅按授权修订两函数并加入独立归属干扰反例。其他历史测试仍可能存在类似全局假设，未来若出现新的人工体验数据可能再次暴露；本轮不扩大修改范围。
- **端口关闭探测竞态**：round-02 发现进程退出后立即探测端口存在瞬时误报，已改为有界轮询；不影响实验结论。
- **环境依赖**：摘要复用依赖本机 `psql` 与临时数据库凭据，缺失时脚本阻塞退出码 2，不降级；凭据未写入仓库、日志或证据。
- **证明边界**：黑盒轮次未将短暂锁等待采样作为通过条件，数据库锁竞争由受控机制层确定性证明；不宣称生产吞吐量、最大并发容量、性能 SLA 或跨主机/多实例/长时压测结果；未验证绕过服务的直接 SQL 写入；不使用 Mock、固定休眠或自动重试；耗时仅作辅助观测。
- **未运行项**：本项无 ui 必测且未改前端/API 契约，未做真实浏览器联调，仅由 regression 执行前端 162 项测试、类型检查与生产构建。

## UI 联调

本项未修改前端页面、路由或 API 契约，必测项不含 ui，未启动浏览器联调；前端 162 项测试、`vue-tsc --noEmit` 与 Vite 生产构建在 round-03 regression 中通过，既有页面不受本轮脚本、文档与两项测试修订影响。

## 回归与风险

- **round-01 失败根因与修正**：static PASS、前端 162 项通过，后端 128 通过、2 项失败。`test_real_db_admin_date_query_bounds_and_calendar_edges` 断言 2027-01-01 全局预约总数为 0，与用户 2 条该日合法预约冲突；`test_admin_audit_and_violation_readonly_api` 断言 `reservations` 全局审计总数为 5，与用户 5 条合法审计（其中 4 条为 reservations 事件）冲突，并隐含全局首条违约与全局空日期假设。修正方案：日期查询全部限定到本次临时房间并断言精确预约 id，新增另一房间同日/跨年/下一日预约干扰与自身可查断言；审计分页改用唯一归属 `record_id` 夹具 5 条（含相同时间戳验证 `id DESC`）加另一 `record_id` 干扰行，精确断言 total、每页 2/2/1、无重复无遗漏、顺序、末页与越界；违约审计按目标精确 `record_id` 查询并新增受限学生独立 SYSTEM 违约/审计干扰；违约列表按夹具用户与日期精确断言。未将断言放宽为 >=/<=、未删除断言、未跳过测试，后端 130 项全部保留；测试隔离反例不依赖用户现有数据，即使未来库中无外部记录也可独立复现。round-01 与 round-02 证据原样保留。
- **round-03 实测**：static PASS（237ms）；regression PASS（281713ms），其中前端 162 pass/0 fail、后端 130 passed（275.51s）、`vue-tsc --noEmit` 与 Vite 构建成功（1.33s）；判定器 44 项通过；官方并发实验退出码 0，全部场景/机制/对账/摘要/清理 PASS。
- **风险与未覆盖**：见「新发现的工程风险和未证明事项」；用户人工体验数据与既有会话/预约/审计全程保留且未被修改；未授权项（accept、commit、push、merge、M8.2）均未执行。

## 用户复验

1. 在项目根目录临时提供 `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/quietseat_test` 与 `PGPASSWORD` 后运行 `.\.venv\Scripts\python.exe scripts/test_concurrency.py`，预期退出码 0、C01～C06 各 5/5 PASS、B01～B05 各 3/3 PASS、`isolation_check=PASS`、`stable_match=True`、前后计数一致，凭据不落盘。
2. 运行 `python -m unittest discover -s scripts -p "test_concurrency_checks.py"`，预期 Ran 44 tests OK。
3. 在 `backend/` 临时提供凭据后运行 `../.venv/Scripts/python.exe -m pytest -q tests/test_admin.py::test_real_db_admin_date_query_bounds_and_calendar_edges tests/test_audit.py::test_admin_audit_and_violation_readonly_api`，预期 2 passed；完整 `pytest -q` 预期 130 passed。
4. 核对 `docs/tasks/active/M8.1/evidence/round-03/` 的 `results.json`、`report.md`、自动 `manifest.json`、`logs/static.txt`、`logs/regression.txt`、`manual/m81-run.txt`、`manual/m81-api.txt`、`manual/m81-db.txt`、`manual/m81-judge-tests.txt`、`manual/external.json` 与 `.cache/m81/m81-20270102T033627Z-efa67b/manifest.json`；确认 round-01、round-02 失败证据未改，实际基线数据与用户会话未变。
