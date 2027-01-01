# 本轮验收（round-02 限定返工）

## 环境与变更

本轮按用户原话执行 `reject → retry`，在原任务分支 `feat/m7.1-statistics-views` 完成 M7.1 两项限定返工；round-01 全部封存证据、自动清单与任务历史保持不变。未修改四个正式视图的业务语义，未删除正式视图或重建数据库，未修改后端、前端、Harness、Hooks、历史证据或依赖；凭据仅通过临时进程环境使用，未进入仓库、日志、截图、执行记录或测试证据。

变更仅限：

- 新增只读 `database/tests/views_digest.sql`：按稳定排序输出既有对象定义摘要与九表数据内容摘要，仅含 section、数量与 SHA-256，不输出密码哈希、令牌、个人信息或原始记录；四个新增正式视图单列，序列当前值单列且不计入稳定摘要。
- 加强 `database/tests/views.sql`：在任何夹具写入或测试对象创建之前，强制校验 `current_database()`、`inet_server_addr()` 与 `inet_server_port()` 必须为 `127.0.0.1:5432/quietseat_test`；用事务临时函数验证合法目标与 7 类受控非法目标拒绝，不实际连接其他数据库；保留原 A16、时间边界、跨房、错误候选、跨会话清理等全部测试。
- 同步 `database/README.md` 的摘要与隔离守卫说明、`execution.md` 的返工记录与本轮任务材料。

## 实测结果

- **对象定义稳定摘要**：`views_digest.sql` 输出 `existing_tables=9`、`existing_columns=67`、`existing_constraints=103`、`existing_indexes=17`、`existing_triggers=10`、`existing_functions=218`、`existing_sequences=8`、`existing_views_excluding_new=0` 的稳定排序定义摘要；四个正式视图单列为 `allowed_new_formal_views=4` 摘要；定义摘要覆盖主键/外键/CHECK/排斥约束、全部索引、10 个正式触发器、函数完整定义及序列定义。
- **九表数据内容摘要**：按固定 UTC/ISO 会话格式在数据库内逐行规范化计算 SHA-256 并按行哈希排序聚合，只输出行数与非明文摘要：users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0；未输出任何字段原文、密码哈希、令牌或个人信息。
- **操作前后稳定性**：
  1. 重复执行 `04_views.sql`（`-1` 单事务）退出码 0，`repeat_install_stable_match=true`。
  2. 故意失败事务 `fail-rollback.sql` 退出码 3，`failure_rollback_stable_match=true`，`fail_probe_objects=0`，四个正式视图保留。
  3. 运行 `database/tests/views.sql`（夹具与探针全部回滚）退出码 0，`views_suite_cleanup_stable_match=true`。
  4. 跨会话持久夹具创建、另一会话记录保留、本夹具精确清理后 `cross_session_cleanup_stable_match=true`，`preserved_other_session=true`、`baseline_restored=true`，另一会话 2 条审计与业务行逐字段保留，本夹具 6 条审计行按精确主键清理。
  5. 既有 API/UI 临时账号与会话清理后 `post_smoke_cleanup_stable_match=true`。
- **允许变化项的区分**：`views_digest.sql` 将序列当前值单列为 `allowed_sequence_value`，不计入稳定摘要；本轮夹具清理后仅 `audit_logs_id_seq`、`reservations_id_seq`、`seats_id_seq`、`study_rooms_id_seq`、`users_id_seq` 正常前进（单列为允许变化），序列定义与所有稳定摘要不变；四个新增正式视图作为允许新增对象单列摘要，未混入“既有对象”摘要。
- **首次安装证据边界**：round-01 已保存首次安装前无视图的 precheck 与单事务安装、初始缺视图失败日志，但首次安装前未采集对象/数据稳定摘要；本轮不补造、不删除正式视图重现首次安装。round-02 基线明确为“首次安装后、包含四个正式视图”的复验基线，后续重复安装、失败回滚、夹具清理和跨会话清理均以此基线前后核对。
- **目标隔离守卫正反例**：`views.sql` 在任何夹具/对象创建前输出 `M71 target guard passed: db=quietseat_test, host=127.0.0.1, port=5432`；事务临时函数对合法目标通过，并用受控错误值验证 `quietseat_other`、非回环地址、端口 5433、`::1` 及空 database/host/port 共 7 类非法目标全部被 `M7102` 拒绝，输出 `M71 target guard rejected 7 controlled invalid targets`；未连接其他数据库，临时函数随回滚清除。
- **原有业务反例保留**：A16 四条明细推导 1/2、2/3、90 分钟、270 座分钟（仅下游可推导性）、空房容量 0 行、无预约日不生成行、仅取消日零计数分钟、同日跨房 150、提前签到 60、59 秒 0 且完成场次 1、维修保留 90、上海日期与会话时区不变、错误候选捕获关联放大 4/2、空房漏计 0/1、完成分钟误算 120/60 全部继续通过，输出 `M71 views checks passed` 与残留 0 0 0 0。
- **空库初始化**：未获授权新建或重建数据库，仍未执行真实全新空库初始化，继续明确标为未实测。

