# M8.2 · 事务原子性与故障注入实验实施计划

## 建设背景

M8.1 已验收、集成、发布并归档，`develop` 为 `3a05cf751dc77bd69db2ced6853e1f47ef08da7b`，后端 130 项、前端 162 项测试与 M8.1 并发专项 58 项（44 项判定器 + 14 项执行路径）测试完整保留。当前 `backend/tests/` 尚无路线图要求的 `test_transactions.py`，A18 仍缺少覆盖真实预约创建链路的原子性与故障注入证据：M6.2 的 `test_audit.py` 已证明管理维护写入与审计同事务、事务内临时触发器故障导致回滚（直接 SQL 更新座位），但 A18 要求的是学生预约创建业务经 API/服务写入预约行并在审计触发器已生成审计之后、提交之前抛出测试异常，再由独立连接核验两表新增均为 0、恢复后重新提交成功的行为。现有 `create_reservation` 实际包含三段独立事务边界：鉴权只读事务、创建前按需过期结算事务（独立提交）、预约主事务（`users FOR UPDATE → rooms/seat FOR SHARE → 校验 → INSERT 触发审计 → 提交/回滚`），且服务层捕获 `psycopg.errors.CheckViolation` 转换为 `ReservationValidationError`（HTTP 422 `INVALID_RESERVATION`），正式 API 不会返回原始 SQLSTATE、数据库异常文本或测试故障标记。必须以真实数据库、真实服务与真实 API 层分别验证，区分这些边界与异常转换契约，避免把认证会话或序列前进误判为回滚失败，也避免故障未命中时把零新增误判为成功。本项只验证现有实现与审计原子性，不在生产 API 增加故障注入参数、环境变量旁路、测试后门或调试接口。

## 建设目标

验证预约创建、审计触发器与事务提交在异常与恢复下的原子性。

## 预期成果

新增 `backend/tests/test_transactions.py`，以真实 PostgreSQL、真实预约服务与 ASGI/回环 API 层执行 T01～T05，按层验证异常传播与转换，使用全新独立连接核对终局并验证错误候选；补充 `docs/design.md`、`README.md` 的事务原子性实验说明与本项任务证据。影响范围限于测试文件、文档与任务材料；不修改生产预约/事务/审计代码、正式数据库结构、正式触发器、锁策略、隔离级别、前端、Harness/Hooks 或依赖，不新增生产故障注入入口。

- T01 正常预约提交：真实创建成功且事务提交后，新独立连接同时看到预约行与对应创建审计。
- T02 预约 INSERT 前故障：故障发生在写入预约之前，服务层异常原样传播与 ASGI/HTTP 500 分别验证，独立连接确认预约与审计均无新增。
- T03 预约 INSERT 成功且审计已生成、COMMIT 前强制异常：在同一未提交主事务内证明预约行与对应审计行已真实存在（基础表与白名单字段核对），另一独立连接在提交前确认两者均不可见，记录不同 backend PID、隔离级别与观察阶段；抛出测试异常由正式事务管理器回滚后，用全新连接/新事务快照确认两者均无新增；不得复用旧快照作为回滚后的唯一观察依据。
- T04 审计触发器执行失败：按层验证——仓储测试包装器在同一主事务内创建唯一标记测试函数与 `BEFORE INSERT ON audit_logs` 触发器，捕获原始 `CheckViolation`（SQLSTATE 23514、唯一故障标记、目标来源）后记录非敏感命中信息并原样重新抛出；服务层按正式契约转换为 `ReservationValidationError`（HTTP 422 `INVALID_RESERVATION`），API 返回 422 `INVALID_RESERVATION` 且不泄漏 SQLSTATE、数据库异常文本、测试对象名或故障标记；独立数据库连接确认预约与对应审计零新增，回滚后测试 DDL 对象不存在、正式触发器仍为 10 个、正式函数/视图/对象稳定摘要不变。
- T05 各失败路径分别恢复：T02、T03、T04 各自完成后以相同用户、座位与时段通过正常入口重新预约成功（201），使用新快照独立核验目标范围恰 1 条有效预约与 1 条对应创建审计。
- 错误候选覆盖预约残留、审计残留、故障未命中却意外正常提交、异常被吞掉或错误转换、T04 SQLSTATE 正确但非目标故障、使用同一连接错误对账、使用旧快照导致错误的零新增判断、误把序列前进当作回滚失败、审计归属或原因错误、事务边界混淆、回滚后测试 DDL 对象残留等；受控输入证明判定能失败且正例通过。
- 明确排除：修改生产业务实现或正式 DDL、在 API 加入故障注入参数或测试后门、以独立事务持久化测试触发器、修改 Harness/Hooks、前端改动与 UI 验收、性能优化、进入 M8.3/M8.4。

