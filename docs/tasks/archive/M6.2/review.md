# 代码审查

## 差异与风险处置

- 范围复核（round-03 限定返工）：仅修改测试、测试辅助逻辑、相关文档与任务材料；未改数据库表/字段/索引、触发器正式逻辑、前端、Harness、Git Hooks、依赖或历史证据（round-01、round-02 保持原样）。清理逻辑已彻底移除最大 ID 范围删除：`test_audit.py` 删除 `DELETE FROM audit_logs WHERE id > baseline`，`audit_helpers.py::purge_audit_logs` 仅按明确归属的临时业务对象、临时操作者 operator_id、精确审计主键 audit_ids 与表名+record_id 精确键（含唯一标记）清理；对测试内被删除的临时对象审计行通过显式登记的表名+record_id 精确键或 JSON 业务引用归属清理，不使用宽泛原因文本、时间范围或 ID 范围。
- 跨会话隔离反例：新增 `test_fixture_cleanup_preserves_other_session_audit_rows`，独立连接以 SYSTEM 上下文创建带独立唯一标记的合法审计记录与房间；执行当前测试夹具清理后本测试审计与业务行清除、另一会话记录全部字段逐列不变、其房间仍在；最后由该独立夹具仅清理自己的房间与表名+record_id 精确审计行。已核查全部测试与数据库验证脚本：`test_database.py` 仅按唯一 marker 与精确审计主键清理本身行；其他夹具清理均通过 `fixture_record_ids` + `purge_audit_logs` 精确归属，无越界删除。
- 全新初始化审计基线：重新独立计算生成器产出与触发器覆盖：基础阶段 study_rooms INSERT 5 + seats INSERT 216 + room_schedules INSERT 35 = 256（users 为 INSERT 不设审计触发）；预约阶段 reservations INSERT 10000 + violations INSERT 800 + users restricted_until UPDATE 60 + seats MAINTENANCE UPDATE 4 = 10864；总数 11120（原 11116 为算术错误）。已修正 `database/README.md`、`README.md`、`docs/design.md`、`docs/data-dictionary.md` 与 round-03 报告；明确 11120 为离线按生成规则计算的预期基线而非真实全量导入实测，并披露未执行真实全新空库重建。`test_audit.py` 由 `_expected_demo_audit_baseline` 调用实际生成器函数计算并断言各组成与总数、核对文档数值与披露，保留隔离事务真实审计增量验证；已批准计划与历史证据不改。
- 全局空审计依赖修复：`test_admin.py::test_real_db_admin_context_transaction_local_and_no_audit_writes` 改为测试前插入带唯一标记的合法既有审计基线行（非零基线），断言测试前后目标操作者 42/43 无新增、审计增量 0、既有行集合逐行不变、基线行完整保留，并按精确审计主键清理夹具行；其他测试为相对基线快照与精确归属清理，`baseline.sql` A05 不计 operator_id 为 NULL 孤儿引用，无其他全局空审计表依赖。
- 清理与基线核对：最终 `quietseat_test` 九表计数与演示快照一致（users=302、study_rooms=5、seats=216、room_schedules=35、room_closures=0、reservations=10000、violations=800、audit_logs=0、sessions=0），正式 10 个触发器与 3 个函数保留，无 m62 临时函数/触发器/序列/用户/房间，序列未重置；回环 uvicorn/Vite 已停止（8000/5173 无监听），临时脚本已清理，凭据未写入日志或证据。
- 未覆盖与披露：未执行真实全新空库重建；11120 是计算预期基线而非真实全量导入实测；M6.2 不改前端，ui 仅既有管理员占位页与学生首页真实只读烟测，管理界面与审计页面交互留待 M6.3。

## 逐项人工复核

