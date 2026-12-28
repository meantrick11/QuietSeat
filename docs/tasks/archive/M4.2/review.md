# 代码审查

差异范围：新增 backend/app/api/reservations.py 与 backend/tests/test_reservations_api.py；修改 backend/app/main.py 挂载预约路由与 ReservationError 处理；在 backend/app/services/reservations.py 与 backend/app/repositories/reservations.py 仅补充分页计数与 limit、offset 查询；更新 docs/design.md、README.md 与本项任务材料；未修改数据库结构、约束、函数、认证、房间、依赖、前端、Harness 与旧证据。

风险等级与处置结果：中风险，已完成正反验证与回归。全部预约接口复用认证当前用户依赖，创建请求禁止额外字段，操作人不能由客户端指定；动作接口只调用 M4.1 条件更新服务，重复取消、签到与签退返回相同记录且时间戳与终态不变；错误集中映射为状态码与 code、message；列表分页使用参数化 SQL 且保留原有服务函数与测试；临时数据清理后基线与序列核对一致。

风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过。

风险：回环证据使用 test 配置档与可覆盖时间依赖，生产入口默认使用真实 UTC 时间与 app 配置档。

未覆盖情形：前端预约页面与真实浏览器业务流程属于 M5；管理取消属于 M6；到期结算与限制触发属于 M4.3；终态非法回退触发器属于 M4.4；高并发争用属于 M8。

- AC01：核对接口创建与错误映射断言及日志：未登录 401，创建 201 字段白名单无 user_id，额外字段 422 VALIDATION_ERROR，规则与闭馆与维修座位 422 INVALID_RESERVATION，受限账号 403 ACCOUNT_RESTRICTED，座位与用户冲突及额度 409 对应 code，停用账号由认证层返回 401 且 ACCOUNT_DISABLED 由 M4.1 服务测试覆盖。
- AC02：核对列表分页与归属断言：items 与 total、默认与多页切片及排序正确，非法分页 422，本人详情 200，他人与不存在统一 404 NOT_FOUND。
- AC03：核对动作幂等与状态冲突断言：重复取消、签到、签退 200 且响应与数据库终态与首次时间戳不变，跨状态动作 409 RESERVATION_STATE_CONFLICT，他人操作 404，服务端时间由依赖提供。
- AC04：核对全生命周期日志：创建、取消、签到边界、提前签退与完成后他人重订流程状态码与响应字段符合设计，响应与日志无 SQL、回溯、密码摘要、令牌或内部归属字段，M4.1 服务测试保持通过。
- AC05：核对回环代理日志：未登录 401、登录、创建 201、列表详情、取消与重复取消 200、跨状态 409、他人 404、签到与重复签到 200、签退与重复签退 200、重订 201，清理后 users=302、sessions=0，进程停止且端口释放。
- AC06：核对数据库快照与回归日志：9 表行数与演示基线一致、临时标记为 0、序列未重置；设计与 README 说明同步；静态检查、完整 pytest 与前端构建通过，改动限于计划允许文件。