## UI 联调

本轮未修改或新增统计页面，仅按 Harness 必测 `ui` 对既有页面重新做真实只读烟测。临时启动回环测试档案 uvicorn（8000）与 Vite（5173），使用唯一标记临时管理员/学生账号：

1. 管理员登录进入既有 `/admin` 工作台，1440×900 下“空间一览”“今日预约”与真实空间“静思自习室”加载完成，`scrollWidth=1425` 无横向溢出，页面错误事件 0；`manual/views-ui-admin-1440.png` IHDR 1440×900。
2. 学生登录进入既有 `/home`，390×844 下真实空间加载完成，`scrollWidth=390` 无横向溢出，底部导航文字“首页探索空间我的预约”，页面错误事件 0；`manual/views-ui-student-390.png` IHDR 390×844。
3. 既有 API 只读烟测验证健康 200、匿名管理 401、管理员/学生登录与只读接口 200、学生越权 403、退出 200；未输出 Cookie、令牌或口令，详见 `manual/views-api.txt`。
4. 验证结束关闭本次回环 uvicorn 与 Vite（8000/5173 均关闭），清理临时账号 2 个、会话 1 个并核对基线，详见 `manual/views-final.txt`。

## 回归与风险

- Harness 原生 `static` PASS、`build` PASS、`regression` PASS；round-02 `regression` 日志显示前端 28 套件 134 项 134 pass、后端 118 passed、`vue-tsc --noEmit` 与 Vite 生产构建通过；无新增依赖、锁文件变化、跳过或删除测试。
- 自动项证据：`logs/static.txt`、`logs/build.txt`、`logs/regression.txt`、`manifest.json`；人工项：`manual/views-db.txt`、`manual/views-final.txt`、`manual/views-api.txt`、`manual/views-ui.txt`、`manual/views-ui-admin-1440.png`、`manual/views-ui-student-390.png`、`manual/external.json`。
- 证据边界与剩余风险：首次安装前摘要未采集，不补造，round-02 为安装后复验基线；A16 仅视图层下游可推导性；M7.2 查询/API、M7.3 页面与完整 A16 三方对账不在本项范围；空库全新初始化未授权未实测；原型与候选 SQL 不作实现证据。
- 未修改 Harness/Hooks/历史证据；未自行 accept、commit、push、merge 或进入 M7.2。审查记录见 `review.md`，round-01 全部历史证据保持未改动。

## 用户复验

1. 临时提供数据库凭据后运行 `psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/views.sql`，预期退出码 0，包含 `M71 target guard passed`、`M71 target guard rejected 7 controlled invalid targets`、`M71 views checks passed` 与残留 0 0 0 0。
2. 运行 `psql -X -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/tests/views_digest.sql`，核对稳定段包含 9 表、67 列、103 约束、17 索引、10 触发器、218 函数、8 序列定义摘要，九表行数与非明文数据摘要，四个新增正式视图单列，序列当前值在允许变化段单列。
3. 在重复安装、失败回滚、`views.sql` 清理与跨会话清理前后分别运行 `views_digest.sql`，预期稳定段完全一致而序列当前值仅作为允许变化单列；核对 round-02 `manual/views-db.txt` 的 `first_install_pre_digest` 边界声明与各 `stable_match=true`。
4. 核对 `docs/tasks/active/M7.1/evidence/round-02/` 的 `results.json`、`report.md`、自动 `manifest.json`、人工 `manual/external.json`、日志与两张 PNG；确认最终九表基线、4 个正式视图与 10 个触发器保留，无临时对象或服务残留，round-01 证据未改动。
