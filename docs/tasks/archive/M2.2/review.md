# 代码审查

差异范围：修改 scripts/generate_demo_data.py（新增 reservations 阶段、R05/R06/R09 生成与自检、基准日样例、事务回滚快照验证）、database/README.md（reservations 阶段说明）与 docs/tasks/active/M2.2/ 本项任务材料及 evidence/round-01；未修改 DDL、后端、前端、依赖、Harness 或旧证据。风险等级：中低（仅向已授权的 quietseat_test 单事务写入演示数据，入口具备基础数据校验、参数拒绝与重复写入拒绝，回滚快照覆盖全部表计数、座位状态与 users.restricted_until）。处置结果：按修订计划实现并以独立 SQL 复核，未发现阻断问题；对 Q9/Q10 初次缺 WITH RECURSIVE 的查询错误已在同一轮实现阶段修正重跑并保留记录。风险：M2.1 基础账号 created_at 晚于部分历史预约 created_at，属演示数据构造局限；4 个维修座位仅保证基准日无有效预约；R09 在限制期结束后可再次触发，restricted_until 保存最后一次触发结果。未覆盖情形：未实现 M2.3 的 baseline.sql/A05，未验证 API、认证与统计；未启动服务或浏览器。

- AC01：独立 SQL 核对 reservations=10000，COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100；violations=800 且每条 NO_SHOW 唯一违约、created_at 与 start_time+15 分钟不一致为 0，见 logs/db.txt Q2/Q3/Q5。
- AC02：窗口 2026-09-27 至 2026-12-25 共 90 天；同座位与同用户任意状态重叠均 0、孤儿引用均 0；两次预览 diff 一致 deterministic=ok，见 logs/db.txt 预览段与 Q4/Q6/Q7。
- AC03：SQL 按上海日期重算 300 用户、8476 用户日，最大每日有效时长 480 分钟、超限 0 行；COMPLETED 按实际学习分钟计，CANCELLED/NO_SHOW 记 0，见 logs/db.txt Q8。
- AC04：库内受限用户 60 与独立 WITH RECURSIVE 重算 60 一致、mismatches=0、trigger_count=601、未触发用户为空，基准时刻仍受限 55、过期 5，见 logs/db.txt Q9/Q16/Q17。
- AC05：按违约时间独立重算限制区间 601 个，预约 created_at 落入限制期为 0 条、created_at 晚于基准时刻 0 条、不早于 start_time 0 条，见 logs/db.txt Q10。
- AC06：基准日 14:00 样例核对可签到、待违约、CHECKED_IN 各 1 条且符合 R07 窗口，空闲座位 111 个，4 个 MAINTENANCE 座位有效预约 0，见 logs/db.txt Q11–Q15。
- AC07：注入失败退出码 1，staged 为 reservations=10000/violations=800/维修 4/受限 60，回滚后 before_equals_after=true、restored=true，psql 复核 0/0/0/0 与 users=302；重复 apply 退出码 2；README 同步；static 与 regression 由 Harness 采集通过，见 logs/db.txt、logs/static.txt、logs/regression.txt 与 results.json。
