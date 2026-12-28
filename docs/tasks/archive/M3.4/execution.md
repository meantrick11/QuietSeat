# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 已核对 A07 与 M3.3 测试覆盖，列出有效时段、相邻时段、开放时段、闭馆相邻与重叠、开放外、未开放周末、维修、停用、BOOKED 与 CHECKED_IN 已预约及设施单选组合的验证矩阵。
- [x] S02 已扩展 backend/tests/test_rooms.py，以 7 个时间场景与 12 组设施筛选交叉验证可用座位号与数量，同 get_available_seats 与筛选 SQL 及手工期望集合逐项对账，邻接释放，维修与停用座位始终不可选。
- [x] S03 已补充列表 total、分页 page 与 page_size 切片、所有启用房间的列表 available_count、布局 available_count 与 available=true 集合、可用数量接口及 SQL 计数对账，覆盖演示房间与临时场景。
- [x] S04 已补充房间列表、详情、开放计划、布局、可用数量与错误响应顶层与嵌套字段白名单，断言预约学生 id、用户名、姓名、会话令牌与 user 相关字段及原始 SQL 异常不出现在响应中。
- [x] S05 已运行 tests/test_rooms.py 核对现状满足 A07，7 passed，未暴露实现缺口，无需修改业务代码或函数。
- [x] S06 已运行工程检查与完整后端 pytest：check_project 通过，backend pytest 55 passed；执行后 9 表基线与演示快照一致：users=302、temp_users=0、study_rooms=5、temp_rooms=0、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，临时数据无残留，序列未重置。
- [x] S07 已以回环 uvicorn 与 Vite 代理执行 3 个时段与 5 组设施切换，列表、布局、可用数量与 SQL 计数全部一致（有效时段 48 与筛选 23、7、16、8，开放外均为 0 且布局保留全部座位），不存在房间 404 与错误体正确，临时账号清理。
- [x] S08 已复核改动范围仅为 backend/tests/test_rooms.py 与本项材料，业务代码、函数、文档与依赖无改动，敏感信息与临时文件无残留。
