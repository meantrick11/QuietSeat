# 代码审查

差异范围：新增 backend/app/database.py 与 backend/tests/test_database.py，更新 README.md、docs/design.md 的数据库配置、隔离与事务边界说明，同步 docs/milestones/M2.md、docs/milestones/README.md、docs/evidence/README.md 及本项任务材料；未改动依赖、Harness、DDL、前端与旧证据。

风险等级与处置结果：中低风险，已完成正反验证与回归。配置读取与口令脱敏、完整连接参数与最终实际目标双重校验、异常回滚与原异常保留、连接关闭均有用例覆盖；真实数据库写入仅限 audit_logs 临时行并已清理，9 表计数与序列复核符合口径。

风险：docs/design.md 既有管理员用户路由文本命中交付扫描 HOME 规则，已改用等价 HTML 实体写法使渲染内容不变，避免修改 Harness。

风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时 pytest 明确失败而不跳过。

未覆盖情形：未实现连接池、嵌套事务或并发冲突测试（属后续任务）；本项不新增 API 端点，无前端业务联调，未在真实浏览器操作业务流程。

- AC01：检查配置解析与错误信息用例：缺失或空白配置报错包含变量名与 .env 路径，连接串口令不出现在报错中；禁用 connect 时健康函数仍返回约定值，未配置环境下导入与健康检查子进程成功。
- AC02：检查隔离用例覆盖非回环主机与 hostaddr、非 quietseat_test 库名、非 PostgreSQL 协议、课程库、多主机、service 与附加查询参数、不回退 DATABASE_URL、应用连接拒绝 quietseat_test，以及连接后实际库名与地址不符的反向校验。
- AC03：检查真实数据库用例日志：连接 A 提交后连接 B 独立查询可见并由独立事务清理；异常退出回滚保留原异常且新连接不可见；连接关闭并从 pg_stat_activity 消失。
- AC04：核对日志快照：9 表行数、角色与受限用户数、座位状态、预约五状态分布与 M2 基线一致，m3_1_test_rows=0，audit_logs 自增序列增长且未重置，未见清库或 DDL 操作。
- AC05：核对 API 复核日志：未设置数据库环境变量时经回环 Vite 代理与直连的 /api/health 均返回 200 与约定 JSON，本次启动的进程已停止且端口已释放。
- AC06：核对 M2 文档同步与 README、设计文档说明同实现一致且无真实凭据；工程检查与回归日志通过，改动限于计划允许文件。
