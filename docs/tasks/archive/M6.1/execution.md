# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对 AGENTS、harness、路线图、需求 R03–R10、A14/A15、M6 交接与现有 `require_admin`、`database.transaction`、学生预约锁序、两条排斥约束与 06_triggers 触发器，冻结管理端字段、错误码、锁序与批准的五项决策。
- [x] S02 编写管理鉴权与白名单测试：枚举管理路由的匿名、过期、停用、学生、受限学生 401/403，伪造 operator_id/role 与未知字段 422，鉴权先于对象存在性、同源写防护与敏感字段不泄露均落在真实数据库测试中。
- [x] S03 编写空间与冲突测试：重复楼宇楼层名称、座号、坐标、负坐标、非法旋转、重复星期、逆序时段整笔回滚；验证未来其他周同星期计划冲突、不同星期/其他房间/相邻边界、座位停用/维修冲突与恢复语义、闭馆并集与重复请求。
- [x] S04 编写真实 PostgreSQL 独立连接与同步屏障并发测试，覆盖同座维修、计划缩短、临时闭馆的学生先提交、维护先提交、维护强制回滚、两管理员 expected 冲突、相同闭馆重复与不同合法闭馆；记录锁等待、完成顺序、HTTP 结果与独立连接对账。
- [x] S05 编写管理取消后重新抢座自动化反例与锁等待时间边界测试：甲预约、维修被拒、取消后乙重订再被拒；管理取消等待跨签到截止、等待期间签到、终态与已取消幂等；用户限制等待期间时间到期与旧值竞争均在锁后重判。
- [x] S06 挂载 `/api/admin` 路由与 AdminError 处理器，复用 `require_admin`，实现字段白名单、额外字段拒绝、非空白原因、同源写防护与既有学生错误体兼容。
- [x] S07 实现房间/座位查询、嵌套创建、房间与座位 PATCH、真实坐标初始座位、固定 DISABLED、无默认布局、锁内 expected 比较、冲突明细与重复资源映射；停用房间仍可配置。
- [x] S08 实现周计划 PUT 与闭馆 GET/POST：房间行锁、全部受影响上海星期与未来同星期检查、左右开闭边界、新闭馆与已有闭馆并集检查、相同起止 DUPLICATE_RESOURCE、不同合法闭馆分别成功。
- [x] S09 实现学生列表与限制/解除：仅 STUDENT 字段与目标，锁用户行后取当前时间，校验 restricted_until 未来或 null、expected_updated_at 旧值与越权字段；解除不删除预约或违约，重复按用户过期扫描不重新处罚旧违约。
- [x] S10 实现预约查询与稳定分页，以及管理取消短事务：预约行锁后重新采样服务端时间，仅 BOOKED 且早于开始后 15 分钟可取消，已签到/终态/过期待结算 409，重复取消保留首次原因与时间，签到竞态屏障仅一个合法转换生效。
- [x] S11 在统一管理写事务入口调用 `set_write_context` 设置事务局部 `quietseat.operator_id` 与 `quietseat.audit_reason`，用直接连接验证提交/回滚后不泄漏；核对未创建审计触发器、未写 audit_logs、未改 database/ 结构。
- [x] S12 运行目标 pytest 与真实数据库并发/反例测试：`tests/test_admin.py` 9 项、`tests/test_admin_concurrency.py` 20 项全部通过；并发日志记录 lock_wait、锁顺序、HTTP 状态、提交/回滚后配置与独立对账 anomalies=0。
- [x] S13 运行完整后端 105 passed、前端 20 套件 101 项通过、静态检查通过；临时启动回环测试档案 uvicorn 与 Vite，ego-browser 以真实临时管理员/学生完成既有管理员占位页与首页只读烟测，截取 1440×900 与 390×844 PNG 并核对实际尺寸，页面无未处理错误。
- [x] S14 清理临时 UI 账号与会话后核对九表与演示快照一致（users=302、rooms=5、seats=216、schedules=35、reservations=10000、violations=800、audit_logs=0、sessions=0，序列未重置）；核对改动限于计划允许文件，临时辅助脚本已删除；Harness static/build/regression 自动证据与 admin-api、admin-db、admin-ui 人工证据已采集，待预检与复核。


## 限定返工记录（round-02）

- 先补充失败反例并复现：`date=9999-12-31` 与闭馆 `from=2026-01-01&to=9999-12-31` 在计算次日上界时抛出 OverflowError；JSON `position_x=true` 被 Pydantic 自动转换为 1 并创建房间，数字时间戳闭馆/用户限制被自动转换，坐标上溢未在进入数据库前拒绝；目标锁等待证据仍使用全库 wait_event_type='Lock' 计数。
- 修复日期边界：统一使用上海日区间助手，无法构造上界返回 422 VALIDATION_ERROR；正常日期、跨年、闰日与 9999-12-30 可查询，9999-12-31 与非法日期返回 422，无全局 Exception 捕获。
- 修复严格类型：管理写接口 JSON 模型使用 StrictStr/StrictInt/StrictBool 与范围约束，带偏移 ISO 字符串校验器拒绝数字时间戳与无偏移时间；服务层补充坐标 integer 上界与非负范围；新增正反用例验证 422 且无数据库残余，边界合法值可创建。
- 强化并发锁证据：测试记录 waiter/blocker 的 PostgreSQL backend PID，使用 pg_stat_activity 与 pg_blocking_pids() 证明指定等待连接正被目标持锁连接阻塞，并保留同步屏障、有限超时、HTTP 结果与终局数据库断言；新增无关全局锁等待不能通过目标阻塞关系断言的 LOCK_HELPER 反例。
- 修正统计口径：round-01 原始证据保持不变；round-02 按结构化日志实际统计 23 条 CONCURRENCY 事件均包含目标 blocking_pids 锁关系，其中 11 条使用 `_reconcile` 的 anomalies=0，另 12 条按各自操作配置、闭包行数、用户限制字段、预约终态与时间戳等数据库断言核对；报告逐类说明依据。
