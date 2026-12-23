# M0.2 · 后端健康检查核验

## 目标与排除项
核验已有 backend/app/main.py 与 backend/tests/test_health.py 满足 M0.2 要求：GET /api/health 返回 HTTP 200，响应体完整等于 {"service":"quietseat","status":"ok"}，健康检查不依赖数据库连接；使用项目内隔离环境完成真实 pytest 验证并保存分轮证据。已有实现经核对已满足要求，计划不修改业务代码。排除项：不修改 backend/ 与 frontend/ 源码及依赖清单、不安装或升级依赖、不连接或写入数据库、不启动前端或浏览器联调、不修改 scripts/ 与 Harness、不安装 Git Hooks、不进入 M0.3 或 M1、不自行验收、提交、推送或合并。若实测发现问题，立即停下并申请最小修复的范围变更。

## 基线与依赖
分支 feat/m0.2-health-check，从与 origin/develop 一致的 develop 提交 b70df59de82e9498c9da2fcfe71d0a49c72223f4 经 task.py create 创建，依赖 G02 与 M0.1 已归档。工作区干净，python scripts/check_project.py 通过，task.py ready 通过。使用项目内 .venv（Python 3.13 隔离环境，pytest 9.1.1、httpx 0.28.1）与既有 frontend/node_modules 进行回归构建，不新装依赖。按执行手册技能路由：计划前使用 writing-plans；核验测试与最小修改使用 tdd 或 test-driven-development；故障排查使用 systematic-debugging；交付前使用 code-review。技能仅作指南，不自行授权安装、提交、推送或分派。

## 文件与权限
仅允许读取 backend/app/main.py、backend/tests/test_health.py 及相关配置；允许写 docs/tasks/active/M0.2/ 下的 plan.md、execution.md、review.md、acceptance.md、archive.md 与本项 evidence/round-NN 证据文件；允许经 task.py 执行 plan、testing、run、preflight、verify、review 及必要的 block/fail 流程；允许在 backend/ 使用项目 .venv 运行 pytest 和在根目录运行 python scripts/check_project.py 做局部核验。禁止修改 backend/、frontend/、scripts/、docs/ 其他文件，禁止写入 task.json，禁止安装依赖、修改全局环境或写库，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 逐行核对 backend/app/main.py 与 backend/tests/test_health.py，确认路由路径、方法、状态码与完整响应体符合要求，且应用仅导入 FastAPI、不导入数据库或读取 .env；记录核对结论与是否需要修改。
2. 在 backend/ 使用 ..\.venv\Scripts\python.exe -m pytest -q tests/test_health.py 与全量 pytest 做局部实测，确认项目内隔离环境下真实通过，记录实际输出与用例数。
3. 在根目录运行 python scripts/check_project.py，并复查 git status --short --branch、git diff --check、git diff，确认除本项材料外无意外改动。
4. 运行 task.py testing 创建 evidence/round-01，依次运行 task.py run 采集 static、unit、regression 自动证据；填写 report.md 与审查记录 review.md，不手填自动项结果。
5. 运行 task.py preflight 与 task.py verify 完成技术验证，再运行 task.py review 并停在 ACCEPTANCE 等待用户验收。

## 验收矩阵
必测项为 static、unit、regression，均在本项 evidence/round-01 中由 Harness run 采集实际结果与日志。static 对应 python scripts/check_project.py 工程检查；unit 对应项目内隔离 .venv 在 backend/ 运行 pytest，覆盖 tests/test_health.py 对 /api/health 的 HTTP 200 与完整响应体断言；regression 对应工程检查、项目内 pytest、前端 vue-tsc 类型检查与 Vite 构建的复跑。本任务不涉及数据库连接与写入，db 不适用；不涉及页面与浏览器交互，api、ui、e2e 不作本项必测，接口行为由 pytest 进程内 ASGI 请求验证；integration 不作独立必测项，健康检查回归不涉及跨服务启动；build 已包含在 regression 的固定命令中。全部必测项须为 PASS 且证据为本轮真实非空文件。

## 停止条件
任一必测项失败、隔离环境缺失、计划外文件需要变更或发现接口行为不符时保留现场并按手册 fail 或 block 报告，不跳过、不放宽断言、不手填结果、不修改代码凑通过。计划批准后按顺序逐步实施，技术验证 PASS 后停在 ACCEPTANCE 展示验收材料并停止，未获用户明确验收前不得 accept、commit、push、archive，也不得开始 M0.3 或其他任务。
