# G02 技术验证与人工验收申请

## 环境与变更
Windows，Python 标准库与 Git。分支 feat/g02-task-lifecycle，基线 4615cbb。仅项目治理，无安装或业务写入。

## 实测结果
[自动化测试](tests.txt) 覆盖 8 组流程场景，退出码 0。包括审批与分支、计划锁定、阻塞恢复、分轮返工、伪完成、缺图、变更失效、取消、交付与重新克隆。另见 [工程检查](checks.txt) 和 [结构化结果](results.json)。

## UI 联调
G02 无产品 UI、API 或数据库变化。使用缺图反例验证 UI 门槛，未运行产品浏览器测试。M0.4 需要真实 ego-browser 联调。

## 回归与风险
隔离 Git 验证使用本机临时仓库。未对项目真实远端推送 G02。用户确认、证据真实性和提交范围仍需人工核对。历史失败原因及处置见本项执行记录。

## 用户复验
先核对 git status -sb 与分支。运行 python scripts/check_project.py、python scripts/task.py audit 以及 python -m unittest discover -s scripts -p test_task.py -v。查看任务目录与代码差异，确认 G02 是否可以验收。未获确认前禁止 accept、提交、推送或启动下一项。