- AC01：白名单与触发器语义未变；round-03 目标测试中 `test_audit_whitelist_changed_fields_and_sensitive_exclusion`、`test_audit_ddl_contract_inventory_and_docs` 通过，正式 10 触发器/3 函数、`audit_logs` 9 列与 `sessions`/`audit_logs` 无触发器核对通过；证据 `logs/audit-db.txt`。
- AC02：`test_audit_context_rejections_and_business_attribution` 与 `test_connection_reuse_rollback_and_context_isolation` 通过，覆盖缺失/非法角色、角色不匹配、SYSTEM 携带旧 operator_id、学生空间维护/限制/违约写、学生操作他人预约、同连接切换与回滚泄漏、并发隔离；`logs/audit-db.txt` 显示 18 passed。
- AC03：`test_transaction_atomicity_and_reauditable_fault_injection` 通过，覆盖正常提交、业务后抛错共同回滚、审计写入失败回滚、多行中途失败零部分提交、事务内临时对象无残留；回滚演练改为按精确业务对象与捕获审计主键核对；证据 `logs/audit-db.txt`。
- AC04：多行嵌套创建与复合键定位、changed-only UPDATE、无变化不写、重复操作不新增审计由 `test_audit_whitelist_changed_fields_and_sensitive_exclusion` 与 `test_audit_context_rejections_and_business_attribution` 校验通过。
- AC05：`test_admin_audit_and_violation_readonly_api` 与 round-03 回环真实 HTTP 验证 audit-logs 权限、筛选、分页、日期闭区间边界、非法参数与 9999-12-31 返回 422、只读 405、字段与敏感扫描；`logs/audit-api.txt` 显示管理维护与 SYSTEM 审计查询结果正确、无敏感摘要。
- AC06：`test_admin_audit_and_violation_readonly_api` 与轮次 API 联调验证 violations 按 reservation_id 返回 total=1 最小学生标识、业务时间 `2027-01-01T10:15:00+08:00`、权限矩阵、非法参数 422 与只读方法 405；无密码摘要或会话信息。
- AC07：`test_ddl_idempotent_reapply_and_transaction_rollback` 与 `logs/audit-db.txt` 记录 psql 单事务重复应用 06_triggers.sql 退出码 0、失败事务整体回滚恢复 audit_seats 且无临时对象残留；`init.sql` 顺序 01/02/05/06 保持；文档同步安装/重跑/失败恢复与上下文说明。
- AC08：Harness `regression` 为 118 passed（108 既有测试全部保留 + 10 audit 测试）in 258.04s，`check_project.py`、vue-tsc 与 vite build 通过；前端 20 套件 101 项实测 101 pass 0 fail；无删除、跳过或弱化业务断言。
- AC09：round-03 真实 ego-browser 只读烟测管理员 `/pending`（hasPlaceholder=true、退出登录）与学生 `/home`（hasRooms=true、桌面 1440×900 与移动 390×844 无横向溢出、底部导航文字正确、errorEvents=0）；三张真实 PNG 尺寸核对一致；未建设管理界面。
- AC10：所有夹具清理改为严格归属判断；新增 `test_fixture_cleanup_preserves_other_session_audit_rows` 证明本测试清理后独立会话合法审计行完整不变且随后仅清理自身记录；最终九表、演示快照、`audit_logs=0`、`sessions=0`、序列未回退、正式触发器保留、无临时对象与回环进程残留均已核对；未修改演示数据或表结构。
- AC11：`test_demo_generator_compatibility_and_dual_baselines` 通过实际生成器计算组成（5/216/35/10000/800/60/4）与分阶段 256/10864、总数 11120，校验文档一致性与 11116 不再出现，并保留隔离事务真实审计增量与回滚验证；文档明确 11120 为离线计算预期基线而非真实全量导入实测并披露未执行真实全新空库重建；当前既有测试库基线仍为 `audit_logs=0`。
- AC12：`test_admin_concurrency.py` 回滚精确对账 3 参数化用例通过，仍验证已回滚管理员操作新增审计 0、成功学生预约新增正确学生 INSERT 审计、其他记录不受影响；108 项原测试保留通过；清理辅助增强后全部既有测试通过。
- AC13：四个原子性场景与事务内可回滚故障注入在 `test_audit.py` 与 `logs/audit-db.txt` 中验证，独立连接核对业务行、审计数与敏感字段；故障注入对象回滚后 `pg_proc`/`pg_trigger`/`pg_class` 与既有关联清单无残留。
- AC14：业务归属与可信边界用例通过；文档维持 SYSTEM 合法范围区分、`operator_role` 由当前 `users.role` 推导的历史局限、事务上下文可信边界、不承诺抵抗任意数据库权限操作者及自由文本处理原则，并补充通用测试不得依赖全局空审计表的清理边界说明。

## 轮次记录

- round-01、round-02 全部历史证据保留不覆盖；round-03 重新采集 static/build/regression 与数据库、回环 API、真实浏览器 UI、前端 101 项证据，针对三项限定返工增加隔离反例、按生成器计算 11120 预期基线与非零既有审计基线正向验证。
