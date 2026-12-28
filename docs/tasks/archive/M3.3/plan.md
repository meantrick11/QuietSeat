# M3.3 · 可用座位函数与房间查询接口

## 建设背景
M3.1 与 M3.2 已提供数据库事务边界、认证会话与角色依赖，但数据库仍只有表、约束与演示数据，尚无查询可用座位的统一口径，后端也没有房间列表、详情、布局、开放计划与可用数量接口。前端空间探索与选座需要与排斥约束一致的可用座位结果，维修、停用、闭馆、未开放与已预约座位的判定目前只停留在需求与设计文字中。

## 建设目标
以数据库函数统一计算可用座位，并提供房间列表、详情、布局、开放计划与可用数量查询接口。

## 预期成果
新增 database/05_functions.sql 定义 get_available_seats 并纳入初始化顺序；后端新增 app/api/rooms.py、app/services/rooms.py、app/repositories/rooms.py 与 tests/test_rooms.py，挂载 GET /api/rooms、/api/rooms/{id}、/api/rooms/{id}/schedule、/api/rooms/{id}/seats、/api/rooms/{id}/availability。接口依据房间与座位启用状态、周开放区间、临时闭馆与有效预约重叠计算可选座位，邻接时段自动释放，维修与停用座位不可选，响应不包含任何预约人身份；同步数据库说明、设计文档与 README。

## 实施方案
影响范围限于数据库函数脚本与初始化顺序、后端房间只读接口及其测试、相关文档；不修改既有表结构与两条排斥约束、认证实现、前端与 Harness，不新增依赖。
- 数据库函数：database/05_functions.sql 以 CREATE OR REPLACE FUNCTION 定义 get_available_seats(p_room_id bigint, p_start_time timestamptz, p_end_time timestamptz)，STABLE SQL 返回 seat_id、seat_number、position_x、position_y、rotation、has_power、is_window、is_quiet，按 seat_number 排序。仅当起止时间有效、换算 Asia/Shanghai 后属同一本地日期、完整落在该 ISO 星期开放区间、房间启用且无闭馆重叠时，返回房间内 ACTIVE 且不存在与其左闭右开区间重叠的 BOOKED 或 CHECKED_IN 预约的座位；输入无效、跨日、未开放、闭馆或房间停用返回空集，邻接时段因半开区间自然释放。
- 初始化与数据库说明：database/init.sql 在 02_constraints.sql 后引入 05_functions.sql；已有 quietseat_test 仅应用 05_functions.sql 的函数定义，不重建表；database/README.md 补充函数契约、初始化顺序与已有库升级说明。
- 后端分层：app/repositories/rooms.py 执行房间、周开放计划、座位布局与 get_available_seats 的参数化 SQL；app/services/rooms.py 校验时间与设施参数并组装响应；app/api/rooms.py 只处理请求与响应，复用认证当前用户与数据库配置档依赖。时间参数须为带偏移量的 ISO 8601 且起止成对、start 早于 end，否则返回 422；房间不存在或停用返回 404；错误体沿用 code 与 message。
- 接口契约：GET /api/rooms 支持可选的成对 start_time、end_time 与 has_power、is_window、is_quiet 设施筛选，返回 items 与 total，每项含房间资料、周开放计划与 available_count（未给时间时可用数量为空）；GET /api/rooms/{id} 返回房间详情、布局配置、开放计划与可选时间下的 available_count；GET /api/rooms/{id}/schedule 返回该房间周开放计划；GET /api/rooms/{id}/seats 要求 start_time、end_time 与可选设施筛选，返回按布局字段排序的全部座位及 available 布尔值、available_count，维修与停用座位保留展示但不可选；GET /api/rooms/{id}/availability 返回与 get_available_seats 相同筛选口径的 available_count。
- 测试分层：不连库用例覆盖时间与设施参数校验、错误体与未登录 401；真实数据库用例在 quietseat_test 临时构造房间、座位、周计划、闭馆、预约与账号，验证函数与接口在维修、停用、闭馆、未开放、已预约、相邻时段与设施筛选下的可用集合及数量与 SQL 一致，列表数量与布局数量一致，响应无他人身份字段，finally 清理临时行并核对基线与序列不重置。

## 验收标准
成功条件为 get_available_seats 与接口在各类时间、设施、维修、闭馆、未开放、已预约和邻接场景下结果准确且与设计判定一致，接口返回房间列表、详情、布局、开放计划与可用数量，列表数量与布局数量一致，不泄露其他学生身份，未登录、非法参数与不可见房间返回约定状态与错误体，测试后 quietseat_test 基线与序列符合口径。具体判据见 AC01 至 AC06。本项提供后端只读接口，前端空间探索与选座交互属于 M5，本项不做真实浏览器业务流程联调，API 证据以回环服务与测试客户端记录。

## 风险与应对措施
- 可用口径与排斥约束不一致：函数直接使用左闭右开区间重叠判断与 ASIA/Shanghai 周计划换算，真实数据库用例逐项对比 SQL 结果、隔离约束与边界邻接时段。
- 时区与日期边界错误：统一按 Asia/Shanghai 本地日期与 ISO 星期匹配开放计划，跨日或越界区间返回空集并由接口校验参数。
- 身份信息泄露：座位与可用接口只选择座位、房间与可用字段，不连接或返回预约者、会话信息；测试对响应字段做白名单断言。
- 临时测试数据污染演示库：临时房间、座位、计划、闭馆、预约与账号均带唯一标记，finally 通过独立事务按依赖顺序清理，结束核对 9 表行数与 M2 基线一致，允许自增序列正常增长且禁止重置；不改表结构、不清库、不改演示数据。
- 数据库应用范围：仅允许在 quietseat_test 执行 05_functions.sql 定义函数并操作本轮临时行；配置缺失或需改动既有约束立即保留现场并 block 或 fail。
- 环境缺失：真实数据库用例需要临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；不修改持久环境配置。

