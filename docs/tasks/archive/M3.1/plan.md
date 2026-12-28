# M3.1 · 后端数据库连接与事务边界

## 建设背景
M2 已完成演示库 quietseat_test 的建库、初始化数据与只读查询基线，但后端仍只有不依赖数据库的 GET /api/health。根目录 .env.example 预留了 DATABASE_URL 与 TEST_DATABASE_URL，程序尚不读取；测试库与开发库的隔离、事务提交回滚和连接释放没有统一入口，M3.2 认证及后续预约服务无法安全地共享同一套事务边界。相邻 quietseat-m2-review 工作树中的 M2 阶段验收单尚未同步到本工作树。

## 建设目标
为后端建立读取根目录 .env、缺失即报错、测试库隔离且事务边界清晰的数据库连接模块。

## 预期成果
新增 backend/app/database.py 与 backend/tests/test_database.py，使服务层通过统一事务上下文获得连接：正常退出提交、异常回滚并传播原异常、任何路径关闭连接；配置缺失或目标库不合规时在连接前明确报错且不泄露口令。同步 M2 阶段验收文档与 README、设计文档中的配置和事务约定。健康检查保持不依赖数据库，本项不新增 API 端点，实施与验证均在计划获批后进行。

## 实施方案
影响范围限于后端数据库连接模块、对应测试和必要文档；不修改前端、DDL、演示数据生成器与 Harness，不新增依赖。
- 配置读取：复用已安装的 python-dotenv 与 psycopg，按项目根目录固定的 .env 读取 DATABASE_URL 与 TEST_DATABASE_URL，进程环境变量优先；连接串缺失或为空时抛出带变量名和 .env 位置的明确配置错误，报错不含口令。导入模块与启动 FastAPI 不建立连接，事务上下文首次进入时才连接。
- 连接与事务边界：提供事务上下文管理器作为唯一入口，进入时按配置建立连接并设置连接超时，正常退出提交，异常时回滚并原样抛出异常，finally 中关闭连接；不使用全局连接或自动提交，服务层后续只组合该边界，数据访问层接收连接执行参数化 SQL。
- 测试库隔离：测试连接只读取 TEST_DATABASE_URL，缺失时直接报错而不回退 DATABASE_URL；校验基于连接串解析后的完整参数集，协议须为 PostgreSQL，主机与 hostaddr 仅允许单一回环地址 127.0.0.1 或 ::1，库名必须为 quietseat_test，拒绝 service、多主机、查询参数或其他附加参数改写实际目标，非回环或课程库、开发库一律拒绝。连接建立后在向调用方返回前再做最终实际目标校验（当前库与服务器地址），不符则关闭连接并报错。应用连接读取 DATABASE_URL，按同样完整参数口径拒绝指向 quietseat_test。
- 测试分层：配置缺失、.env 读取与优先级、口令脱敏、隔离拒绝（含查询参数改写、service、hostaddr 与多主机等反向用例）属于不连库的单元测试；真实数据库用例在 quietseat_test 内验证提交、异常回滚与连接释放。提交验证由连接 A 在事务中写入 audit_logs 并提交，连接 B 独立查询确认可见，再由独立事务删除清理并复核行数恢复基线；不得以同一事务内插入并删除证明提交。基线一致性核对业务数据、9 张表行数与演示快照不变，允许 audit_logs 自增序列随插入正常增长且不重置序列。
- 文档同步：只读核对 quietseat-m2-review 的 M2 验收单与两处索引改动后同步；更新 README 的数据库配置、测试运行方式与健康检查边界，更新设计文档的连接与事务约定。

## 验收标准
成功条件为配置缺失明确报错、测试库隔离不可绕过、事务提交与异常回滚语义正确、连接在正常与异常路径均释放、测试不改动演示数据、健康接口仍不依赖数据库，并且 M2 文档与工程检查、回归全部通过。具体判据见下方验收矩阵 AC01 至 AC06。本项为后端层任务，没有用户可见的前端改动，不做真实浏览器业务联调；API 层以回环服务经 Vite 代理复核 /api/health。

## 风险与应对措施
- 连接串或口令进入日志与证据：配置错误只提示变量名与 .env 位置，测试日志不打印连接串，口令仅临时环境变量传入，交付日志由预检拦截疑似敏感模式。
- 误连开发库或课程库：测试配置不回退、非回环或非 quietseat_test 在建立连接前拒绝；所有真实数据库操作仅在专用测试库执行，不写 DDL、不清库、不连接课程库。
- 连接串附加参数改写实际目标：解析全部连接参数并拒绝 service、多主机、hostaddr 非回环或查询参数覆盖，连接后再核对当前库与服务器地址，不符立即关闭连接并报错。
- 事务边界泄漏或半提交：异常路径回滚并保留原异常、finally 关闭连接；真实数据库用例确认异常后新连接看不到写入、提交后由独立连接确认可见，并核对连接从 pg_stat_activity 消失。
- 临时测试行残留影响演示数据：提交用例仅写 audit_logs，由独立事务删除清理并在 finally 兜底，结束核对业务数据、表行数与 M2 基线一致；允许自增序列正常递增，严禁重置序列。
- 环境缺失导致回归失败：未提供 TEST_DATABASE_URL 时测试明确报错而不是跳过或伪造通过；证据轮次前用临时环境变量启动固定采集，不修改持久化配置。
- 文档同步偏差：以归档证据只读核对 M2 验收单，链接由工程检查验证；发现文档与当前基线不符则保留现场并报告。

