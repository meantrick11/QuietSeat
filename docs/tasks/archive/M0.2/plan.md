# M0.2 · 后端健康检查核验

## 目标与排除项
核验已有 backend/app/main.py 与 backend/tests/test_health.py 满足 M0.2 要求：GET /api/health 返回 HTTP 200，完整响应体为 {"service":"quietseat","status":"ok"}，健康检查不依赖数据库连接；使用项目内隔离环境完成真实 pytest 验证。接口契约通过 pytest 进程内 ASGI HTTP 请求验证，无需独立启动服务或重复浏览器联调。已有实现经核对已满足要求，计划不修改业务代码。排除项：不修改源码与依赖清单、不安装依赖、不连接或写入数据库、不启动前后端服务、不修改 Harness、不安装 Git Hooks、不进入 M0.3 或 M1、不自行验收、提交、推送或合并。实测若发现问题，停下申请最小修复的范围变更。

## 基线与依赖
分支 feat/m0.2-health-check，从同步的 develop 提交 b70df59 经 task.py create 创建，依赖 G02 与 M0.1 已归档；启动检查与 task.py ready 均已通过。使用项目内 .venv 与既有 frontend/node_modules，不新装依赖。技能路由：计划前 writing-plans；核验测试 tdd 或 test-driven-development；故障排查 systematic-debugging；交付前 code-review。

## 文件与权限
仅读取源码与配置，仅写入 docs/tasks/active/M0.2/ 下的本项材料与 evidence/round-NN 证据；按执行手册与 Git 规范使用 task.py，禁止修改源码、Harness 与 task.json，禁止安装依赖、写库、直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 backend/app/main.py 与 backend/tests/test_health.py：确认路由路径与方法、HTTP 200、完整响应体及无数据库或 .env 依赖，记录是否需要修改。
2. 在 backend/ 使用项目 .venv 运行 pytest 目标用例与全量测试，确认隔离环境下真实通过并记录实际输出。
3. 运行 python scripts/check_project.py，复查 git status --short --branch、git diff --check、git diff，确认无计划外改动。

## 验收矩阵
必测项为 static、unit、regression，均由 Harness run 采集本轮实际结果与日志。static 对应工程检查；unit 对应项目内隔离 .venv 的 pytest，覆盖 /api/health 的 HTTP 200 与完整响应体断言；regression 对应工程检查、pytest、前端类型检查与构建复跑。不涉及写库，db 不适用；不涉及页面交互，api、ui、e2e 不作必测，接口契约已由进程内 ASGI HTTP 请求验证；integration 不作独立必测，build 已包含在 regression 中。全部必测项须为 PASS 且证据为本轮真实非空文件。

## 停止条件
实施步骤完成后，按生命周期依次执行 testing、run、preflight、verify、review，这些属于测试与交付环节而非实施步骤。任一必测项失败、环境缺失或计划外变更时保留现场并 fail 或 block，不跳过、不放宽断言、不手填结果。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得开始其他任务。
