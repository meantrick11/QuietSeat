# 代码审查

差异范围：新增 database/06_triggers.sql 与 backend/tests/test_triggers.py；修改 database/init.sql 引入初始化顺序、database/README.md、docs/design.md、README.md 与本项任务材料；未修改既有表结构、CHECK 与排斥约束、05_functions.sql、业务服务、接口、认证、房间、依赖、前端、Harness 与旧证据。

风险等级与处置结果：低中风险，已完成直接 SQL 正反验证与完整回归。状态守卫仅允许状态机规定转换并对终态行拒绝任何 UPDATE，非法操作以 check_violation 失败且原行不变；updated_at 触发器仅在未显式改变该列时赋 now()，保留服务注入与受控时钟值，M4.1～M4.3 全部测试保持通过；触发器具可重复应用语法并已核对定义与基线。

风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过。

风险：终态行拒绝任何 UPDATE，后续如确需修正终态数据需走明确授权的运维流程；M6 审计触发器将扩展同一脚本。

未覆盖情形：M6.2 审计日志触发器与管理员解除限制记录属于 M6；前端与真实浏览器交互属于 M5；触发器仅应用于 quietseat_test，其他已有库需按说明单独应用。

- AC01：核对直接 SQL 用例与日志：四种合法转换与同状态更新成功；BOOKED→COMPLETED、CHECKED_IN→非完成态及三种终态回退与终态字段修改被 check_violation 拒绝且原行不变。
- AC02：核对 updated_at 用例：reservations 与 users 未显式指定时自动更新为当前时间，显式指定值（含受控时间）保留，合法业务字段更新正常。
- AC03：核对脚本与初始化顺序、触发器清单及文档同步：06_triggers.sql 定义两个函数与三个触发器，init.sql 顺序正确，工程检查通过且无真实凭据。
- AC04：核对完整回归：后端 pytest 76 passed，M4.1～M4.3 服务、接口、过期处理与既有功能在触发器下保持通过。
- AC05：核对回环日志：健康、登录、创建、取消与重复取消响应不变、签到、签退与已完成取消 409 均符合契约，数据库终态与响应一致，进程与临时数据清理。
- AC06：核对快照与回归日志：9 表行数、状态分布、违约与受限用户同基线一致，临时标记为 0，序列未重置；静态检查、完整 pytest 与前端构建通过，改动限于计划允许文件。
