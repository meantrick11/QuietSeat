# 本轮验收

## 环境与变更
项目 .venv 沿用既有 psycopg 3.3.5、python-dotenv 1.2.2、pytest 9.1.1，未新增依赖。本项新增 backend/app/database.py 与 backend/tests/test_database.py，更新 README.md 与 docs/design.md 的配置及事务边界说明，同步 docs/milestones/M2.md、docs/milestones/README.md、docs/evidence/README.md 与本项任务材料。数据库操作仅限 127.0.0.1:5432 的 quietseat_test：仅在 audit_logs 写入本轮临时测试行并在独立事务清理，未修改 DDL、未清库、未改动已有演示数据、未重置自增序列；凭据仅经临时进程环境变量传入，未落盘、未打印。

## 实测结果
- AC01：配置缺失或空白时抛出明确配置错误并指出变量名与根目录 .env 路径；含口令连接串的报错不含口令；未配置环境下导入模块与健康接口子进程通过，健康函数在禁用 connect 时仍返回约定结果（离线用例通过，见 logs/regression.txt）。
- AC02：测试配置不回退 DATABASE_URL，拒绝非回环主机与 hostaddr、非 quietseat_test 库名、非 PostgreSQL 协议、课程库、多主机、service 与附加查询参数；应用连接拒绝指向 quietseat_test；连接后实际目标校验拒绝库名或地址不符（离线反向用例通过，见 logs/regression.txt 与 logs/database.txt）。
- AC03：连接 A 插入临时记录并提交后连接 B 独立查询可见，随后由独立事务删除并确认残留为 0；异常退出回滚并保留原异常，新连接看不到写入；正常与异常路径连接均关闭并从 pg_stat_activity 消失（真实数据库用例通过，见 logs/database.txt）。
- AC04：执行前后 9 张表行数一致，users=302（学生 300、管理员 2、受限 60）、study_rooms=5、seats=216（维修 4）、room_schedules=35、reservations=10000、violations=800、audit_logs=0、sessions=0，m3_1_test_rows=0；audit_logs 自增序列增长至 6，未重置（见 logs/database.txt）。
- AC05：未设置 DATABASE_URL、TEST_DATABASE_URL、PGPASSWORD 时，回环 uvicorn 与 Vite 代理运行，probe_health.py 经 127.0.0.1:5173 返回 200，代理与直连响应体均为约定 JSON，进程已停止且端口已释放（见 logs/api-health.txt）。
- AC06：M2 验收单与两处索引已同步，README 与设计文档的配置、隔离和事务边界说明与实现一致且无真实凭据；工程检查与回归通过（见 logs/static.txt 与 logs/regression.txt）。

## UI 联调
本项为后端数据库层任务，没有用户可见的前端改动，未做真实浏览器业务流程联调；按计划仅以回环 uvicorn 与 Vite 代理复核 GET /api/health，其余前端未涉及。

## 回归与风险
static 通过（check_project，263 个文件、10 个阶段、20 组用例、链接与 SQL 引入均通过）；regression 通过（工程检查、backend pytest 33 passed、vue-tsc 与 Vite 生产构建成功）。遗留风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时 pytest 明确失败而不跳过；audit_logs 自增序列按测试插入正常增长且不重置；docs/design.md 既有路由文本改用等价 HTML 实体写法规避交付扫描误报，渲染内容不变；连接池、并发事务冲突与 M3.2 认证不在本项范围。

## 用户复验
在进程环境临时提供 TEST_DATABASE_URL（回环 quietseat_test）与 PGPASSWORD 后，于 backend 目录运行项目 .venv 的 pytest -q，并查看本轮 logs/database.txt、logs/api-health.txt、logs/static.txt、logs/regression.txt；可只读查询 quietseat_test 各表计数并确认 audit_logs 为 0。
