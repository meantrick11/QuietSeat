# G02 · 任务生命周期与归档

## 目标与排除项
用 Python 标准库实现单任务状态机、步骤与多轮证据、人工审批、Git 交付核验及归档。保留 G01 原始资料。禁止安装依赖、改业务、写库、提交或推送 G02。

## 基线与依赖
feat/g02-task-lifecycle 从 origin/chore/g01-project-harness 的 4615cbbac208e5b57086780409207a00abfce26e 创建。使用 writing-plans 和 test-driven-development。用户已明确批准前一轮 G02 方案，验收另行进行。

## 文件与权限
修改 scripts/task.py、task_gate.py、test_task.py、check_project.py、AGENTS.md、README 与 docs 下的流程、模板及证据。仅在临时仓库模拟 Git 交付，项目远端只读。回退时仅处理 G02 自有变更。

## 顺序步骤
1. 编写状态机正反例，在旧版验证缺少新入口。
2. 实现合法状态、返工轮次、证据门槛和可恢复交付。
3. 同步项目规则、路线图引用、模板与 Qoder 提示词。
4. 跑隔离测试、工程检查及审查，保存结果并停止。

## 验收矩阵
必要项为 static、unit、regression。运行 python scripts/check_project.py、python -m unittest discover -s scripts -p test_task.py -v 和 python scripts/task.py audit。验证拒绝跳状态、无授权、缺证、跨分支、重复任务与错误远端，验证验收归档、重试和干净克隆。材料放入 evidence/round-01。未改产品 UI、API、数据库，无需应用联调。

## 停止条件
任何必要项失败不得进入 PASS。G02 在 ACCEPTANCE 等用户验收，不进入 M0.4。
