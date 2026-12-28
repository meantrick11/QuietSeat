# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 已核对 users、sessions 表结构、M2.1 生成器 scrypt 参数与格式（N=16384、r=8、p=1、16 字节盐、32 字节摘要）及设计中的认证接口、Cookie 与错误约定，确定实现边界。
- [x] S02 已先编写 backend/tests/test_auth.py，运行 pytest 确认因缺少 app.api 报 ModuleNotFoundError 失败，未实现前为红；离线哈希与格式用例随后通过。
- [x] S03 已实现 app/repositories/users.py 的账号查询与会话摘要增删查参数化 SQL，复用 M3.1 transaction() 事务边界。
- [x] S04 已实现 app/services/auth.py 的 scrypt 常量时间校验、随机令牌与 SHA-256 摘要、12 小时有效期、当前用户解析、注销与角色异常。
- [x] S05 已实现 app/api/auth.py 的 login、me、logout 路由并挂载到 create_app，Cookie 为 HttpOnly、SameSite=Lax、HTTPS 加 Secure，错误体统一 code 与 message。
- [x] S06 已提供 get_current_user 与 require_admin 依赖及测试受保护路由，验证无 Cookie 401、学生 403 与 "权限不足"、管理员 200。
- [x] S07 已在 quietseat_test 执行真实认证用例通过：正误密码、未知账号、停用账号统一 401，正确登录返回本人且无密码摘要，me、过期、伪造、登出后复用 401，学生 403、管理员 200，HTTPS 登录加 Secure；认证测试 15 passed，完整后端 pytest 48 passed。
- [x] S08 已核对测试前后 9 表行数与演示快照一致：users=302、temp_users=0、sessions=0、study_rooms=5、seats=216、room_schedules=35、reservations=10000、violations=800、audit_logs=0；临时账号与会话已清理，自增序列正常增长且未重置。
- [x] S09 已更新 README.md 与 docs/design.md 的认证接口、Cookie、会话与错误说明，工程检查通过且无真实凭据。
- [x] S10 已以回环 uvicorn 与 Vite 代理复核登录 200、me 200、学生越权 403、管理员受保护检查 200、登出 200、复用旧会话 401；临时脚本与测试账号已清理，改动范围与敏感模式扫描干净。
