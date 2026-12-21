# 验收记录

## 2026-12-21 · M0 初始化

工作分支 chore/bootstrap，尚无提交。当前使用本机 Python 3.13 环境。M0 待联调，M1 仅有初版 DDL，其他阶段未执行。

| 检查项 | 实测情况 |
|---|---|
| 根目录 python scripts/check_project.py | 30 个文件、10 个阶段、20 组用例，文档链接及 SQL 引用检查通过。未验证 SQL 执行语义 |
| backend 下 python -m pytest -q | 1 passed，ASGI 进程内验证 /api/health，无数据库依赖 |
| frontend 下 npm.cmd ls --depth=0 | 5 个直接依赖未安装，尚未构建或浏览器联调 |
| PostgreSQL | 检测到 psql 18 客户端，未连接数据库，未执行 SQL |

## 后续留证格式

每任务新建编号目录，按 [模板](TEMPLATE.md) 保存 report.md 和脱敏原始输出。失败时记录原因与复测结果，不能用设计样例代替实测。历史全局 Python 检查仅为初始化基线，后续验收使用项目 .venv。

[G01 规范与工具检查](G01/report.md)
