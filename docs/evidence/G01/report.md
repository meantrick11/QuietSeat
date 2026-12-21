# G01 项目治理验收材料

## 环境与变更
2026-12-21，Windows，初始分支 chore/bootstrap，追加远端规则后使用 chore/g01-project-harness。origin 已连接 meantrick11/QuietSeat，核验时为空仓库。无提交、未暂存、未推送。治理范围含依赖、任务状态、分支和验收后推送规范。

## 实测结果
见 [命令记录](checks.txt)。当前任务是唯一待验收项，执行中检查应拒绝。创建本报告前 review 已拒绝缺少 report.md 的状态。预览只输出命令，未产生 .venv 或 .cache。

## UI 联调
本项无产品界面或 API 修改。未启动 Qoder、浏览器或应用服务。M0.4 需独立授权与真实联调。

## 回归与风险
执行静态文档检查和 Git 忽略检查。未执行真实安装、写库或业务测试。脚本仅检查格式与证据存在性，无法识别伪造的批准或截图，不取代用户复核。没有开启系统级拦截。

## 用户复验
在项目根目录运行 python scripts/check_project.py、python scripts/task_gate.py review G01 与 python scripts/bootstrap.py。检查权限和项目目录是否符合预期。认可后使用 docs/qoder.md 首次接手提示词。