## 实施方案

影响范围限于新增事务故障注入测试文件、文档同步与本项证据材料；兼容现有 130 项后端测试、162 项前端测试、M8.1 并发专项 58 项测试、9 张表、4 个统计视图、10 个正式触发器与既有审计/预约/并发语义，不改任何生产代码、数据库正式定义或既有测试断言，不新增依赖。

### 事务边界与故障注入位置

```mermaid
sequenceDiagram
    participant C as 真实客户端/ASGI 请求
    participant API as FastAPI 路由与鉴权
    participant S as 预约服务
    participant TX as 主预约事务(生产连接)
    participant O as 独立观察连接(新连接)
    participant DB as PostgreSQL
    C->>API: POST /api/reservations
    API->>DB: 鉴权只读事务(独立连接, 只读)
    API->>S: create_reservation(now 单次采样)
    S->>DB: 按需过期结算事务(独立连接, 成功即提交)
    S->>TX: BEGIN 主事务 READ COMMITTED
    TX->>DB: 绑定学生审计上下文, 锁 users/rooms/seats
    TX->>DB: 校验规则与日额度
    Note over TX,DB: T02 故障包装：INSERT 前记录命中并抛 InjectedTransactionFailure
    Note over TX,DB: T04 同一主事务内 DDL：唯一测试函数 + BEFORE INSERT ON audit_logs 触发器
    TX->>DB: INSERT reservations
    DB-->>TX: AFTER INSERT 审计触发器写入 audit_logs(同一事务)
    Note over TX,O: T03 同一未提交事务内可见证明 + 独立新连接不可见
    Note over TX,DB: T03 故障包装：COMMIT 前抛 InjectedTransactionFailure
    alt 正常提交
        TX->>DB: COMMIT(预约与审计原子可见)
        TX-->>C: HTTP 201 预约表示
    else 测试异常/审计失败
        TX->>DB: 正式事务管理器 ROLLBACK(预约、审计与测试 DDL 一并撤销)
        S-->>C: T04 转换为 HTTP 422 INVALID_RESERVATION；T02/T03 异常传播/ASGI 500
    end
    O->>DB: 回滚后用全新连接/新事务快照核对两表零新增
```

- 主预约事务：`app/services/reservations.py::create_reservation` 的 `with database.transaction(profile)`，开启/提交/回滚由 `app/database.py` 控制；`database.transaction` 退出时异常回滚并关闭连接；审计 `audit_reservations` AFTER INSERT 在 INSERT 语句内同事务写入 `audit_logs`。
- 身份认证事务：`resolve_current_user` 独立只读连接；登录会话由测试前置登录事务独立提交，失败回滚不撤销已存在会话，不能把会话新增当作预约事务残留。
- 按需过期结算事务：`process_expired_reservations(now=current, user_id=user_id)` 在主预约事务之前以独立连接 SYSTEM 上下文执行并自行提交；T01～T05 夹具预约均为未来时段，不含过期记录，需独立断言该事务对夹具用户无预约/违约/限制写入，不将其与主事务回滚混为一谈。
- 测试夹具创建/清理事务：唯一标记临时学生、房间、周计划、座位等由测试夹具以 SYSTEM 上下文独立提交，清理为独立事务，不属于主预约事务；测试仅按精确归属清理与核验。
- 序列与身份列：`reservations_id_seq`、`audit_logs_id_seq` 等序列分配不回滚，属于允许前进项，`views_digest.sql` 已单列为 `allowed_sequence_value`；不得将序列前进误判为回滚失败，也不得重置序列。

### 实验矩阵与故障注入方法

全部注入仅存在于测试环境：优先使用 pytest `monkeypatch` 包装现有仓储调用，T04 在同一主事务内创建唯一标记的测试函数/触发器随事务回滚撤销；不修改生产代码、不新增 API 参数/环境变量开关/调试接口，不通过独立事务提交或持久化任何测试数据库对象。

