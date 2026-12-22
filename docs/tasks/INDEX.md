# 任务索引

| 入口 | 用法 |
|---|---|
| [G01 原始验收](G01.md) | 旧版只读记录，已交付 [4615cbb](https://github.com/meantrick11/QuietSeat/commit/4615cbbac208e5b57086780409207a00abfce26e)，不补造旧状态事件 |
| G02 起的任务 | python scripts/task.py status 查看当前项，list 列出历史与 BACKLOG |
| [36 项业务路线图](../superpowers/plans/2026-12-21-quietseat.md) | 未创建的业务任务为 BACKLOG，勾选仅表示人工验收 |
| [任务操作指南](../harness.md) | 审批、验证、交付、阻塞与返工 |
| [阶段验收](../milestones/README.md) | 阶段退出单独确认 |

每项的 task.json 是验收前的状态来源。目录 active/、archive/、cancelled/ 按需生成。模板位于 templates/，元数据和本轮测试结果由命令生成。不要手填状态或复制旧结果。已验收目录出现在 archive/ 不代表已交付，必须核对 Git 和本机归档回执。G02、G03、M0.4 已归档并整合到 develop；后续任务从 develop 经 task.py create 创建。
