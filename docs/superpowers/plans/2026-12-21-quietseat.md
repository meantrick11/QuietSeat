# 静隅 QuietSeat 实施计划

**目标**　从独立空库和源码复现学生选座、预约、签到、管理员维护及数据库实验，交付源码与期末报告。

**架构**　Vue 3 + TypeScript → FastAPI → Psycopg 原生 SQL → PostgreSQL。时间冲突由两条 GiST 排斥约束保证。界面优先实现学生预约流程。

**输入**　[业务规则](../../requirements.md) · [接口和界面设计](../../design.md) · [建库说明](../../../database/README.md)

**跟踪**　[用例表](../../acceptance.md) · [验收记录](../../evidence/README.md) · [期末交付](../../delivery.md)

## 执行规则

所有路径相对项目根目录。按 M0 至 M9 顺序推进，每次只处理一个编号。按 [执行手册](../../harness.md) 用 create 新建任务分支，写独立计划并等待批准，逐步执行与实测，提交证据后停止。仅凭用户明确验收才可通过 accept 勾选，验收封存后提交推送任务分支，获授权合入、回归并发布 develop 后再运行 archive。阶段退出条件不得自动授权下一项。

初始化时 M0.1、M0.2、M0.3、M1.1 已有产物，原勾选仅反映已创建，现统一保留为待用户核验。首个新增任务 M0.4 可基于现有产物规划联调，无需重新生成骨架。进入 M1 的实际建库工作前需核对 M0 全部验收。

后端测试在 backend/ 执行 ..\.venv\Scripts\python.exe -m pytest -q tests/对应文件。前端在项目根执行 npm.cmd --cache .cache/npm --prefix frontend run build。所有数据库行为用例仅在已确认的独立测试库执行。每项证据存放在 docs/tasks/active/任务编号/evidence/round-NN/，验收后移至对应 archive/ 目录，记录版本、命令、实际值、预期值和差异。

## M0　工程初始化与联调

- [x] M0.1 建立独立 Git 分支、README、AGENTS、环境样例、忽略与编辑器规则。运行 git status -sb，确认没有带入其他实验。
- [ ] M0.2 创建 backend/app/main.py 和 tests/test_health.py。执行 python -m pytest -q tests/test_health.py，断言 HTTP 200 与完整响应体。
- [ ] M0.3 建立 frontend/src/App.vue、Vite 代理与类型配置，创建 scripts/check_project.py 静态检查。
- [x] M0.4 确认安装权限后按 README 准备隔离环境，记录实际版本与 package-lock.json，执行构建并验证 A01。

**退出条件**　静态检查、隔离环境 pytest、前端类型检查与构建全部通过。保存联调成功及断开两种状态截图。

## M1　数据库结构与完整性

- [ ] M1.1 起草 database/01_schema.sql、02_constraints.sql、init.sql 和 check.sql，覆盖 9 张表与 R02、R04。此项仅代表脚本存在。
- [ ] M1.2 明确目标与写库授权后，在独立空库按 database/README.md 初始化并执行 A02。保存表清单及约束定义。
- [ ] M1.3 新建 database/tests/integrity.sql，在可回滚事务内构造两用户、两座位，使用独立保存点或异常块验证 A03、A04。任一意外成功或异常类型不符应使脚本失败。
- [ ] M1.4 将主键、候选键、外键与函数依赖整理到 docs/data-dictionary.md，逐表说明 3NF，解释审计快照和布局 JSON 的用途。

**退出条件**　psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/integrity.sql 退出码 0，A02～A04 均有实测依据，测试记录已回滚。

## M2　演示数据与查询基线

- [ ] M2.1 编写 scripts/generate_demo_data.py，支持固定随机种子、基准日期和只预览模式。指定目标库前拒绝写入。创建 5 间房、216 座、300 学生和 2 名管理员，演示密码按确认的哈希方案生成。
- [ ] M2.2 生成最近 90 天约 1 万条历史预约，覆盖 5 种状态，并准备可签到、待违约、空闲及维修座位。避免同用户和同座历史重叠。
- [ ] M2.3 编写 database/examples/baseline.sql，按房间计数、检查孤儿引用及时间冲突，执行 A05。重复导入应拒绝或安全跳过，禁止清库。

**退出条件**　记录生成参数、各表实际行数、各状态分布，A05 通过。保留两个学生与一个管理员的演示身份说明，不公开真实凭据。

## M3　认证与空间查询

- [ ] M3.1 在 backend/app/database.py 加入连接和事务边界，读取根目录 .env，缺失配置时明确报错。tests/test_database.py 验证测试库隔离、异常回滚与连接释放。
- [ ] M3.2 编写 app/api/auth.py、services/auth.py、repositories/users.py，实现 login、me、logout、密码校验、会话过期和角色校验。tests/test_auth.py 覆盖 A06。
- [ ] M3.3 在 database/05_functions.sql 实现 get_available_seats，输入房间与起止时间，返回可用座位集合。加入初始化顺序，结合 app/api/rooms.py 返回列表、详情、布局、开放时间及可用数量。
- [ ] M3.4 用 tests/test_rooms.py 验证 A07，核对列表数量和布局数量，确认不会泄露其他用户信息。

