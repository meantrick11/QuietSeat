# M3.2 · 认证接口与数据库会话

## 建设背景
M3.1 已提供数据库连接与事务边界，但后端仍无登录、会话与角色校验，users 与 sessions 表尚未被接口使用。A06 要求的正误密码登录、退出后复用失效、过期访问与学生越权 403 均无实现，后续预约与管理接口也无法取得当前身份。

## 建设目标
为后端提供数据库会话驱动的登录、注销、当前用户与角色校验，密码校验兼容既有哈希格式。

## 预期成果
新增认证路由、服务与用户及会话数据访问模块并挂载到 FastAPI：POST /api/auth/login 校验账号口令、创建数据库会话并下发 HttpOnly 会话 Cookie；GET /api/auth/me 返回当前用户 id 与 role；POST /api/auth/logout 删除当前会话并清除 Cookie；提供学生 403、管理员通过的角色校验依赖，供后续管理接口复用。tests/test_auth.py 以真实 quietseat_test 覆盖 A06，响应不包含密码摘要或令牌摘要，健康检查仍不依赖数据库。

## 实施方案
影响范围限于后端认证模块、路由挂载、认证测试与文档说明；不修改数据库表结构、依赖、前端或 Harness。
- 路由层：app/api/auth.py 仅解析请求 Cookie 与 JSON、调用服务、设置或清除 Cookie 并返回响应；错误体统一为 code 与 message，承载 401 与 403，不返回原始 SQL 异常。
- 服务层：app/services/auth.py 负责登录校验、会话签发、当前用户解析、注销与角色校验。密码哈希解析为 scrypt$N$r$p$salt$hash，参数须为 N=16384、r=8、p=1、16 字节盐与 32 字节摘要，使用标准库 scrypt 重算并以常量时间比较，不匹配或格式异常统一按凭据错误处理；未知账号、错误密码与停用账号返回同一 401，避免账号枚举。会话令牌使用 secrets 随机生成，数据库只保存其 SHA-256 摘要，有效期默认 12 小时，过期或用户停用即视为未登录；Cookie 名为 quietseat_session，HttpOnly、SameSite=Lax、Path=/，仅 HTTPS 部署时加 Secure。
- 数据访问层：app/repositories/users.py 执行参数化 SQL，读取账号哈希与状态、写入和查询及删除会话摘要；所有数据库访问通过 M3.1 的 transaction() 事务边界，不在路由中拼接 SQL 或直接提交。
- 入口与依赖：backend/app/main.py 挂载认证路由；提供当前用户与管理员依赖，学生访问管理员保护范围返回 403，管理员通过；为 A06 的越权验证在测试内组合依赖或挂载受保护检查路由，不提前实现管理业务接口。
- 测试分层：不连库用例覆盖哈希格式解析、错误格式与口令比较、令牌摘要存储约定与 Cookie 属性；真实数据库用例在 quietseat_test 内创建本轮临时 STUDENT 与 ADMIN 账号及会话，验证正误密码登录、停用账号、me、过期访问、登出后复用 401、学生 403 与管理员通过、响应无敏感字段，并在 finally 清理本轮临时行，核对基线与序列不重置。

## 验收标准
成功条件为 A06 的五类场景全部有可复现正反证据：正确登录返回本人且响应无密码摘要，错误凭据与失效会话返回 401，登出后复用会话返回 401，过期会话返回 401，学生访问管理员保护范围返回 403；会话表只保存令牌摘要，测试结束 quietseat_test 业务数据与行数恢复基线。具体判据见 AC01 至 AC06。本项为后端认证层任务，前端登录页属于 M5.1，不做真实浏览器业务流程联调；API 证据以回环服务请求与测试客户端记录。

## 风险与应对措施
- 口令或令牌泄露：日志与响应不打印口令、原始令牌与摘要；数据库只存令牌摘要；交付预检拦截敏感模式。
- 账号枚举与哈希解析风险：统一 401 文案与错误体，限制 scrypt 参数与长度，拒绝异常格式哈希而不执行大参数计算。
- 会话固定或登出后复活：登录总是新建随机令牌；登出按令牌摘要删除会话并清除 Cookie；过期按数据库当前时间判断。
- 测试污染演示数据：临时账号与会话带唯一标记，finally 中通过独立事务清理，结束核对 users、sessions 等行数与 M2 基线一致，允许自增序列正常增长且不重置；禁止清库、改 DDL 或修改现有演示账号。
- 权限绕过：管理员依赖在服务层统一读取会话并检查角色，学生请求返回 403；测试覆盖无 Cookie、伪造令牌、学生与管理员四种情形。
- 环境缺失：真实数据库用例需要临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过；不修改持久环境配置。

## 待决策事项
确认认证测试与默认会话口径：在 quietseat_test 内创建并清理本轮临时 STUDENT 与 ADMIN 账号验证 A06，不依赖未落盘的演示口令；会话默认有效期 12 小时，Cookie 名 quietseat_session，HttpOnly、SameSite=Lax、仅 HTTPS 加 Secure。

