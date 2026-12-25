# 代码审查

记录差异范围、风险等级、处置结果和未覆盖情形。

差异范围：新增 docs/data-dictionary.md，更新 docs/README.md 与 database/README.md 各一处入口链接，新增本项材料与证据；无 SQL、源码、依赖或旧证据改动。风险等级：低（文档与设计一致，无运行时行为变化）。处置结果：无需修复；自动证据由 Harness 采集，未手填。

- AC01：对照 01_schema.sql 与 02_constraints.sql 逐表核对，9 张表字段、类型、主键、候选键（username、building+floor+name、room_id+seat_number、room_id+position_x+position_y、reservation_id、token_hash 等）、外键、CHECK 与两条排斥约束均与脚本一致。
- AC02：逐表给出主要函数依赖与 3NF 判断，复合候选键检查部分依赖，单属性键与经外键路径检查传递依赖，汇总表未发现部分或传递依赖，理由与字段事实一致且未凭空宣称 BCNF 以外性质。
- AC03：文档解释 audit_logs 脱敏前后快照用于 A15 追溯、排除密码与令牌、JSON 快照为事件事实；layout_config 仅存门窗墙体装饰几何、座位数据由 seats 规范存储；容量、房间归属、学习分钟与限制状态由关系计算而不设冗余列。
- AC04：docs/README.md 与 database/README.md 的相对链接经 check_project.py 校验有效；Harness 采集 static 与 regression 均 PASS，变更仅限计划文件。
