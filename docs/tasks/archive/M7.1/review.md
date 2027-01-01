# 代码审查

## 差异与风险处置

- 返工范围：按用户限定要求执行 `reject → retry`，仅在原分支补齐 AC04 对象/数据稳定摘要证据并加强 `database/tests/views.sql` 目标隔离守卫；round-01 全部历史证据保留未改。新增只读 `database/tests/views_digest.sql`，同步 `database/README.md`、`execution.md` 与 round-02 任务材料；未修改四个正式视图业务语义，未删除正式视图或重建数据库，未修改后端、前端、Harness、Hooks、历史证据或依赖。
- 对象与数据稳定摘要：`views_digest.sql` 稳定排序输出既有表 9、列 67、约束 103、索引 17、触发器 10、函数 218、序列定义 8 与既有视图（排除新增四视图）0 的定义摘要，以及九表行数与非明文数据内容摘要；只输出数量与 SHA-256，不输出字段原文、密码哈希、令牌或个人信息。四个新增正式视图单列为 `allowed_new_formal_views=4`，序列当前值单列为 `allowed_sequence_value` 且不计入稳定摘要。
- 操作前后核对：重复安装退出码 0、`repeat_install_stable_match=true`；故意失败回滚退出码 3、`failure_rollback_stable_match=true`、`fail_probe_objects=0`；`views.sql` 回滚夹具清理 `views_suite_cleanup_stable_match=true`；跨会话持久清理 `cross_session_cleanup_stable_match=true`，另一会话 2 条审计与业务行逐字段保留，本夹具 6 条审计按精确主键清理；API/UI 临时账号清理后 `post_smoke_cleanup_stable_match=true`。仅 `audit_logs_id_seq`、`reservations_id_seq`、`seats_id_seq`、`study_rooms_id_seq`、`users_id_seq` 正常前进，单列为允许变化。
- 首次安装边界：round-01 保存首次安装前无视图 precheck 与安装日志，但首次安装前未采集对象/数据稳定摘要；本轮不补造、不删除正式视图重现首次安装，round-02 明确以首次安装后含四视图状态为复验基线。
- 隔离守卫：`views.sql` 在任何夹具写入或测试对象创建前校验 `current_database()`、`inet_server_addr()`、`inet_server_port()` 仅允许 `127.0.0.1:5432/quietseat_test`，不满足立即 `M7102` 失败；实际目标通过并输出 guard 提示，事务临时函数验证合法目标通过及 7 类受控非法 database/host/port/空值全部被拒绝，未连接其他数据库，临时函数随回滚清除。
- 原有测试与业务语义：A16 四条明细、1/2、2/3、90 分钟、270 座分钟下游可推导性、空房、无预约日、仅取消日、跨房、提前签到、59 秒、维修历史、日期边界、会话时区、三类错误候选与跨会话清理全部保留并通过；四个正式视图定义未改变。
- G09 专项建议：上一轮已把“统计口径”“初始化兼容”“清理边界”转为独立手算、安装路径分离与跨会话保留测试；本轮继续以实际摘要与守卫正反例验证，不以建议命中或测试数量替代正确性，建议不参与审批。
- 风险与未覆盖：首次安装前摘要未采集，不补造；A16 仅下游可推导性，不宣称 M7.2/M7.3 通过；空库全新初始化未授权未实测；原型与候选 SQL 仅作设计输入；UI 仅为既有页面烟测。

## 逐项人工复核

- AC01：四视图目录签名与普通视图检查通过，定义未修改；不读会话/密码/自由文本/审计 JSON，不固化当前时钟、比率或历史容量；round-02 `views.sql` 与 `logs/static.txt` 核对。
- AC02：A16 四条明细得到 1 条容量、2 条学生日、1 条房间日；空房容量 0 行、无预约日缺行、仅取消日零计数分钟、同日跨房 150、关联不放大断言通过；手算 1/2、2/3、90、270 明确标为下游可推导性；证据 `manual/views-db.txt`。
- AC03：提前签到 60、59 秒计 0 且完成场次 1、未完成 0、维修保留 90、上海日边界与 UTC/美东会话时区稳定全部通过；证据 `manual/views-db.txt`。
- AC04：`views_digest.sql` 稳定摘要覆盖现有表/列/约束/索引/触发器/函数/序列定义与九表非明文数据内容，新增四视图与序列值分开；重复安装、故意失败回滚、`views.sql` 清理、跨会话清理与烟测清理前后 `stable_match` 均为 true，失败事务探针 0 残留且四视图保留；首次安装前摘要未采集已披露不补造；空库未授权未实测；证据 `manual/views-db.txt`、`manual/views-final.txt`、`logs/static.txt`。
- AC05：九表行数与非明文数据摘要一致，跨会话 `preserved_other_session=true`、`baseline_restored=true`；另一会话 2 条审计与房间/座位逐字段保留，本夹具按精确主键清理；最终 users=302、rooms=5、seats=216、reservations=10000、violations=800、audit_logs=0、sessions=0，无标记残留与监听残留；证据 `manual/views-db.txt`、`manual/views-final.txt`。
- AC06：既有 API 烟测健康 200、匿名管理 401、管理员/学生只读 200、学生越权 403、退出 200；真实 ego-browser 验证既有 `/admin` 1440×900 与 `/home` 390×844 加载真实空间、无横向溢出、错误事件 0，PNG IHDR 一致；未新增统计接口/页面；证据 `manual/views-api.txt`、`manual/views-ui.txt` 与两张 PNG。
- AC07：文档同步 `views_digest.sql` 与隔离守卫；Harness `static`、`build`、`regression` 均 PASS，round-02 日志显示前端 28 套件 134 项 134 pass、后端 118 passed、类型检查与生产构建通过，无新增依赖或锁文件变化；证据 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt`。
- AC08：差异仅授权文件与任务材料，未修改既有 01/02/05/06 定义、后端、前端、scripts、Harness、Hooks、历史证据或依赖；round-01 证据未改；未实施 M7.2/M7.3；凭据未进入仓库、日志、截图或证据；证据工作区差异与人工记录。

## 轮次记录

- round-01 保持原样并已封存；round-02 仅针对两项限定返工重新采集自动 `static`/`build`/`regression` 与人工 `db`/`api`/`ui` 证据，自动 `manifest.json` 由 Harness 生成，人工证据经 `collect` 导入，未人工改写自动清单或历史轮次。未执行 accept、commit、push、merge。
