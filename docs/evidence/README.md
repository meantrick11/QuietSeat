# 验收记录

## 阶段证据

[M2 验收单](../milestones/M2.md)列出三项最终轮次和只读查询基线，区分归档快照与实时数据库状态。

[M0 验收单](../milestones/M0.md)列出工程基线、健康接口、前端构建和真实浏览器联调的最终轮次。M0.1～M0.4 均已归档。单项归档和阶段确认分开记录。

集成基线为 develop。最新状态以 task.py list 和 audit 为准。治理任务见[任务索引](../tasks/INDEX.md)及归档记录。数据库阶段按[路线图](../superpowers/plans/2026-12-21-quietseat.md)另行核验，初版 DDL 不作为 A02～A04 实测证据。

## 2026-12-21 · 历史初始化记录
以下为项目初始化时的记录，仅作历史参考；后续以任务归档及本机 Git 回执为准。

工作分支 chore/bootstrap，尚无提交。当前使用本机 Python 3.13 环境。M0 待联调，M1 仅有初版 DDL，其他阶段未执行。

| 检查项 | 实测情况 |
|---|---|
| 根目录 python scripts/check_project.py | 30 个文件、10 个阶段、20 组用例，文档链接及 SQL 引用检查通过。未验证 SQL 执行语义 |
| backend 下 python -m pytest -q | 1 passed，ASGI 进程内验证 /api/health，无数据库依赖 |
| frontend 下 npm.cmd ls --depth=0 | 5 个直接依赖未安装，尚未构建或浏览器联调 |
| PostgreSQL | 检测到 psql 18 客户端，未连接数据库，未执行 SQL |

## 后续留证格式

[G01 治理验收](G01/report.md) 与本目录原模板仅为旧版历史。G02 起使用 [任务索引](../tasks/INDEX.md) 和 [执行手册](../harness.md) 中的分轮证据。旧版 task_gate.py 的历史命令不再作为状态操作入口。

## 集成交接

按[执行手册](../harness.md)区分验收封存和集成归档。历史分支的验收记录不替代新基线上的整合回归，缺少原始缓存需披露。
