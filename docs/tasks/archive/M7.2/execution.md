# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 复核 M7 交接包、M7.1 四视图/测试与现有后端鉴权、事务、错误处理、测试模式；冻结三接口响应字段、Q1–Q7 口径、严格参数校验、单次 T/只读快照边界及性能基线范围。
- [x] S02 先编写 `backend/tests/test_statistics.py` 失败反例，覆盖 A16/S2 修正预期、日期补零、S02/S03 边界、零分母、权限/参数 422/404、真实连接屏障快照与错误候选。
- [x] S03 在实现前以授权 `quietseat_test` 环境运行测试，确认因 `app.api.statistics` 尚未实现而收集失败（exit 2）；固定夹具与独立手算预期均先于实现写入，后续错误候选进一步验证断言能捕获取消计入 4≠3 与关联放大 6≠3。
- [x] S04 编写 `database/examples/statistics.sql`，在 `REPEATABLE READ READ ONLY` 单事务中实现 Q1–Q7（补零、当前上座、趋势/签到、个人日历、小时交集、热门座位 dense_rank、期间未预约、全历史从未预约）并做只读语法/输出自检。
- [x] S05 实现 `backend/app/repositories/statistics.py`：参数化 SQL 复用 M7.1 视图，单 T/只读快照同连接完成 Q1–Q6，学生明细仅在 SQL 过滤本人并规范化输出类型。
- [x] S06 实现 `backend/app/services/statistics.py`：严格日期/跨度/未来/房间/布尔校验、单次 `as_of`、零填充、零分母 `null`、汇总装配与 `StatisticsError` 422/404。
- [x] S07 新增 `backend/app/api/statistics.py` 并在 `backend/app/main.py` 注册三条只读 GET 路由与统计错误处理，鉴权先于资源检查，拒绝未知/重复/越权参数并支持 dashboard `include_heatmap=true` 同请求热力图。
- [x] S08 完成 `backend/tests/test_statistics.py` 8 项并通过，完整后端回归 126 passed（118 既有 + 8 新增）；覆盖 A16、S2 `no_show_count=1`/`sessions=[]`、边界、排行、Q6、权限隐私、错误候选与真实独立连接屏障快照（时间线/PID 不同、旧快照一致、新请求最新）。
- [x] S09 同步 `docs/design.md`、`database/README.md`、`README.md` 的 M7.2 接口、口径、只读示例、M7.3 排除项；`check_project.py` 与 `git diff --check` 通过，无新增依赖/锁文件；准备演示规模 Q2/Q4/Q5 `EXPLAIN (ANALYZE, BUFFERS)` 与 A16 SQL/API 同夹具对账证据清单。

## 限定返工（round-02）

- 按用户原话执行 `reject → retry`，保留 round-01 全部历史证据；修复前先新增并运行失败测试，确认 4500 位 `room_id` 触发 500、受控仓储替身返回 200/2.0 且空 days/heatmap 等失败已复现。
- 修复 `_parse_room_id`：在 `int()` 前校验纯 ASCII 数字与 19 位长度上限，再校验 1..9223372036854775807；非法值在进入事务/统计仓储前返回 422，保留 bigint 最大值合法后按资源存在性 404。
- 新增服务层 `StatisticsInconsistent`（500 `STATISTICS_INCONSISTENT`，脱敏消息“统计数据不一致，请稍后重试”）与内存校验器：current、signed/eligible、days 覆盖/顺序/重复、heatmap 168 唯一合法坐标与非负整数、学生 sessions 与逐日/累计一致、汇总与逐日一致、零分母 null；不新增数据库查询、不修正数值或静默补零。
- 统计测试扩展至 12 项并通过；核对批准计划其他技术承诺：仅“响应一致性守卫”在 M7.2 初版遗漏，已在本轮补齐，其余 SQL/API/权限/快照/清理/性能承诺已落实，未扩大返工范围。
