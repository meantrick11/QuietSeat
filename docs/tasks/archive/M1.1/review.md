# 代码审查

记录差异范围、风险等级、处置结果和未覆盖情形。

差异范围：database/01_schema.sql 新增 1 条 CHECK；database/check.sql 扩展只读核验查询；database/README.md 更新说明；同步 m0-review 的 5 个 M0 验收文档，SHA-256 一致。未改后端、前端、Harness、依赖、旧证据与既有两版约束文件其余内容。风险等级：中低（DDL 未在数据库执行）。处置结果：最小范围修改，假设已写入待数据库验证章节；自动证据由 Harness 采集，未手填。

- AC01：逐表核对 9 张表主键、唯一、外键、CHECK 与 02_constraints.sql 两条命名 GiST 排斥约束，R02 对齐、时长、跨日与 R04 左闭右开及 BOOKED/CHECKED_IN 部分索引定义完整，无新增语义缺口。
- AC02：新增 CHECK 仅要求 COMPLETED 时 check_out_time 不早于 start_time，空值通过，不影响其他状态；check.sql 只读查询扩展、表、约束及缺失项，未改动已有合理表结构与排斥约束。
- AC03：init.sql 依次引入 01_schema.sql、02_constraints.sql 并单事务提交，加载顺序正确；database/README.md 已同步结构说明、check.sql 期望输出与待库验证假设。
- AC04：同步的 README.md、docs/evidence/README.md、docs/milestones/README.md、docs/milestones/M0.md、路线图说明 SHA-256 与 quietseat-m0-review 来源逐一一致，check_project.py 通过且无断链。
- AC05：Harness 采集 static 与 regression 均 PASS；diff 仅限计划文件，未连接或写入数据库。
