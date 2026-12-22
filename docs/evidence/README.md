# 验收记录

## 当前状态
集成基线为 develop，d4cef9f 是首次整合记录。最新状态以 task.py list 与 audit 为准。G02、G03、M0.4 已验收并归档；隔离环境、后端 pytest、前端类型检查与构建及真实浏览器 A01 联调见 [M0.4 round-02 报告](../tasks/archive/M0.4/evidence/round-02/report.md)。M0.1～M0.3 待逐项核验；M1 仅有初版 DDL，未连接数据库，其他阶段未执行。

| 任务 | 状态 | 验收材料 |
|---|---|---|
| G02 | ARCHIVED | [任务元数据](../tasks/archive/G02/task.json) |
| G04 | ARCHIVED | [集成门禁](../tasks/archive/G04/task.json) |
| M0.1 | 已验收，归档以工具核验为准 | [工程基线](../tasks/archive/M0.1/task.json) |
| G03 | ARCHIVED | [任务元数据](../tasks/archive/G03/task.json) |
| M0.4 | ARCHIVED | [任务元数据](../tasks/archive/M0.4/task.json) |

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