---

## 基线与依赖
分支 feat/m3.2-auth-sessions，由已同步的 develop 提交 cf1630c 经 task.py create 创建；M3.1 已验收、合入、发布并归档，M2.1～M2.3 演示数据可用。quietseat_test 含 302 账号（300 学生、2 管理员，密码为 M2.1 生成器 scrypt 格式）、9 张表与既有演示数据；sessions 当前为空。项目 .venv 已有 fastapi、httpx、pytest、psycopg、python-dotenv，无需新依赖。技能路由沿用执行手册：计划前 writing-plans，业务代码 tdd 或 test-driven-development，故障 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
本计划阶段未连接数据库、未写入数据、未修改环境配置。实施阶段仅允许新增 backend/app/api/auth.py、backend/app/services/auth.py、backend/app/repositories/users.py、backend/tests/test_auth.py 与必要的包初始化文件，修改 backend/app/main.py 挂载认证路由，更新 README.md 与 docs/design.md 的认证接口、Cookie 与会话说明，以及写入 docs/tasks/active/M3.2/ 本项材料与 evidence/round-NN 证据。数据库权限仅限 127.0.0.1:5432 的 quietseat_test：写入并清理本轮临时测试账号、会话记录及带唯一标记的临时测试行，结束时核对业务数据与 9 表行数同基线一致，允许自增序列正常增长且不重置；禁止修改表结构、清库、修改或删除已有演示账号与演示数据、连接课程库或开发库。凭据只通过临时环境变量传入且不落盘、不打印；不安装或升级依赖，不修改 Harness、scripts、前端、database 脚本与旧证据。API 复核仅可临时启动回环 uvicorn 与 Vite 并在结束后停止。禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 users、sessions 表结构、M2.1 scrypt 哈希格式与设计中的认证接口和错误约定，确定实现边界。
2. 先编写 backend/tests/test_auth.py 的哈希校验、Cookie 属性与接口失败用例，确认未实现前失败。
3. 实现 app/repositories/users.py 的账号查询与会话摘要增删查参数化 SQL，复用 transaction() 事务边界。
4. 实现 app/services/auth.py 的 scrypt 校验、会话签发、当前用户解析、注销与角色判断。
5. 编写 app/api/auth.py 的 login、me、logout 路由并挂载到 backend/app/main.py，统一错误体与 Cookie 处理。
6. 提供当前用户与管理员依赖及测试受保护路由，验证学生 403、管理员通过与无效会话 401。
7. 在 quietseat_test 执行真实数据库认证用例，覆盖正误密码、停用账号、过期、登出复用、越权与响应敏感字段检查。
8. 验证测试前后 9 表行数与演示快照一致、临时账号与会话已清理、序列正常增长未重置。
9. 更新 README.md 与 docs/design.md 的认证接口、Cookie、会话与错误说明，保持健康检查不依赖数据库。
10. 以回环服务与 Vite 代理复核登录、me、登出与越权响应，并复查改动范围和敏感信息残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 正确口令登录成功并返回本人信息，响应不含密码摘要或令牌摘要，Cookie 含 HttpOnly 与 SameSite=Lax 且仅 HTTPS 加 Secure，sessions 只存令牌 SHA-256 摘要；错误口令、未知账号与停用账号统一 401 | db、api、regression、人工复核 |
| AC02 | 携带会话访问 me 返回 id 与 role；无 Cookie、伪造令牌、过期会话与登出后复用均返回 401；登出删除对应会话记录并清除 Cookie | db、api、regression、人工复核 |
| AC03 | 学生访问管理员受保护范围返回 403 与统一错误体，管理员返回 200；响应与日志不出现原始 SQL 异常、口令或令牌 | api、regression、人工复核 |
| AC04 | 真实数据库用例仅创建并清理本轮临时账号与会话，执行前后 9 表行数与演示数据快照一致且无临时行残留，自增序列正常增长且未重置 | db、人工复核 |
| AC05 | 回环服务经 Vite 代理完成登录、me、登出与越权请求，状态码与响应字段符合设计且不泄露敏感字段 | api、人工复核 |
| AC06 | README 与设计文档的认证接口、Cookie、会话和错误说明与实现一致且无真实凭据，工程检查、完整 pytest 与前端回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 api、db、regression、static。api 与 db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果、实测说明与日志路径，不伪造自动采集；static 与 regression 由 Harness 固定入口采集。实际数据库操作仅在 quietseat_test 进行，若出现口令或令牌进入日志、越权未被拦截、登出或过期会话仍可用、测试残留临时数据、快照与序列异常或需要修改 DDL 与演示账号，立即保留现场并 block 或 fail，不放宽断言。实施完成后按 testing、run 与人工联调、collect、preflight、verify、review 顺序留证；本项无用户可见前端登录页，不做真实浏览器业务流程联调，API 层以回环服务与 Vite 代理复核认证接口。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M3.3 或启动 Harness 改造。
