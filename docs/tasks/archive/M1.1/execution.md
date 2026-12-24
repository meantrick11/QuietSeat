# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 只读核对 quietseat-m0-review 的 M0 验收单与 README、evidence、milestones、路线图改动，记录 5 个文件 SHA-256，未修改该工作树
- [x] S02 逐表核对 9 张表的主键、唯一、外键、CHECK 与两条 GiST 排斥约束，确认 check.sql 缺扩展与对象完整性核验，reservations 缺提前结束不早于 start_time 约束，其余结构复用不改
- [x] S03 在 database/01_schema.sql 增加 CHECK (check_out_time IS NULL OR check_out_time >= start_time)；增强 database/check.sql 只读核验 btree_gist 扩展、9 张表、两条命名排斥约束及缺失对象；init.sql 与 02_constraints.sql 加载顺序无需改动
- [x] S04 更新 database/README.md 结构说明、check.sql 期望输出与待数据库验证假设；将 m0-review 的 5 个 M0 文档原样同步到本分支，SHA-256 与来源逐一一致
- [x] S05 运行 python scripts/check_project.py 通过（165 files, 10 stages, 20 cases），git diff --check 通过，差异仅在计划列出的 database/ 与 M0 文档文件，未连接或写入数据库
