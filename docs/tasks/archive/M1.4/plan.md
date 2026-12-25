# M1.4 · 数据字典与 3NF 说明

## 目标与排除项
新建 docs/data-dictionary.md，基于当前 database/01_schema.sql 与 02_constraints.sql 逐表整理 9 张表的字段、主键、候选键、外键、CHECK 与排斥约束、函数依赖及 3NF 说明，并解释 audit_logs 脱敏快照与 study_rooms.layout_config 布局 JSON 的用途、边界与取舍；补充文档导航入口。排除项：不修改数据库结构、SQL、源码、依赖或 Harness，不连接或写入数据库，不改旧归档证据，不进入 M2，不自行验收、提交、推送或合并。

## 基线与依赖
分支 docs/m1.4-data-dictionary，从已同步的 develop 提交 22e96df 经 task.py create 创建；依赖 G02、M0.1～M0.4 与 M1.1～M1.3 均已归档。数据事实以当前 DDL 脚本、requirements.md 与 design.md 为准，可直接引用 M1.2、M1.3 的既有证据但不重复写库。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不赋予写库、安装或交付权限。

## 文件与权限
仅读取 database/、docs/、backend/、frontend/ 与既有证据；仅写入 docs/data-dictionary.md、docs/README.md 导航入口、database/README.md 关系说明中的数据字典链接，以及 docs/tasks/active/M1.4/ 本项材料与 evidence/round-NN 证据。禁止修改 SQL、源码、依赖、Harness、task.json 与旧归档证据，禁止连接数据库、直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 依据 database/01_schema.sql、02_constraints.sql、requirements.md 与 design.md，逐表核对 9 张表的字段、类型、主键、候选键、外键与 CHECK 或排斥约束，确认文档事实与当前 DDL 一致。
2. 编写 docs/data-dictionary.md：逐表列出字段与约束、主键、候选键和外键，写明函数依赖与 3NF 判断依据（含是否存在部分或传递依赖），说明为何保留规范化结构。
3. 在文档中解释 audit_logs 的脱敏前后快照边界、study_rooms.layout_config 仅存装饰几何的用途，以及容量、归属与状态统计不落冗余列的理由。
4. 在 docs/README.md 与 database/README.md 增加或核对数据字典入口与相对链接，保证相关文档互相指向一致。
5. 运行 python scripts/check_project.py、git diff --check 与 git status，核对文档链接有效且变更仅限计划范围，未连接或写入数据库。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | docs/data-dictionary.md 覆盖 9 张表全部字段、主键、候选键、外键与 CHECK 或排斥约束，并与当前 SQL 定义逐项一致 | static、人工复核 |
| AC02 | 每张表给出函数依赖与 3NF 判断依据，明确部分依赖与传递依赖检查过程，不凭空宣称 | static、人工复核 |
| AC03 | 说明 audit_logs 脱敏快照与 layout_config 装饰几何的用途、边界和不设冗余列的取舍理由 | static、人工复核 |
| AC04 | docs/README.md 与 database/README.md 的数据字典链接有效，工程检查、后端 pytest、前端类型检查与构建回归通过，未连接数据库 | static、regression |

## 停止条件
本任务必测项为 static、regression，均由 Harness run 采集；db 不在本轮（文档任务不连接数据库，引用现有 M1.2、M1.3 证据）。实施步骤完成后按生命周期执行 testing、run、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若发现 DDL、需求与文档事实冲突或需修改结构，立即保留现场并 block 或申请 revise，不臆造约束或放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M2。
