# 代码审查

差异范围：新增 database/05_functions.sql、backend/app/api/rooms.py、backend/app/services/rooms.py、backend/app/repositories/rooms.py、backend/tests/test_rooms.py；修改 database/init.sql 引入初始化顺序、backend/app/main.py 挂载房间路由与错误处理、database/README.md、README.md、docs/design.md 及本项任务材料；未改动既有表结构、排斥约束、认证实现、依赖、前端、Harness 与旧证据。

风险等级与处置结果：中低风险，已完成正反验证与回归。函数以 Asia/Shanghai 同日、周开放区间、闭馆与 BOOKED、CHECKED_IN 预约左闭右开重叠计算可用座位，真实数据库用例覆盖维修、停用、闭馆、未开放、已预约、邻接时段、无效输入与停用房间；接口层要求登录会话并统一 401、422、404 错误体，座位字段白名单与响应断言确认不泄露他人身份；临时测试数据按依赖顺序清理，基线与序列核对一致。

风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过。

风险：本轮开始时本地 PostgreSQL 未运行，已用既有安装的 pg_ctl 启动同一数据目录完成验证，未修改系统服务配置。

风险：init.sql 引入 05_functions.sql 的顺序经工程检查静态核对并在已有 quietseat_test 实际应用函数，未新建空库完整重跑初始化。

未覆盖情形：前端空间探索、选座交互与真实浏览器业务流程属于 M5；房间与座位维护写入接口属于 M6；M3.4 的 A07 完整切换用例不在本项范围；本项不涉及预约创建与并发冲突。

- AC01：核对函数定义、签名与真实数据库日志：返回列与排序正确，BOOKED、CHECKED_IN、维修、停用、闭馆、未开放、跨日、逆序与停用房间均不可选，相邻时段释放，演示房间边界查询为 48 与 0。
- AC02：核对房间列表、详情、开放计划接口与错误日志：未登录 401，合法请求返回房间资料、周计划、布局配置与可用数量，非法或缺省时间 422 VALIDATION_ERROR，不存在或停用房间 404 NOT_FOUND。
- AC03：核对布局与可用数量接口：available 布尔值与 get_available_seats 集合一致，维修与停用保留展示但不可选，列表、布局与可用数量在时间与设施筛选切换下与 SQL 计数一致，闭馆与未开放为 0。
- AC04：检查接口响应与测试断言：座位字段使用白名单校验，响应与日志不含预约人账号、user_id、会话令牌或 SQL 异常。
- AC05：核对数据库快照日志：9 表行数、角色与受限用户数、维修座位与预约计数同基线一致，临时用户与临时房间标记为 0，序列增长未重置，未见表结构或约束改动。
- AC06：核对初始化顺序、数据库说明、README 与设计文档内容，工程检查、完整 pytest 与前端回归通过，改动限于计划允许文件。