| 编号 | 注入位置与方法 | 预期结果与分层观察点 |
|---|---|---|
| T01 | 真实预约入口正常提交（不注入） | HTTP 201 且返回预约表示；提交后全新独立连接同时看到 1 条 BOOKED 预约与 1 条对应创建审计（原因 `学生创建预约`、operator 为本人、record_id 精确对应、白名单字段正确）；权限/无越权字段 |
| T02 | `monkeypatch` 包装仓储 `insert_reservation`：调用原实现前记录命中标记（含 backend PID、阶段）并抛出 `InjectedTransactionFailure`；不执行 INSERT | 服务层直接调用精确抛出 `InjectedTransactionFailure`（原样传播，未被转换/吞掉）；ASGI API 调用（`ASGITransport(raise_app_exceptions=False)`，进程内非 TCP，仅证明 HTTP 响应层）返回 500 且不返回成功体；命中标记证明执行到 INSERT 前；全新独立连接确认预约与审计无新增；认证会话独立存在、无过期结算副作用；随后 T05 恢复成功 |
| T03 | `monkeypatch` 包装 `insert_reservation`：先在同一主事务连接调用原 INSERT（预约与审计触发器已执行），在同一未提交事务内通过基础表断言预约 1 条、对应创建审计 1 条且 record_id/operator_id/reason/old_data/new_data 白名单字段正确；在提交前由另一独立新连接断言两者均不可见并记录不同 backend PID、隔离级别与阶段；随后抛出 `InjectedTransactionFailure` 由正式事务管理器回滚 | 异常类型精确、未被吞掉；服务层原样传播与 ASGI/HTTP 500 分别验证（`raise_app_exceptions=False` 响应层证据，非真实 TCP）；回滚后使用全新连接/新事务快照（不复用旧快照）确认预约与审计均无新增、目标范围计数与摘要稳定；主事务内可见性证明故障确已到达目标位置；随后 T05 恢复成功 |
| T04 | 在同一主事务内、包装器调用原 INSERT 之前：先核验 `current_database()/host/port` 为 `127.0.0.1:5432/quietseat_test`，确认唯一测试函数/触发器名称不存在，设置事务局部 `lock_timeout`（3s）与 `statement_timeout`（10s），用生产传入的同一连接创建唯一标记测试函数与 `BEFORE INSERT ON audit_logs` 触发器（WHEN 严格限定 `table_name='reservations'`、`operation='INSERT'`、目标 operator_id、student 创建原因、夹具业务 `user_id/seat_id`），不提交、不修改正式对象；调用原 INSERT 触发审计写入失败 | 包装器捕获原始 `psycopg.errors.CheckViolation`，记录 SQLSTATE=23514、唯一故障标记与目标触发来源等非敏感命中信息后原样重新抛出；若异常未命中而原 INSERT 成功，包装器抛出 `FaultNotTriggered` 明确失败并阻止意外提交；服务层按正式契约转换为 `ReservationValidationError`（422 `INVALID_RESERVATION`），ASGI API 返回 422 `{code:INVALID_RESERVATION, 通用消息}` 且响应不包含 SQLSTATE、数据库异常文本、测试函数/触发器名称或故障标记；独立数据库连接确认预约与对应创建审计零新增；回滚后全新连接确认测试函数/触发器不存在、正式触发器仍 10 个、正式函数/4 视图/对象与九表稳定摘要恢复、捕获的主事务 backend PID 无残留活动事务或未结束锁；随后 T05 恢复成功 |
| T05 | 在 T02、T03、T04 各自失败回退后分别以相同用户、相同座位、相同时段通过正常入口重新提交 | 每个路径独立验证：请求成功（201/服务返回 BOOKED），全新独立连接确认目标范围恰 1 条有效预约与恰 1 条创建审计（原因/operator/record_id 正确），证明回滚彻底、无残留锁或排斥约束误冲突；不以一个通用成功场景代替全部恢复路径 |

分层与命中证明：T02 的命中标记在调用原 INSERT 前记录；T03 的命中证明包含同一未提交事务内预约行与审计行同连接基础表可见、白名单字段正确及另一独立连接提交前不可见；T04 的命中证明包含包装器捕获的原始 SQLSTATE=23514、唯一故障标记与目标来源（并区分 SQLSTATE 正确但非目标故障/非本夹具触发不判命中），同时服务层异常转换与 API 422 契约分别校验；任一命中证据缺失、异常被吞掉或错误转换、或注入点未命中却发生正常提交，均判定失败，不能把零新增直接当作回滚成功。

### 独立观察连接、快照与边界判定