## 待决策事项
确认房间只读接口统一要求已登录会话（复用当前用户依赖，未登录返回 401）而非允许匿名访问；建议要求登录以统一身份口径并避免匿名枚举，如选匿名则后续个性化可用信息需另行补授权检查。

---

## 基线与依赖
分支 feat/m3.3-rooms-availability，由已同步的 develop 提交 9f81e9d 经 task.py create 创建；M3.1、M3.2 已验收、合入、发布并归档，M2.1～M2.3 演示数据可用。quietseat_test 含 9 张表、两条命名排斥约束、5 间房、35 条周计划、216 座（4 个维修）、302 账号、10000 条预约与 800 条违约，sessions 为空；init.sql 当前只引入 01_schema.sql 与 02_constraints.sql，尚无 05_functions.sql。项目 .venv 已有 psycopg、fastapi、httpx、pytest、python-dotenv，无需新依赖。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
本计划阶段未连接数据库、未写入数据、未修改环境配置。实施阶段仅允许新增 database/05_functions.sql、backend/app/api/rooms.py、backend/app/services/rooms.py、backend/app/repositories/rooms.py、backend/tests/test_rooms.py，修改 database/init.sql、database/README.md、backend/app/main.py 挂载房间路由、README.md 与 docs/design.md 的房间接口与函数说明，以及写入 docs/tasks/active/M3.3/ 本项材料与 evidence/round-NN 证据。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：执行 05_functions.sql 创建或替换 get_available_seats 函数；写入并清理本轮带唯一标记的临时房间、座位、周计划、闭馆、预约、账号与会话测试行，结束时核对业务数据与 9 表行数同基线一致，允许自增序列正常增长且不重置；禁止修改既有表结构、排斥约束、清库、修改或删除已有演示数据、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不安装或升级依赖，不修改 Harness、scripts、前端、旧证据与其他脚本。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 R03、R04、R07、设计中的房间接口与现有初始化顺序，确定函数输入输出列与可用判定口径。
2. 先编写 backend/tests/test_rooms.py 的函数与接口失败用例，确认未实现前失败。
3. 实现 database/05_functions.sql 的 get_available_seats，返回启用座位并排除未开放、闭馆、维修、停用与有效预约重叠。
4. 更新 database/init.sql 在 02_constraints.sql 后引入 05_functions.sql，并在 quietseat_test 应用函数定义，不改动既有表与数据。
5. 实现 app/repositories/rooms.py 的房间、周开放计划、座位布局与可用座位参数化查询。
6. 实现 app/services/rooms.py 的时间与设施参数校验、登录身份处理和响应组装，不返回他人信息。
7. 实现 app/api/rooms.py 的列表、详情、开放计划、布局与可用数量路由并挂载到入口应用。
8. 在 quietseat_test 运行真实数据库函数与接口用例，比较维修、停用、闭馆、未开放、已预约与邻接时段的可用结果与 SQL 一致。
9. 验证测试前后 9 表行数与演示快照一致、临时数据清理且序列未重置。
10. 更新 database/README、README 与 docs/design 的房间接口与函数说明，复核回环服务响应及改动范围。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | database/05_functions.sql 定义 get_available_seats 并纳入 init.sql 顺序；有效同日且完整落在打开放区间时返回启用座位并排除闭馆、维修、停用与重叠的 BOOKED、CHECKED_IN 预约；相邻时段释放；无效、跨日、未开放、闭馆与停用房间返回空集；返回列与按 seat_number 排序符合契约 | db、regression、人工复核 |
| AC02 | GET /api/rooms、/api/rooms/{id}、/api/rooms/{id}/schedule 返回启用房间资料、周开放计划、布局配置与可选时间下的可用数量；未登录 401，非法或缺省时间参数 422，不存在或停用房间 404，错误体为 code 与 message | api、regression、人工复核 |
| AC03 | GET /api/rooms/{id}/seats 返回全部座位布局字段与 available 布尔值及 available_count，可用集合与 get_available_seats 结果一致，维修、停用、闭馆、未开放与冲突座位不可选，邻接时段释放；列表、布局、可用数量接口在时间与设施筛选切换下数量一致 | api、db、regression、人工复核 |
| AC04 | 房间、座位、布局与可用数量响应及日志不出现任何预约人 id、用户名、姓名、会话令牌或原始 SQL 异常，仅含房间与座位字段 | api、regression、人工复核 |
| AC05 | 真实数据库用例仅创建并清理本轮临时房间、座位、计划、闭馆、预约、账号与会话，执行前后 9 表行数与演示数据快照一致且无残留，自增序列正常增长且未重置，未改动既有表结构与约束 | db、人工复核 |
| AC06 | 05_functions.sql 纳入 init.sql 顺序，database/README、README 与设计文档的房间接口和函数说明与实现一致且无真实凭据，工程检查、完整 pytest 与前端回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实际数据库操作仅在 quietseat_test 进行，若出现可用数量与 SQL 或约束不一致、函数返回空集范围错误、身份信息泄露、测试残留临时数据、快照与序列异常或需要修改既有表结构与演示数据，立即保留现场并 block 或 fail，不放宽断言。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；本项无用户可见前端交互，不做真实浏览器业务流程联调，API 层以回环服务复核房间接口。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M3.4 或启动 Harness 改造。
