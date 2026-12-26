# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 复核 M2.1 生成器与 quietseat_test 基础数据：users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216（全 ACTIVE）、room_schedules=35、room_closures/reservations/violations/audit_logs/sessions 均为 0、restricted_until 非空 0；确认 --stage reservations 方案与 4 个固定维修座位，不清空基础数据
- [x] S02 扩展 scripts/generate_demo_data.py：新增 --base-time（默认 14:00，Asia/Shanghai，08:30–19:00 对齐半点）、--stage（base 保留 M2.1 预览输出，reservations 需基础数据完整且预约/违约/闭馆为空）与 --inject-failure；非法 stage、非法 base-time、缺目标库、非 quietseat_test、非回环主机、缺凭据及无 --apply 的注入均退出码 2 拒绝
- [x] S03 固定种子 20261225 生成 10,000 条预约到 quietseat_test：COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100；violations=800 且每条 NO_SHOW 唯一违约、created_at 等于开始后 15 分钟（Q2/Q3/Q5）
- [x] S04 生成时按上海日期校验 R05 且独立 SQL 重算：最大每日 480 分钟、超限行 0（300 用户、8476 用户日）；COMPLETED 按实际学习分钟，CANCELLED/NO_SHOW 记 0（Q8）
- [x] S05 按违约时间升序实现 R09 滚动 30 天第 3 次违约限制：库内受限用户 60 与 SQL 独立重算 60 一致、mismatches=0、trigger_count=601、基准时刻仍受限 55、已过期 5，未触发用户为空（Q9/Q16/Q17）
- [x] S06 R06 与 R09 联动：601 个限制区间内新建预约为 0；所有预约 created_at 早于 start_time（违规 0）且不晚于基准时刻 14:00（违规 0）（Q10）
- [x] S07 任意状态同座位重叠 0、同用户重叠 0、孤儿引用 0；时段对齐半小时、时长 30 分钟至 4 小时、同日开放时段内，按状态填充时间戳并通过数据库 CHECK；整批写入在单事务提交
- [x] S08 基准日 2026-12-25 与 14:00 样例：可签到 BOOKED student180 求知自习室/A21 14:00–17:00（签到窗口 13:50–14:15）；待违约 BOOKED student020 晨光自习室/A02 08:00–09:00（截止 08:15 已过）；CHECKED_IN student065 阅览自习室/A16 13:55 签到、14:00–17:00；基准时刻空闲座位 111 个；4 个维修座位为阅览自习室 A37–A40 且有效预约为 0（Q12–Q15）
- [x] S09 回滚快照覆盖 9 张表计数、座位状态与 users.restricted_until；注入失败退出码 1，staged 阶段 reservations=10000、violations=800、MAINTENANCE=4、受限用户=60，回滚后 before_equals_after=true、restored=true，psql 复核 reservations/violations/维修/受限均为 0、users=302
- [x] S10 更新 database/README.md 的 reservations 阶段说明：命令、状态分布、R05/R06/R09 口径、基准日期时刻与签到窗口、样例、回滚验证及拒绝规则；未实现 baseline.sql 或 A05
- [x] S11 局部验证：两次预览 diff 一致 deterministic=ok；重复 --apply 退出码 2（reservations 应为 0 行实际 10000 行）且库内数据保持 10000/800/4/60；db 原始日志中 Q1–Q17 经独立 SQL 核对全部符合预期（Q9/Q10 初次因缺 WITH RECURSIVE 报错，修正后重跑通过并保留原输出）
- [x] S12 运行 python scripts/check_project.py 输出 OK: 222 files, 10 stages, 20 cases；git diff --check 通过；git status 仅改动 scripts/generate_demo_data.py、database/README.md 与本项任务材料；扫描生成器、README 与 db 原始日志中凭据残留 0 处；已清理本地临时脚本与预览文件