- **连接与快照规范**：T03 主事务内可见性由生产事务连接（记录 `pg_backend_pid()`、事务隔离级别、阶段）观察；提交前不可见性由新建独立观察连接（不同 backend PID、记录隔离级别与阶段）观察；回滚后终局必须使用全新连接或明确重新建立的新事务快照核对，不得复用提交前旧 `REPEATABLE READ` 快照作为回滚后的唯一观察依据（旧快照在回滚与提交两种情况下都可能显示 0，不能区分结果）。T01/T05 提交后同样使用新连接/新事务快照核对。
- **独立 Test Oracle**：终局核验使用新建独立 psycopg 连接（`REPEATABLE READ READ ONLY` 或独立短事务，不复用主事务连接、不调用被测预约服务生成期望），按唯一标记夹具精确 student、room、seat、精确 reservation/audit 主键与固定原因 `学生创建预约` 核验预约数量与字段、审计数量与归属字段（old_data/new_data 白名单）、违约/用户状态/多余审计残留；记录观察连接与主事务不同的 backend PID、隔离级别、观察阶段与故障命中信息（脱敏、不含凭据）；夹具创建审计与新增审计分开核算；核对登录会话独立存在与夹具用户无过期结算副作用。
- **错误候选（受控输入）**：C1 预约行残留但审计无新增；C2 审计残留但预约无新增；C3 故障未命中（命中标记缺失却零新增，不得判回滚成功）；C4 注入点未命中却意外正常提交（应因预期失败却出现成功/残留而失败）；C5 异常被吞掉或错误转换（服务返回成功、服务层类型/码错误、T04 API 返回原始 SQLSTATE/异常文本/故障标记或非 422）；C6 T04 SQLSTATE=23514 但消息非唯一标记或来源非目标夹具（不得判命中）；C7 使用同一主事务连接在回滚前后对账得到错误结论（判定器必须要求独立连接）；C8 使用旧快照导致错误的零新增判断（旧 RR 快照在提交后仍显示 0，必须用新快照）；C9 序列前进被当作回滚失败（序列允许前进，摘要稳定段与行数才判原子性）；C10 审计原因/operator/record_id 归属错误或夹具审计与新增审计混算；C11 将认证会话或过期结算误计为预约事务残留；C12 回滚后测试函数/触发器残留或正式触发器/函数/视图清单变化。正例最小样本通过，判定器单元测试不连接真实数据库。
- **稳定摘要与序列**：复用 `database/tests/views_digest.sql` 与 M8.1 目标守卫思路；每个测试前后核对九表精确计数与夹具范围、正式对象清单（触发器 10、正式函数/4 统计视图定义与稳定摘要）；序列仅允许前进且不重置；摘要稳定段必须与运行前一致，T04 测试 DDL 创建与回滚不得留下正式对象变化。
- **清理、隔离与保护**：仅操作 `127.0.0.1:5432/quietseat_test`；唯一标记夹具、精确归属清理（复用 M8.1 清理前置条件思想：归属核验、精确主键与审计主键删除、未证明安全时保留现场不清理）；测试结束前预置另一独立会话的合法业务行与审计记录（唯一标记、独立归属），主清理后逐字段与摘要核对保留，再由其自身归属精确清理，验证清理不会越界删除非本轮数据；不删除或修改用户人工体验数据、会话、预约、违约与审计，不清库、不 `TRUNCATE`、不重置序列、不修改系统时间、不启用周期任务、不执行正式 DDL。本项不修改 `init.sql` 或正式触发器/视图，不存在空库初始化兼容变更，仅核对临时测试函数/触发器清理后正式对象清单与稳定摘要保持不变。

### 历史复用、异常契约与最小改动

复用 M6.2 `test_audit.py` 的审计上下文绑定、事务内临时故障触发器注入与回滚清理经验（T04 优先采用同一主事务内 DDL，避免持久化临时对象）、`audit_helpers.py` 的精确夹具归属与审计清理、`test_reservations_api.py` 的临时用户/房间/座位夹具、ASGI 真实 API 调用与时钟覆盖模式（明确 `ASGITransport(raise_app_exceptions=False)` 仅证明进程内 HTTP 响应层，不冒充真实 TCP 网络联调）、`test_database.py` 的事务边界与连接隔离验证、M8.1 的 `views_digest.sql` 摘要比较、目标守卫、基线保护与保留现场纪律；不另建复杂测试框架，不重复实现 M6.2 管理维护原子性用例。T04 必须遵循生产异常契约：不假定 API 返回原始 SQLSTATE/异常文本/故障标记，不修改正式异常处理；若实际实现必须在独立事务提交测试触发器、持久化临时数据库对象或修改生产代码，立即停止并报告，不扩大授权。

### 证据与验证分层

