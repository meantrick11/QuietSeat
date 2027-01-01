# 代码审查

## 差异与风险处置

- 返工范围：按用户原话执行 `reject → retry`，保留 round-01 全部历史证据；仅修改 `backend/app/services/statistics.py`、`backend/tests/test_statistics.py`、`docs/design.md`、`README.md`、`execution.md` 与 round-02 任务材料；核心统计 SQL、M7.1 四视图、表/索引/触发器、前端、Harness、Hooks、依赖及既有历史测试未改动。
- room_id 边界修复：`_parse_room_id` 在 `int()` 前检查 ASCII 纯数字与 19 位长度，随后校验 `1..9223372036854775807`；避免 Python 4300 位整数转换上限导致的 500，并保留 PostgreSQL bigint 范围。真实 HTTP 正反例覆盖正常正整数、bigint 最大值、最大值加一、20 位、4500 位与非数字；测试以仓储替身哨兵确认非法值不进入统计事务/仓储，未使用全局 Exception 捕获。
- 响应一致性守卫：新增 `StatisticsInconsistent`（500 `STATISTICS_INCONSISTENT`，固定脱敏消息）与内存校验器，三个服务返回前调用；覆盖 occupied/capacity 非负及不超容量、signed/eligible 非负及不超分母、days 完整覆盖区间且无重复有序、heatmap 168 个唯一合法 weekday/hour 与非负整数分钟、学生 sessions 与逐日/累计分钟及完成场次一致、汇总与逐日一致、零分母 `null`。不增加数据库查询，不修正数值、不静默补零；Codex 报告的受控注入（200/2.0、空 days/heatmap）修复后返回 500 脱敏错误。
- 先失败后修复：`manual/stats-rework-red.txt` 记录修复前 4 项新增测试失败（4500 位触发 ValueError/500；受控替身旧实现返回 200/2.0 与空 days/heatmap）；修复后 12 项统计测试与 130 项完整后端通过；受控注入测试与真实数据库测试分别记录，未将模拟故障描述为真实数据库故障。
- 计划承诺核对：批准计划中“响应生成后校验……不变量”是初版遗漏，已在本轮补齐；其余接口字段、A16/S2 修正、权限、快照、清理与性能基线承诺已落实；核心 SQL 未改，round-01 已认可的 Q2/Q4/Q5 EXPLAIN 基线保持有效，守卫不增加查询数量。
- 清理与基线：真实数据库测试前后 `views_digest` 稳定摘要一致；回环测试账号/会话清理后 `post_cleanup_stable_match=true`；最终九表 users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0，4 正式视图与 10 触发器保留，无 m72 标记或监听残留；凭据未进入仓库、日志、截图或证据。
- G09 专项建议：本轮继续落实“统计口径”“清理边界”“并发竞争”“跨源一致”的既有验证；新增守卫缺陷以真实 HTTP 与受控仓储替身区分验证，未堆砌关键词、未以测试数量替代语义。
- 风险与未覆盖：守卫为内存防御，不替代数据库约束/SQL/UI 校验；受控注入不是真实数据库故障；A16 仅 SQL/API 层，M7.3 页面与完整 UI 三方对账未实施；性能优化留待 M8；未执行 accept、commit、push、merge 或进入 M7.3。

## 逐项人工复核

- AC01：新增超长/非数字 `room_id` 正反例；真实 HTTP 最大值 404、最大值加一/20 位/4500 位/非数字 422，非法值在统计仓储前被拒；原有权限与 422/404 契约保持；证据 `manual/stats-api.txt`、`manual/stats-room-id.txt`、`manual/stats-db.txt`。
- AC02：A16 SQL/API 与 S2 修正预期保持通过（12 项统计测试与完整回归）；本轮未改视图/业务口径；证据 `manual/stats-db.txt`、`logs/regression.txt`。
- AC03：S02/S03 边界、区间/排行、跨月闰日、Q6/Q7 与仅取消样本测试全部保持通过；证据 `manual/stats-db.txt`、`logs/regression.txt`。
- AC04：真实连接屏障快照测试保留通过；守卫仅校验内存结果、不新增查询，正常请求仍使用单连接单快照单 T；证据 `logs/regression.txt`、`manual/stats-db.txt`。
- AC05：学生 SQL 过滤、管理员脱敏与敏感扫描保持通过；新增守卫错误响应固定脱敏消息，不含内部字段或数值；证据 `manual/stats-guard-injection.txt`、`manual/stats-api.txt`。
- AC06：修复前失败记录、受控仓储替身守卫测试（3 项）、真实数据库测试（12 项）、完整回归（130 项）与清理稳定摘要/无标记残留均通过；受控注入与真实数据库结果分开记录；证据 `manual/stats-rework-red.txt`、`manual/stats-guard-injection.txt`、`manual/stats-db.txt`、`manual/stats-final.txt`。
- AC07：`database/examples/statistics.sql` 未改且仍为只读 Q1–Q7；`docs/design.md`、`README.md` 同步 room_id 边界与一致性守卫错误契约；证据 `logs/static.txt`、`manual/stats-db.txt`。
- AC08：Harness `static`、`build`、`regression` 均 PASS；后端 130 passed（118 既有 + 12 统计）、前端 28 套件 134 项 134 pass、类型检查与生产构建通过；无新依赖/锁文件；真实浏览器既有 `/admin` 1440×900 与 `/home` 390×844 烟测通过并保存 PNG；证据 `logs/static.txt`、`logs/build.txt`、`logs/regression.txt`、`manual/stats-ui.txt` 与两张 PNG。
- AC09：核心 SQL/查询数量未变，round-01 已认可的 Q2/Q4/Q5 EXPLAIN 性能基线保持有效；本轮未新增索引、依赖或改变正常接口契约，守卫不增加数据库查询；证据 `logs/static.txt`、`logs/regression.txt`。

## 轮次记录

- round-01 全部封存证据保持未改；round-02 仅针对两项限定返工重新采集自动 `static`/`build`/`regression` 与人工 `db`/`api`/`ui` 证据，自动 `manifest.json` 未人工编辑，人工证据经 `collect` 导入；所有夹具与回环服务已清理停止，未执行 accept、commit、push、merge，停在 `ACCEPTANCE`。