**退出条件**　A06、A07 通过，保存脱敏请求响应与可用座位 SQL 对账结果。健康检查继续不依赖数据库。

## M4　预约闭环与超时处理

- [ ] M4.1 建立 tests/test_reservations.py，覆盖 A08～A11。实现 app/services/reservations.py 与 repositories/reservations.py，按技术设计加锁、核算额度、映射冲突并回滚。
- [ ] M4.2 在 app/api/reservations.py 提供创建、本人列表、详情、取消、签到、签退。以条件更新保证重复请求不改变终态。
- [ ] M4.3 在 database/05_functions.sql 增加 process_expired_reservations 和 calculate_study_minutes，配合 app/services/expiry.py 周期与按需调用。tests/test_expiry.py 使用受控时钟验证 A10、A12。
- [ ] M4.4 新建 database/06_triggers.sql，阻止非法回退并维护 updated_at。测试直接 SQL 修改终态被拒绝，补充初始化入口。

**退出条件**　A08～A12 通过。每次失败前后对比预约、违约、限制记录，确认不发生部分提交。保存边界测试输出。

## M5　学生端交互与视觉

- [ ] M5.1 在 frontend/src/router/、api/、views/student/ 和 views/Login.vue 实现登录、首页、空间列表、权限导航及登录过期处理，接入 M3。
- [ ] M5.2 用 components/SeatMap.vue、TimePicker.vue 和预约确认栏渲染数据库坐标。实现日期、设施筛选、键盘选座、移动端缩放和选中反馈。
- [ ] M5.3 接入 M4 的创建、取消、签到、提前结束及历史记录。模拟两个浏览器同时选座，验证 409 后保留时间并刷新。
- [ ] M5.4 执行 A13，检查窄屏、加载、空列表、失败重试和慢请求乱序，保存两种视口截图和构建日志。

**退出条件**　用户从登录到结束自习无需手动操作数据库，刷新后结果一致，页面无未处理异常，A13 通过。

## M6　管理端与审计

- [ ] M6.1 在 backend/app/api/admin.py、services/admin.py 实现空间创建、开放计划、临时闭馆、座位维护、用户限制与预约查询。维护与预约共享锁定顺序。
- [ ] M6.2 在 database/06_triggers.sql 实现 write_audit_log，记录修改前后允许字段、操作人和原因。排除密码、令牌和会话明细，回滚操作不留日志。
- [ ] M6.3 在 frontend/src/views/admin/ 接入列表、筛选、编辑、管理取消、违约及日志查询。tests/test_admin.py 执行 A14、A15，含维护与预约同时发生。

**退出条件**　A14、A15 通过，保留维护成功、冲突拒绝、普通学生越权拒绝和脱敏审计样例。

## M7　统计与数据展示

- [ ] M7.1 创建 database/04_views.sql，提供 v_reservation_details、v_room_capacity、v_user_study_stats、v_daily_room_stats。按依赖更新 init.sql。
- [ ] M7.2 编写 database/examples/statistics.sql，覆盖日期补零、时段交集、热门座位窗口排名和从未预约座位。实现 app/api/statistics.py 的个人、看板与热力图接口。
- [ ] M7.3 接入学生学习日历、管理员趋势与时段热力图。tests/test_statistics.py 用 A16 固定数据核对 SQL、接口与页面，覆盖零分母。

**退出条件**　A16 通过，每张图能指向对应 SQL、样本和实际结果。保存同一时间范围的三方对账。

## M8　并发、回滚与性能实验

- [ ] M8.1 编写 scripts/test_concurrency.py，使用 20 个身份、独立连接与同步起跑，执行 A17。另测同用户不同座位及日额度争用，逐轮保存 HTTP 结果和数据库行数。
- [ ] M8.2 在 backend/tests/test_transactions.py 注入仅测试环境可用的事务异常，执行 A18，核对预约和审计同时回滚。
- [ ] M8.3 在独立性能库生成约 10 万条预约，运行 database/benchmarks/history.sql。保留完整性索引，按 A19 对比新增 database/03_indexes.sql 前后计划。
- [ ] M8.4 全量执行 pytest 和前端构建，按实测收益决定保留哪些普通索引，更新 init.sql 和性能章节。

**退出条件**　A17～A19 通过，保留原始输出与解释。耗时没有降低也须如实记录，不能只展示最快一次。

## M9　交付与答辩

- [ ] M9.1 按 [交付说明](../../delivery.md) 整理数据字典、E-R 图、状态机、界面截图和实测结果，生成 docs/实验五_期末项目报告.docx。
- [ ] M9.2 从干净副本按 README 复现安装、独立空库初始化、数据生成、登录和核心预约，执行 A20，修正遗漏步骤。
- [ ] M9.3 检查交付包不含 .env、版本库、依赖缓存、个人真实数据或本机绝对路径。计时演练并记录已知局限。

**退出条件**　A01～A20 逐项有证据。源码、SQL、运行说明和报告能独立打开，演示在 8 分钟内完成。P2 不阻塞交付。