`backend/tests/test_transactions.py` 纳入完整 `pytest` 回归（后端 130 项加新增用例），并独立验证 M8.1 已归档 58 项并发专项测试（44 项判定器 + 14 项执行路径）保持通过；`static` 与 `regression`（含前端 162 项、类型检查与构建）由 Harness 采集；人工 `api` 日志记录真实入口响应与故障注入分层结果（自动化隔离测试使用真实 FastAPI + ASGI 进程内客户端，明确 `raise_app_exceptions=False` 的响应层证据含义与非 TCP 边界；正常 T01/T05 另可用临时回环测试档案服务记录真实 TCP HTTP 200/201，仅 `.cache` 临时测试启动器、结束后停止删除），人工 `db` 日志记录独立连接对账、同事务内可见性、观察 PID/隔离级别/阶段、临时 DDL 回滚与对象清单、稳定摘要、序列变化、锁/事务收尾与精确清理结果。无 UI 必测且不改前端，不新增浏览器联调。

## 验收标准

成功条件为：事务边界与故障点按源码和时序图说明准确；T01～T05 在真实 PostgreSQL、真实服务与真实 API 层执行通过；T02/T03 分别验证服务层异常原样传播与 ASGI/HTTP 500 响应（明确 `raise_app_exceptions=False` 与进程内非 TCP 边界）；T03 在同一未提交主事务内证明预约行与对应审计行均已存在且字段/归属正确、另一独立连接提交前不可见，异常精确传播并回滚后由全新连接/新事务快照确认两表零新增且不复用旧快照；T04 在同一主事务内创建唯一测试函数/触发器、捕获原始 SQLSTATE=23514 与唯一标记后原样重抛、服务层转换为 422 `INVALID_RESERVATION`、API 不泄漏内部异常/对象名/标记、独立连接确认零新增，回滚后测试 DDL 对象不存在且正式触发器/函数/视图清单与稳定摘要恢复；T02/T03/T04 各自完成同条件 T05 恢复成功；认证、过期结算、夹具与主事务边界区分清楚，序列前进单列为允许项不判失败；独立连接 Oracle、错误候选（含旧快照误判、T04 非目标故障、未命中却提交、异常吞掉/错误转换、DDL 残留等）、精确归属清理、另一会话保留、稳定摘要与基线保护落实；全量后端 130 项与前端 162 项测试、M8.1 58 项专项、类型检查、构建、静态检查与新增测试通过，无生产代码/正式 DDL/Harness/Hooks/依赖越界修改。具体判据见 AC01 至 AC08。

## 风险与应对措施

- **零新增假通过**：业务未执行到故障点、异常被吞掉、错误转换或注入点未命中却正常提交会产生假通过。T02/T03/T04 分别以命中标记、同事务内预约行与审计行精确可见、捕获原始 CheckViolation 的 SQLSTATE/唯一标记/目标来源证明故障已触发；若 T04 触发器未命中而 INSERT 成功，包装器主动抛出 `FaultNotTriggered` 并回滚；异常类型/HTTP 状态必须精确，否则测试失败。
- **异常契约与信息泄漏**：T04 不对 API 假设原始数据库异常；包装器内捕获原始 CheckViolation 后原样重抛，由生产服务按正式契约转换为 422 `INVALID_RESERVATION`；测试验证 API 不泄漏 SQLSTATE、异常文本、测试对象名或故障标记，且不修改正式异常处理与 API 契约。T02/T03 区分服务层异常传播与 ASGI/HTTP 500 证据，明确 `raise_app_exceptions=False` 含义，不将 ASGI 进程内调用冒充真实 TCP 网络联调。
- **观察快照与连接错误**：使用主事务连接或复用提交前旧 `REPEATABLE READ` 快照会把未提交状态或旧快照误当终局；提交前不可见性与回滚后零新增均使用新建独立连接/新事务快照，记录不同 backend PID、隔离级别与阶段，错误候选专门验证同连接对账与旧快照误判会被拒绝。
- **T04 测试 DDL 污染**：唯一标记测试函数与 `BEFORE INSERT` 触发器仅在同一主事务内创建，不提交地使用生产连接，随正式事务回滚撤销；创建前核验目标 `127.0.0.1:5432/quietseat_test` 与名称不存在，严格限定目标审计条件，不覆盖/替换正式对象，设置事务局部 `lock_timeout` 与 `statement_timeout`；回滚后新连接确认对象不存在、正式触发器仍 10 个、正式函数/视图/摘要一致、无残留事务/锁；若发现必须独立事务提交或持久化测试对象，立即停止报告。
- **序列与独立边界混淆**：序列前进与登录会话持久化属于正常独立副作用，不代表主事务回滚失败；夹具创建审计、登录会话、按需过期结算事务与主预约事务分别记录与核对，避免误判和误删。
- **基线数据保护与清理边界**：用户人工体验数据与会话继续作为实际合法基线受保护；夹具仅按唯一标记与精确归属清理，预置另一独立会话合法记录验证主记录不被误删；摘要出现非本次测试变化如实报告并保留，未证明归属或未确认事务结束时保留现场。
- **越界与范围蔓延**：禁止修改生产实现、正式 DDL、Harness/Hooks 或添加任何生产故障开关；只补 A18 预约链路注入与独立连接核验，复用 M6.2/M8.1 能力，不提前实现 M8.3/M8.4、不建性能库、不改前端、不新增依赖。

