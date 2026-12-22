# G04 第一轮验证

## 环境与变更
独立工作树 quietseat-g04，基线 d4cef9f。使用本机 Python、Git、Node 和本项目隔离依赖。改动集中在命令门禁、归档恢复、测试与交接文档。

## 实测结果
[静态检查](logs/static.txt)扫描 94 个文件、10 个阶段、20 个用例。[专项测试](logs/unit.txt)通过 9 项，已包含在[全量回归](logs/regression.txt)的 23 项中。后端 pytest 1 项通过，前端 vue-tsc 与 Vite 构建通过。命令、退出码、输出摘要见 [manifest](manifest.json)。

## UI 联调
本次只改研发工具和规范，不改变产品接口与界面。未运行浏览器或数据库操作。

## 回归与风险
本地 bare 远端与真实 worktree 覆盖任务交付、回归失败与重试、远端漂移、篡改、重复发布及克隆恢复。夹具内以小命令替代项目负载，本轮另行实际执行完整项目回归。未使用真实远端测试写操作。M0.1 的 deb8bcd 与本项重叠七份文档，需在单独授权下逐份核对。仅在临时仓库模拟其已纳入 develop 时的恢复，不代表真实集成。

## 用户复验
在本工作树运行 python scripts/task.py summary G04 与 python scripts/task.py audit。独立复跑可使用 python -B -m unittest discover -s scripts -p "test_*.py" -v。保留本地原始缓存，不重复采集当前轮次。