## 待决策事项
确认「配置不含口令、测试库强制隔离」口径：根目录 .env 只保存 DATABASE_URL 与 TEST_DATABASE_URL 连接串且建议不写口令，口令由运行时临时 PGPASSWORD 提供、不落盘不入库；测试连接仅接受 TEST_DATABASE_URL 的回环 quietseat_test，缺失即报错且不回退，应用连接拒绝指向 quietseat_test。

---

## 基线与依赖
分支 feat/m3.1-database-transactions，由已同步的 develop 提交 7d09a16 经 task.py create 创建；创建事件记录用户 M2 阶段验收原话。依赖 G02、M0.1～M0.4、M1.1～M1.4、M2.1～M2.3 均已归档，M2 阶段已获验收。项目 .venv 已含 psycopg[binary] 3.3.5 与 python-dotenv 1.2.2，无需安装新依赖。quietseat_test 当前含 M2 演示数据：5 房、35 条周计划、216 座、302 账号、10000 条预约、800 条违约，audit_logs 与 sessions 为空。已只读核对 quietseat-m2-review 的 docs/milestones/M2.md、docs/milestones/README.md、docs/evidence/README.md 三处修改，其引用的归档证据存在且与封存摘要一致。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大权限。

## 文件与权限
本计划阶段未连接数据库、未写入任何数据、未安装依赖、未修改持久化环境配置。实施阶段仅允许修改：新增 backend/app/database.py 与 backend/tests/test_database.py；更新 README.md 与 docs/design.md 的数据库配置及事务边界说明；同步 docs/milestones/M2.md、docs/milestones/README.md、docs/evidence/README.md；写入 docs/tasks/active/M3.1/ 本项材料与 evidence/round-NN 证据。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：在 audit_logs 写入临时测试行并以独立事务清理，结束时核对业务数据、9 张表行数与 M2 基线一致；允许自增序列正常增长但不得重置序列；禁止清库、删除或修改演示数据、修改 DDL、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不创建或提交 .env，不安装或升级依赖，不修改 Harness、scripts、前端、database 脚本与旧证据。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 M2 归档证据与验收单内容，将 quietseat-m2-review 的 M2 阶段验收文档同步到本工作树。
2. 核对现有 psycopg、python-dotenv 版本与 .env.example 配置项，确定配置错误类型与口令不落盘口径。
3. 先编写 backend/tests/test_database.py 中配置缺失、.env 读取、口令脱敏与测试库隔离的失败用例，确认未实现前失败。
4. 实现 backend/app/database.py 的根目录 .env 读取与配置校验，缺失配置明确报错，导入模块不建立连接。
5. 实现事务上下文边界：正常退出提交、异常回滚并原样抛出异常、任何路径关闭连接。
6. 实现测试库隔离规则：校验完整连接参数并拒绝查询参数、service、hostaddr 或多主机改写，连接后核对最终实际目标；应用连接同样拒绝指向 quietseat_test。
7. 在 quietseat_test 补充并执行真实数据库用例：连接 A 提交后连接 B 独立确认、独立事务清理，异常回滚后新连接不可见、连接释放与执行前后业务数据及表行数一致，序列增长不重置。
8. 更新 README.md 与 docs/design.md 的数据库配置、事务边界与隔离说明，保持健康检查不依赖数据库。
9. 复核无数据库配置时健康接口的约定响应，并在回环前端代理下确认接口可用。
10. 复查改动范围、差异与凭据残留，确认改动限于计划允许的文件。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 缺少或空白 DATABASE_URL、TEST_DATABASE_URL 时抛出明确配置错误并指出变量名与根目录 .env，报错与日志不含连接串口令；仅导入模块或启动应用不建立数据库连接 | regression、人工复核 |
| AC02 | 测试连接不回退 DATABASE_URL，按完整连接参数拒绝非回环主机与 hostaddr、非 quietseat_test 库名、非 PostgreSQL 协议、课程库、service、多主机及查询参数改写，并对最终实际连接目标做反向校验；应用连接拒绝指向 quietseat_test | regression、db、人工复核 |
| AC03 | 连接 A 插入并提交后连接 B 独立查询可见，再由独立事务清理；异常退出回滚并保留原异常且新连接看不到写入；事务连接在正常与异常路径均关闭并从 pg_stat_activity 消失 | db、regression、人工复核 |
| AC04 | 真实数据库用例仅操作 audit_logs 本轮临时测试行并清理，执行前后业务数据、9 张表行数、演示身份与受限用户数等快照与 M2 基线一致，允许自增序列正常增长且未重置，无清库或 DDL 操作 | db、人工复核 |
| AC05 | 未配置数据库时 GET /api/health 经回环 Vite 代理仍返回 HTTP 200 与完整约定 JSON，健康检查不依赖数据库 | api、人工复核 |
| AC06 | M2 验收单与索引同步到本工作树，README 与设计文档的配置和事务边界说明与实现一致且无真实凭据，静态检查与回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；静态检查与完整 pytest 及前端类型检查和构建属于 regression。本项无用户可见前端改动，不做真实浏览器业务流程联调，API 层仅以回环服务与 Vite 代理复核健康接口。真实数据库操作仅在 quietseat_test 进行，若出现配置无法加载、隔离被绕过、事务未回滚、连接未释放、业务数据或表行数快照变化、序列被重置或需要写入 DDL 与演示数据，立即保留现场并 block 或 fail，不放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M3.2 或启动 Harness 改造。