## 待决策事项

用户已批准 M8.2 实施计划并附带三项限定修订，无新增待决事项：一、T04 按层验证——包装器捕获原始 CheckViolation（SQLSTATE 23514、唯一标记、目标来源）记录非敏感信息后原样重抛、服务层转换为 422 `INVALID_RESERVATION`、API 返回 422 且不泄漏 SQLSTATE/异常文本/测试对象名/标记，独立连接确认零新增；T02/T03 区分服务层异常传播与 ASGI/HTTP 500 并明确 `raise_app_exceptions=False` 与非 TCP 边界；二、T04 优先在同一主事务内用生产连接创建唯一测试函数与 `BEFORE INSERT ON audit_logs` 触发器，严格限定目标字段，不提交、不覆盖正式对象、不持久化，设置事务局部超时，异常由正式事务管理器回滚并验证 DDL 对象与锁/事务无残留，若必须独立事务提交或修改生产代码立即停止报告；三、明确 T01～T05 各事务/连接边界，T03 同事务内基础表可见性、不同 PID/隔离级别/阶段记录、提交前独立连接不可见、回滚后使用全新连接/新事务快照（不复用旧快照）、T02/T03/T04 各自完成 T05 恢复、序列前进视为允许；错误候选补充旧快照误判、T04 非目标故障、注入点未命中却意外提交、异常吞掉/错误转换、回滚后 DDL 残留。授权范围：仅 `127.0.0.1:5432/quietseat_test` 内唯一标记临时夹具与预约事务/故障注入、同一主事务内测试函数与触发器创建及随事务回滚撤销、独立连接可见性检查、精确归属清理、既有完整回归、必要回环临时测试服务收尾；允许新增 `backend/tests/test_transactions.py`、同步 `README.md`/`docs/design.md`/任务材料与 `.cache` 临时测试辅助；凭据仅临时进程环境变量；仍禁止修改生产代码、API 契约、正式 SQL/表结构/约束/索引/正式函数与触发器、前端、Harness、Hooks、历史证据、依赖、用户数据与演示数据，禁止清库、`TRUNCATE`、重置序列、修改系统时间、启用周期任务、全库过期扫描、访问其他数据库，不进入 M8.3，未授权 accept、commit、push、merge。

---

## 基线与依赖

分支 `feat/m8.2-transaction-atomicity` 由同步的 `develop` `3a05cf751dc77bd69db2ced6853e1f47ef08da7b` 经 `task.py create` 创建；M8.1 已验收、推送、集成、发布并归档，G09 已归档，当前无其他活动任务。既有基线：后端 130 项测试、前端 38 套件 162 项测试、M8.1 并发专项 58 项（44 项判定器 + 14 项执行路径）测试、9 张表、4 个统计视图、10 个正式触发器与正式函数；`quietseat_test` 实际合法基线为运行前只读核验为准（当前含用户人工体验数据 users=302、reservations=10002、violations=801、audit_logs=5、sessions=1，仅作参考，不强行恢复历史固定值）。依据文件：`AGENTS.md`、`docs/harness.md`、`docs/git.md`、`docs/plan-validation.md`、`docs/risk-guidance.md`、`README.md`、`docs/design.md`、`docs/data-dictionary.md`、`docs/acceptance.md` A18、`docs/superpowers/plans/2026-12-21-quietseat.md`、`backend/app/database.py`、`backend/app/api/reservations.py`、`backend/app/services/reservations.py`、`backend/app/repositories/reservations.py`、`backend/app/services/expiry.py`、`backend/app/services/audit.py`、`backend/app/repositories/audit.py`、`database/06_triggers.sql`、`database/05_functions.sql`、`database/tests/views_digest.sql`、`backend/tests/test_audit.py`（M6.2 原子性与故障注入）、`backend/tests/test_reservations.py`、`test_reservations_api.py`、`test_database.py`、`audit_helpers.py`、M8.1 归档材料与清理保护实现。技能路由：writing-plans、tdd/test-driven-development、systematic-debugging、code-review；无 UI 必测，不调用 ego-browser。不新增依赖或锁文件变化。

