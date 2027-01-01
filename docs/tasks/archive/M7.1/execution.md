# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对交接包与当前基线：`develop`/`origin/develop` 为 `f042643`，相对 `6c97b55` 仅治理工具/文档/归档变化，`database/` 未变更；冻结四视图粒度、字段类型、空值、过滤与不适用范围。
- [x] S02 只读前置核对 `127.0.0.1:5432/quietseat_test`：数据库 quietseat_test、用户 postgres、schema public、无既有视图、`calculate_study_minutes(timestamptz,timestamptz,timestamptz,timestamptz)` 存在，九表基线 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，正式触发器 10，M71 标记与探针 schema 均为 0。
- [x] S03 先编写 `database/tests/views.sql` 独立反例与对账脚本，期望值由固定夹具与手算基础行给出，不自证。
- [x] S04 在视图缺失时运行 `views.sql`：退出码 3，报错 `M71 四视图缺失或不是普通视图`，失败可复现并随事务回滚。
- [x] S05 实现 `database/04_views.sql` 四普通视图：复用 `calculate_study_minutes`，不读会话/敏感数据，不写库，不固化当前时钟、比率或历史容量。
- [x] S06 更新 `database/init.sql` 为 `01_schema → 02_constraints → 05_functions → 04_views → 06_triggers`，单事务在线安装四视图成功（4 个 CREATE VIEW）；同步 `database/README.md`、`docs/design.md`、`docs/data-dictionary.md`、`README.md` 的视图契约与边界说明。
- [x] S07 运行 `python scripts/check_project.py` 与 `git diff --check` 通过；核对无新增依赖或锁文件变化，既有测试的 `05_functions.sql` 先于 `06_triggers.sql` 断言仍成立，静态复核脚本与文档无敏感内容。
- [x] S08 准备并保存 precheck、安装、初始失败与本地自检原始输出于 `.cache/m71/`；规划正式轮次内的安装/重复/失败回滚、对象与数据指纹、临时夹具清理及另一独立会话记录保留验证材料。

## 限定返工（round-02）

- 按用户原话执行 `reject → retry`，保留 round-01 全部封存证据与自动清单；未修改四个正式视图业务语义，未删视图或重建数据库。
- 新增只读 `database/tests/views_digest.sql`：稳定排序定义摘要覆盖既有表、列、约束、索引、触发器、函数、序列定义与既有视图（排除四个新增正式视图），九表数据按固定格式输出行数与非明文内容摘要，四个新增正式视图与允许变化的序列值分别单列。
- 加强 `database/tests/views.sql`：在任何夹具写入/测试对象创建前校验 `current_database()`、`inet_server_addr()`、`inet_server_port()` 仅允许 `127.0.0.1:5432/quietseat_test`；通过事务临时函数验证合法目标通过及 7 类受控非法 database/host/port/空值被拒绝，不连接其他数据库；保留原有 A16、时间边界、跨房、错误候选、跨会话清理等全部测试。
- 重复安装、故意失败回滚、`views.sql` 夹具清理与跨会话持久清理前后稳定摘要均一致；序列值变化单列为允许项；首次安装前未采集摘要不补造，本轮以已含四视图的首次安装后状态为复验基线。
