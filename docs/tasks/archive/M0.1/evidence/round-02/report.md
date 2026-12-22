# 本轮验收

## 环境与变更
分支 chore/m0.1-project-baseline，基线 develop d4cef9f。使用本机 Python 3.13.5、Node v24.22.1、psql 18.4 与项目内 .venv、frontend/node_modules、.cache。本轮为 round-01 封存后的返工全量复测；round-01 仅修正报告证据链接，计划范围与六个文档修改不变：README.md、docs/evidence/README.md、docs/git.md、docs/harness.md、docs/qoder.md、docs/tasks/INDEX.md，更新 develop 集成基线、归档现状与新版 Harness 规则表述；未修改业务代码、依赖清单、Harness 实现、数据库脚本或已归档证据，未安装或升级依赖。

## 实测结果
- static：新版 Harness 固定入口 python scripts/task.py run M0.1 static 采集，python -B scripts/check_project.py 输出 OK: 95 files, 10 stages, 20 cases, local links and SQL includes，退出码 0；见 [static.txt](logs/static.txt) 与 [manifest.json](manifest.json)。
- regression：新版 Harness 固定入口 python scripts/task.py run M0.1 regression 采集，依次运行 check_project、项目 .venv pytest、vue-tsc 与 vite build；check_project 输出 OK: 96 files，pytest 输出 1 passed in 0.27s，类型检查退出码 0，Vite 构建 11 modules transformed 并生成 dist 产物，整体退出码 0；见 [regression.txt](logs/regression.txt) 与 [manifest.json](manifest.json)。
- 工具已将两项结果与来源摘要写入 [results.json](results.json)，未手填自动项 PASS。实施期补充运行 Harness 全量 unittest 输出 Ran 17 tests / OK，见执行记录。

## UI 联调
本任务只修改治理与说明文档，不改前端页面、API、代理或依赖，不涉及用户可见界面流程，无 UI/API/数据库/集成行为变更，不启动服务或浏览器；该项不适用，未伪报自动采集。

## 回归与风险
回归：round-02 全量复测工程检查、项目内后端 pytest、前端类型检查与构建全部通过；依赖 pip check 与 npm ls 正常，.venv/package-lock/node_modules/.cache 保持可用；git diff --check 退出码 0，修改仅限计划内六个文档。返工处置：round-01 报告两处证据链接已在 reject 封存前修正并记录摘要，round-01 保持不变，本轮证据为重新执行所得。风险：低，仅文档表述与实际流程偏差风险；已用 check_project 验证链接与引用。未覆盖：不改数据库与运行服务，不连接数据库；未提交、推送或开始后续任务。

## 用户复验
在 quietseat 根目录确认分支为 chore/m0.1-project-baseline，运行 python scripts/task.py status/audit/summary 与本目录 logs 核对自动结果；阅读六个文档差异确认 develop 基线、归档状态与 Harness 衔接表述准确；按需运行 python scripts/check_project.py、项目 .venv 的 pytest 与前端构建复验。请确认是否验收 M0.1；未验收前不执行提交、推送或归档。
