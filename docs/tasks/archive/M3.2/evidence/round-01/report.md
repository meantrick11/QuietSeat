# 本轮验收

## 环境与变更
沿用既有 FastAPI、httpx、pytest、psycopg 与 python-dotenv，未新增依赖。新增 backend/app/api/auth.py、backend/app/services/auth.py、backend/app/repositories/users.py、backend/tests/test_auth.py 及三个包初始化文件，修改 backend/app/main.py 挂载认证路由与统一错误体，更新 README.md 与 docs/design.md 的认证接口、Cookie 与会话说明及本项任务材料。数据库操作仅限 127.0.0.1:5432 的 quietseat_test：创建并清理本轮临时 STUDENT 与 ADMIN 账号及临时会话，未修改 DDL、未清库、未改动已有演示账号与演示数据、未重置自增序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：正确口令登录返回 id、username、real_name、role 且响应无 password_hash 或 token_hash；Cookie 含 HttpOnly、SameSite=Lax 与 Max-Age=43200，HTTP 下无 Secure，HTTPS 请求下加 Secure；sessions 仅保存令牌 SHA-256 摘要；错误口令、未知账号与停用账号统一 401 INVALID_CREDENTIALS 且不创建会话（见 logs/auth-db.txt、logs/auth-api.txt、logs/regression.txt）。
- AC02：携带会话访问 me 返回本人 id、username、real_name 与 role；无 Cookie、伪造令牌、过期会话与登出后复用的旧令牌均返回 401 UNAUTHENTICATED；登出删除对应会话记录并清除 Cookie，数据库残留为 0（见 logs/auth-db.txt、logs/auth-api.txt）。
- AC03：学生访问管理员受保护范围返回 403 与 {"code":"FORBIDDEN","message":"权限不足"}，管理员返回 200；响应无口令、令牌、SQL 异常或回溯信息（见 logs/auth-db.txt、logs/auth-api.txt）。
- AC04：执行后 9 表行数与演示快照同基线一致：users=302（学生 300、管理员 2、受限 60）、temp_users=0、study_rooms=5、seats=216（维修 4）、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；users_id_seq=340 与 sessions_id_seq=22 正常增长且未重置（见 logs/auth-db.txt）。
- AC05：回环 uvicorn 以 test 配置档经 Vite 代理完成登录 200、错误口令 401、me 200、学生越权 403、管理员登录与保护检查 200、登出 200、复用旧会话 401；Set-Cookie 属性脱敏记录为 HttpOnly、Max-Age=43200、Path=/、SameSite=lax；本次进程已停止，端口释放并清理临时账号（见 logs/auth-api.txt）。
- AC06：README 与设计文档的认证接口、Cookie、会话与错误说明已更新且无真实凭据；static 与 regression 通过（见 logs/static.txt 与 logs/regression.txt）。

## UI 联调
本项为后端认证层任务，前端登录页属于 M5.1，本项没有用户可见的前端改动，未做真实浏览器业务流程联调；按计划仅以回环 uvicorn 与 Vite 代理复核认证接口。

## 回归与风险
static 通过（工程检查 280 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 48 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库认证用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；会话写入使 users 与 sessions 自增序列正常增长且不重置；管理员业务接口将在 M6 复用 require_admin，本项仅以测试受保护路由验证越权；写操作来源校验与限流未在本项范围；本项使用 test 配置档启动回环服务验证，生产入口仍读取 DATABASE_URL 并拒绝 quietseat_test。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL（回环 quietseat_test）与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q tests/test_auth.py 与完整 pytest；查看本轮 logs/auth-db.txt、logs/auth-api.txt、logs/static.txt 与 logs/regression.txt，并可只读核对 quietseat_test 中 users=302、sessions=0 且无 m32% 临时账号。
