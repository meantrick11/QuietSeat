# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 已核对设计接口契约、M4.1 服务错误码与重复幂等语义，确定路由路径、请求与响应字段、公共预约表示、默认分页与错误映射口径。
- [x] S02 已先编写 backend/tests/test_reservations_api.py，运行 pytest 确认因缺少 app.api.reservations 报 ModuleNotFoundError 失败，未实现前为红。
- [x] S03 已在 app/repositories/reservations.py 与 app/services/reservations.py 补充计数与 limit、offset 分页查询函数，保持 M4.1 既有服务函数签名、排序与测试不变。
- [x] S04 已实现 app/api/reservations.py 的创建、本人列表与详情路由、请求模型与服务端时间依赖，并在入口挂载预约路由与 ReservationError 错误处理。
- [x] S05 已实现取消、签到与签退动作路由，复用 M4.1 带状态与时间条件的服务更新并返回统一预约表示，未增加管理取消或到期结算。
- [x] S06 已补充接口用例覆盖未登录 401、创建 201 与额外字段与规则与受限与冲突与额度错误映射、列表分页与非法分页 422、归属隐藏 404、取消与签到与签退全流程、重复动作响应不变与跨状态 409、字段白名单与无敏感信息；修正冲突用例的日期与配额选择后 tests/test_reservations_api.py 4 passed。
- [x] S07 已在 quietseat_test 运行预约服务与接口测试并通过：tests/test_reservations.py 6 passed 与 tests/test_reservations_api.py 4 passed，完整后端 pytest 61 后增至 65 passed；全生命周期状态与数据库终态、首次时间戳一致。
- [x] S08 已核对测试前后 9 表行数与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；临时数据无残留，自增序列正常增长未重置。
- [x] S09 已更新 docs/design.md 与 README.md 的预约接口、响应字段、分页、错误码与幂等说明，工程检查通过且既有认证、房间与健康接口测试保持通过。
- [x] S10 已以回环 uvicorn（test 配置档与时间依赖覆盖）经 Vite 代理复核未登录 401、登录、创建 201、列表与详情、取消与重复取消 200 响应不变、已取消签到 409、他人 404、13:49:59 签到 409、13:50 签到 200、重复签到 200 响应不变、14:30 签退 200、重复签退 200 响应不变、已完成取消 409、他人重订余段 201；临时账号、房间与预约已清理，端口释放，改动范围与敏感信息扫描干净。
