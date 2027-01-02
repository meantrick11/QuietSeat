# 代码审查

## 差异范围

- 新增：`backend/tests/test_transactions.py`（9 项：T01～T05、受控错误候选、独立房间跨会话保护、共享座位外部预约阻断恢复、严格目标守卫、清理前置条件）。
- 文档：`README.md`、`docs/design.md` 同步严格目标守卫、精确归属清理、共享资源反例与清理前置条件说明。
- 任务材料：`docs/tasks/active/M8.2/` 计划、执行记录、审查记录与 round-01/02/03 证据（历史轮次原样保留）。
- 未修改生产业务代码、异常处理、API 契约、正式数据库结构/约束/索引/函数/触发器、前端、Harness、Hooks、M8.1 归档源码或依赖；`.cache` 临时回环脚本已删除且不提交。

## 审查结论与风险

- **风险：** 自动化故障注入 API 响应为 `httpx.ASGITransport(raise_app_exceptions=False)` 进程内调用真实 FastAPI 与 PostgreSQL，仅证明 HTTP 响应层而非真实 TCP 网络联调；真实 TCP 仅 T01 回环补充；不宣称生产故障注入能力或性能。
- **风险：** T04 测试函数/触发器依赖主事务回滚撤销；若残留须以唯一标记/触发器定义证明归属后才精确删除，无法证明时阻止清理并保留；若未来需独立事务提交或修改生产代码必须停止报告。
- **风险：** 清理归属依赖清单登记、锁定窗口与审计字段核验；意外关联记录会阻止清理保留现场，需按归属恢复后清理（round-02 已实际演练）；超级权限直接改写、跨主机/多实例与对抗场景不在范围。
- **处置：** 严格目标守卫在首次写入与所有连接/psql 路径核对 `127.0.0.1:5432/quietseat_test`；清理先锁定本次对象再以 `ownership_conflicts` 与审计字段归属核验，未登记外部关联回滚保留；共享座位反例证明主清理阻断且外部自身清理后恢复；清理前置条件阻止未知/未结束事务与不可证明 DDL 残留；普通失败在安全前提满足时仍允许精确清理。
- **未覆盖：** 无 ui 必测且未改前端，未做浏览器联调；未执行用户验收、commit、push、merge 或进入 M8.3。

## 人工复核依据

- AC01：对照源码核对事务边界与故障点（鉴权只读事务、按需过期独立提交事务、主预约事务锁序/INSERT/AFTER INSERT 审计/提交回滚/CheckViolation 转换 422 `INVALID_RESERVATION`、夹具与清理独立事务、序列不回滚）；T02/T03 服务层异常传播与 ASGI 500 分别验证并标注 `raise_app_exceptions=False`/进程内非 TCP；未新增生产故障入口。
- AC02：`manual/m82-api.txt`/`manual/m82-db.txt` 记录 T01 提交后新独立 RR 连接见预约 1/审计 1、会话 1；T02/T03/T04 各自 T05 重订 201 并独立新快照确认 1/1；`manual/m82-loopback.txt` 记录真实 TCP 回环登录 200/创建 201 与独立连接核对。
- AC03：T02 命中 `before_insert`、服务层原样 `InjectedTransactionFailure`、ASGI 500 不含 token/Traceback；独立新连接 0/0/范围 0、会话保留 1、违约 0、用户状态不变、主 PID 收尾；T05 成功。
- AC04：T03 同一未提交主事务内预约 1/审计 1 且字段正确、状态 `INTRANS`、`read committed`；独立观察连接不同 PID、提交前 0/0/0；异常传播/ASGI 500；回滚后全新 RR 连接不同 PID、0/0；序列前进未重置；T05 成功。
- AC05：T04 同一主事务内目标守卫（`validate_target_values` 严格 127.0.0.1:5432/quietseat_test）与名称不存在、事务局部 `lock_timeout/statement_timeout`、DDL 可见且 `INTRANS`；捕获 CheckViolation SQLSTATE=23514/唯一标记/来源；未命中保护 `FaultNotTriggered`；服务层 422 `INVALID_RESERVATION` 通用消息；ASGI 422 仅 `{code,message}` 不泄漏 SQLSTATE/异常文本/对象名/标记；独立连接 0/1；回滚后测试 DDL 0 残留、正式触发器 10/视图 4/对象摘要一致、主 PID 已收尾；T05 成功。
- AC06：`evaluate_atomicity_observation` 受控输入拒绝预约/审计残留、故障未命中/未命中提交、异常吞掉/错误转换、T04 非目标故障、同连接对账、旧快照、审计字段、序列重置、认证会话、过期货边界、DDL 残留与正式清单变化；正例与序列前进允许项通过。`strict_target_guard` 拒绝 8 类非法值/7 类非法 URL 且不连接非法目标；`cleanup_preconditions_controlled` 阻断 preserve/target/unsettled/DDL 四类状态。清理前后九表、序列仅前进、触发器 10/视图 4/稳定摘要一致；`cleanup_preservation` 独立房间外部记录保留；`shared_cleanup_blocked` 显示主清理冲突 `unregistered reservations`/`outside owned` 并保留外部预约/审计与主夹具，外部自身清理后 `shared_cleanup_recovered` 恢复；用户基线未改。
- AC07：差异仅授权测试/文档/任务材料；未改生产/SQL 正式定义/前端/Harness/Hooks/依赖或 M8.1 归档源码；T04 DDL 仅同一主事务并随回滚撤销，残留需归属证明；无生产调试后门；未进入 M8.3/M8.4，未提交推送。
- AC08：Harness `static` PASS（228ms）、`regression` PASS（286484ms）：后端 139 passed（130 既有 + 9 新增）、前端 162 pass/0 fail、`vue-tsc --noEmit` 与 Vite 构建通过、无新增依赖；M8.1 44+14 专项通过；定向事务 9 passed；文档同步；人工证据与清单完整；无 UI 必测。