## 文件与权限

本轮仅填写 `docs/tasks/active/M8.2/plan.md` 并运行计划校验与摘要；获批后按预授权直接进入实施。允许新增 `backend/tests/test_transactions.py`，允许修改 `docs/design.md`、`README.md` 与本任务 `docs/tasks/active/M8.2/` 下的执行记录、审查记录与证据材料，允许在 `.cache` 下放置本次运行临时测试专用启动/辅助文件（仅测试环境、不提交、结束后删除）；不修改 `backend/app/`、`database/` 任何 SQL 与正式测试、`frontend/`、`scripts/task.py` 与其他 Harness/Hooks 脚本、`AGENTS.md`、历史归档材料、依赖清单或 Git 配置。实施与验证的数据库写入权限仅限 `127.0.0.1:5432/quietseat_test` 内本次唯一标记临时对象、既有回归夹具，以及 T04 在同一主预约事务内用生产连接创建唯一标记测试函数与触发器并随业务事务回滚撤销；不允许通过独立事务持久化测试触发器、访问开发库或课程库、删除或修改用户人工体验数据与演示数据、清库、`TRUNCATE`、重置序列、全库过期扫描、修改系统时间、启用周期任务、修改正式数据库结构、持久化凭据、启动非回环监听、提交推送或进入 M8.3。测试凭据与临时口令仅通过运行时临时环境变量传入。

## 顺序步骤

1. 复核预约创建链路、事务边界、审计触发器异常转换与 M6.2/M8.1 既有基础设施，冻结 T01～T05 故障点、分层契约与独立观察口径。
2. 先编写 `backend/tests/test_transactions.py` 的失败反例与判定器错误候选（含旧快照、非目标故障、未命中提交、异常吞掉/错误转换、DDL 残留），确认覆盖缺口与反例可被捕获。
3. 实现 T02/T03 测试用 `monkeypatch` 注入：命中标记、同一未提交主事务内基础表可见性与字段核对、独立新连接提交前不可见、不同 PID/隔离级别/阶段记录、异常传播与回滚后全新连接零新增。
4. 实现 T04 同一主事务内唯一标记测试函数/触发器 DDL、原始 CheckViolation 捕获与重抛、服务层 422 INVALID_RESERVATION 与 ASGI/HTTP 422 不泄漏校验、DDL 回滚与正式清单/摘要恢复。
5. 实现 T01 正常提交、T02/T03/T04 各自 T05 恢复重订、认证与过期结算边界核对、序列前进与稳定摘要规则及精确归属清理与另一会话保留。
6. 同步 `docs/design.md` 与 `README.md` 的事务原子性实验与异常契约说明，准备人工 api/db 证据采集清单并执行静态检查。

## 验收矩阵

| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 事务边界与故障点说明与源码一致：鉴权只读事务、按需过期结算独立提交事务、主预约事务（用户/房间/座位锁序、INSERT、AFTER INSERT 审计、提交/回滚、CheckViolation 转换 422 INVALID_RESERVATION）、夹具与清理独立事务、序列不回滚；T02/T03 区分服务层异常传播与 ASGI/HTTP 500 并明确 `raise_app_exceptions=False` 与非 TCP 边界；不修改生产代码或添加生产故障入口 | static、人工复核 |
| AC02 | T01 正常预约通过真实入口成功，提交后全新独立连接同时看到 1 条有效预约与 1 条对应创建审计（原因学生创建预约、operator 本人、精确 record_id、old_data/new_data 白名单字段正确）；T05 在 T02、T03、T04 各自回滚后分别以相同用户、座位与时段通过正常入口重订成功（201），每个路径独立用新快照确认恰 1 条有效预约与 1 条创建审计且无残留冲突/锁 | api、db、人工复核 |
| AC03 | T02 在预约 INSERT 前注入：命中标记证明到达目标位置；服务层原样抛出 `InjectedTransactionFailure`（未被转换/吞掉），ASGI API（`raise_app_exceptions=False` 响应层证据，非 TCP）返回 500 且不返回成功体；全新独立连接确认预约与审计无新增、目标范围计数与摘要稳定；认证会话独立存在、无过期结算副作用；随后 T05 独立恢复成功 | api、db、regression、人工复核 |
| AC04 | T03 在同一未提交主事务内以基础表证明预约行与对应创建审计行均已真实存在且 record_id/operator_id/reason/old_data/new_data 与白名单字段正确，另一独立新连接在提交前确认两者均不可见，记录主事务与观察连接不同 backend PID、隔离级别、观察阶段与命中信息；随后抛出明确异常未被吞掉并触发正式事务管理器回滚，回滚后使用全新连接/新事务快照（不得仅复用旧快照）确认预约与审计无新增且无其他状态副作用；序列前进单列为允许项不判失败；随后 T05 独立恢复成功 | api、db、regression、人工复核 |
| AC05 | T04 在同一主事务内通过生产连接创建唯一测试函数与 BEFORE INSERT ON audit_logs 触发器（创建前核验目标 127.0.0.1:5432/quietseat_test、名称不存在、严格限定目标审计字段、设置事务局部 lock_timeout 与 statement_timeout、不提交不覆盖正式对象）；包装器捕获原始 `CheckViolation` 并记录 SQLSTATE=23514、唯一故障标记与目标来源后原样重抛，未命中则抛 `FaultNotTriggered` 阻止意外提交；服务层按正式契约转换为 `ReservationValidationError`（HTTP 422 `INVALID_RESERVATION`），ASGI API 返回 422 且响应不泄漏 SQLSTATE、数据库异常文本、测试函数/触发器名称或故障标记；独立数据库连接确认预约与对应创建审计零新增；回滚后全新连接确认测试 DDL 对象不存在、正式触发器仍 10 个、正式函数/4 视图/对象与九表稳定摘要恢复、无残留锁或未结束事务；随后 T05 独立恢复成功 | api、db、regression、人工复核 |
| AC06 | 独立 Test Oracle 与错误候选：终局核验使用新建独立连接/新事务快照且不调用被测服务生成期望；受控输入证明判定拒绝预约残留、审计残留、故障未命中或注入点未命中却意外提交、异常被吞掉或错误转换、T04 SQLSTATE 正确但非目标故障、同连接错误对账、旧快照导致错误零新增判断、序列前进误判、审计归属/原因错误、夹具与新增审计混算、认证/过期边界混淆、回滚后测试 DDL 对象残留等反例，正例通过；夹具仅在授权测试库唯一标记创建并按精确归属清理，预置另一独立会话合法业务行与审计记录并在主清理后逐字段核对保留，保护用户已有数据与会话，摘要核对通过 | db、regression、人工复核 |
| AC07 | 未修改生产业务源码、异常处理、API 契约、正式数据库结构/约束/触发器/索引、Harness、Hooks 或依赖，测试未加入环境变量旁路或生产调试后门；T04 测试 DDL 仅存在于同一主事务并随回滚撤销，未独立提交或持久化；未进入 M8.3/M8.4，未自行提交推送 | static、regression、人工复核 |
| AC08 | Harness static 与 regression 通过，后端既有 130 项与新增事务测试全部通过、M8.1 已归档并发专项 58 项独立验证通过、前端 162 项、类型检查与生产构建无回归，无新增依赖或锁文件变化；`docs/design.md`、`README.md` 同步事务原子性、分层异常契约与故障注入验证说明；人工 api/db 证据与报告完整，无 UI 必测且未改前端 | static、regression、api、db、人工复核 |

## 停止条件

本任务必测项为 api、db、regression、static。修订计划运行 `python scripts/task.py plan M8.2` 与 `python scripts/task.py summary M8.2`，重新校验通过且未扩大范围后按本次预授权直接 `start` 实施；未获批准事项或范围扩张仍须停止确认。获批后按批准顺序逐项执行，先建立失败反例再最小实现；进入测试阶段后由任务工具采集自动项 `static`、`regression`，人工项 `api` 与 `db` 先存原始目录再按采集规则导入，不得手工覆盖自动清单；之后按预检、验证、审查顺序保存分轮证据并停在待验收状态等待独立复核，未授权 accept、commit、push、merge、修改正式业务实现或进入 M8.3。若出现故障点未命中却疑似回滚成功、异常被吞掉或错误转换、API 泄漏数据库内部异常/对象名/标记、预约或审计部分残留、序列被误判或重置、T04 需要独立事务提交或持久化测试对象、测试 DDL 对象残留、正式触发器/函数/摘要异常、用户数据被误删、需要修改生产代码/正式 DDL/Harness/依赖或凭据环境缺失，立即保留现场并按规定标记失败或阻塞，如实报告根因与最小修复建议，不放宽断言、不用模拟结果冒充实测、不自行扩大授权或范围。
