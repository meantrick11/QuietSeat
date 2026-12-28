# 代码审查

差异范围：新增 backend/app/api/auth.py、backend/app/services/auth.py、backend/app/repositories/users.py、backend/tests/test_auth.py 与三个包初始化文件；修改 backend/app/main.py 挂载认证路由与统一错误体；更新 README.md、docs/design.md 认证说明及本项任务材料；未改动数据库结构、依赖、前端、Harness 与旧证据。

风险等级与处置结果：中低风险，已完成正反验证与回归。口令校验按 M2.1 scrypt 参数重算并以常量时间比较，异常或超参数哈希直接拒绝；会话令牌随机生成且数据库只存 SHA-256 摘要；Cookie 属性与 HTTPS Secure、错误体统一、学生 403 与管理员通过均有测试；真实数据库用例仅创建并清理本轮临时账号与会话，基线与序列核对一致。

风险：真实数据库认证用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过。

风险：回环 API 证据以 test 配置档启动应用验证认证接口，生产应用仍默认 app 配置档读取 DATABASE_URL 并拒绝 quietseat_test。

未覆盖情形：前端登录页与真实浏览器业务流程属于 M5.1；管理员业务接口属于 M6，本项只验证 require_admin 依赖；写操作来源校验、登录限流与会话批量清理不在本项范围。

- AC01：核对登录接口、Cookie 属性、会话摘要存储及错误凭据响应：正确登录返回本人且无密码或令牌摘要，Cookie 为 HttpOnly、SameSite=Lax、HTTPS 下 Secure，sessions.token_hash 为令牌 SHA-256 摘要，错误口令、未知与停用账号统一 401。
- AC02：核对 me、过期、伪造、登出与复用场景：携带有效会话返回本人 id 与 role，无 Cookie、伪造令牌、过期会话与登出后旧令牌均 401，登出删除对应会话记录并清除 Cookie。
- AC03：核对角色依赖与错误体：学生访问管理员受保护范围返回 403 与 code/message，管理员返回 200，响应和日志不含原始 SQL 异常、口令或令牌。
- AC04：核对数据库快照日志：9 表行数、角色与受限用户数、维修座位与预约计数同 M2 基线一致，temp_users=0、sessions=0，自增序列增长且未重置，无清库或 DDL 操作。
- AC05：核对回环代理日志：登录、错误口令、me、学生越权、管理员检查、登出与复用旧会话状态码及响应体符合设计，Set-Cookie 属性脱敏记录，进程停止并清理临时账号。
- AC06：核对文档同步内容与检查日志：README 与设计文档说明同实现一致且无真实凭据，静态检查与完整回归通过，改动限于计划允许文件。
