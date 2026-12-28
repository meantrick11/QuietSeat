# 代码审查

差异范围：修改 database/05_functions.sql、database/README.md、docs/design.md 与 README.md；新增 backend/app/services/expiry.py、backend/app/repositories/expiry.py、backend/tests/test_expiry.py；修改 backend/app/services/reservations.py 创建前按需调用、backend/app/repositories/reservations.py 的 R05 已完成分钟口径、backend/app/main.py 生命周期按配置接入周期任务；未修改既有表结构、约束、认证、房间与预约接口响应、依赖、前端、Harness 与旧证据。

风险等级与处置结果：中高风险，已完成正反验证与回归并披露事故。calculate_study_minutes 与 R05 口径统一且边界用例通过；process_expired_reservations 以截止时刻记违约、按月滚动窗口设置 7 天限制、重复扫描幂等、已签到到期按计划结束时间结算；创建前按需处理限定当前用户；周期任务默认关闭且异常记录不静默吞错。首轮测试误改演示基线后已按确定性计划精确恢复并经 A05 与快照核验，随后增加可选用户范围参数并重新验证。

风险：测试首轮全量过期处理误改 quietseat_test 演示数据（400 条预约、300 条违约、23 个用户限制字段与 updated_at），已备份并按 M2.2 确定性计划精确恢复，恢复后 A05 PASS 与基线快照一致；请验收时重点审阅事故披露。

风险：实现为 process_expired_reservations 增加可选 p_user_id 参数（默认 NULL 保持全量行为），与计划文本的一参数签名存在向后兼容扩展。

风险：真实数据库用例依赖临时 TEST_DATABASE_URL 与 PGPASSWORD，未提供时明确失败而不跳过。

未覆盖情形：A12 管理员解除与原因审计属于 M6/A15；终态非法回退触发器属于 M4.4；前端展示属于 M5；周期任务随应用生命周期的启用路径未在真实环境以正数间隔长时间运行，仅验证循环函数、停止事件、异常记录与配置解析。

- AC01：核对学习分钟函数与 R05 回归：空值、夹取、负区间与秒级取整结果正确，13:55 签到 15:00 签退得 60；R05 改调函数后完整 pytest 72 passed。
- AC02：核对 A10 与已签到到期结算日志：14:14:59 不变、14:15 记 NO_SHOW 且违约 created_at 为截止时刻与唯一、重复扫描计数 0；CHECKED_IN 到计划结束时间结算 COMPLETED 且 check_out_time 为计划结束时间，重复扫描不变。
- AC03：核对 A12 滚动窗口与限制用例：窗口外旧违约不计、第 3 次违约设置 7 天限制、期内不提前重置、重复扫描幂等、限制期创建被拒且过期后成功，并记录管理员解除与审计由 M6/A15 覆盖。
- AC04：核对按需与周期测试及回环日志：创建前按当前用户处理过期记录，周期循环按注入时钟与停止事件退出并记录异常，环境变量解析符合口径，回环未启用周期任务。
- AC05：核对函数签名、文档同步与回环日志：函数已应用且数据库说明、设计与 README 更新，健康与预约接口无回归，受控时钟下创建触发按需过期处理且响应与数据库一致。
- AC06：核对快照、回归与事故修复：9 表行数、状态分布、违约与受限用户与基线一致、临时标记为 0、序列未重置；静态与完整回归通过；演示误改已按确定性计划恢复并记录备份与核验结果。
