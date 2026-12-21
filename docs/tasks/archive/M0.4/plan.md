# M0.4 · 隔离环境安装、构建与真实联调

## 目标与排除项
按 README 在项目目录内准备隔离 Python 与 npm 环境，生成 frontend/package-lock.json，验证后端 pytest、前端类型检查与生产构建，并用 ego-browser 真实浏览器打开 http://127.0.0.1:5173 完成 A01：页面经 Vite 代理 /api/health 显示“API 已连接，尚未检查数据库。”，仅停止本次启动的 API 后点击“重新检测”显示连接失败，恢复 API 后再次检测恢复已连接，保存成功与断开两种状态截图及脱敏请求记录。排除项：不写数据库、不连接数据库、不修改 backend/ 与 frontend/ 源码及依赖清单、不提交或推送、不推进 M0.1～M0.3 或 M1、不全局安装、不清空浏览器全局数据、不访问项目真实远端。若安装或联调发现应用缺陷，立即停下报告并申请范围变更。

## 基线与依赖
分支 chore/m0.4-local-setup，从已验收并归档的 G02 提交 b712d8fac308fef9ee6f9e650916ebf8d3ce0496（origin/feat/g02-task-lifecycle）创建，依赖 G02 已归档。使用本机 Python 3.13、Node.js 24、npm、Git 与全局技能 writing-plans、ego-browser。当前无 .venv、frontend/node_modules 与 frontend/package-lock.json。按执行手册：计划前使用 writing-plans；真实浏览器交互使用 ego-browser，先读全局 ego-browser SKILL.md 并运行 ego-browser skill 完整读完指南；故障用 systematic-debugging；交付前用 code-review。技能仅作指南，不自行授权安装、提交或分派。

## 文件与权限
仅允许：运行 python scripts/bootstrap.py 预览后执行 --install，在项目内创建 .venv/、frontend/node_modules/、frontend/package-lock.json 及 .cache/pip、.cache/npm、.cache/tmp 缓存；启动仅监听 127.0.0.1 的 API（8000）与 Vite（5173）进程，并在结束后关闭本次启动的进程；使用 ego-browser 独立标签页操作、截图并记录脱敏请求与状态码；写 docs/tasks/active/M0.4/ 下的 execution.md、review.md 与 evidence/round-NN 证据。禁止全局或用户级安装、修改系统 PATH 或全局配置、修改 backend/ 与 frontend/ 源码、修改依赖清单（需先申请变更并获批）、写库、监听非回环地址、提交、推送、清理他人进程或浏览器数据。安装与启动回环测试服务须在计划批准后执行。

## 顺序步骤
1. 运行 python scripts/bootstrap.py 预览安装命令，获准后执行 python scripts/bootstrap.py --install；确认 .venv/、frontend/node_modules/ 与 frontend/package-lock.json 生成，记录 Python、pip、Node、npm 版本及 pip list、npm ls --depth=0 实际输出。
2. 在 backend/ 运行 ..\.venv\Scripts\python.exe -m pytest -q，确认 test_health 断言 /api/health 返回 200 与完整响应体，记录真实输出。
3. 在根目录运行 npm.cmd --cache .cache/npm --prefix frontend run build，确认 vue-tsc 类型检查与 vite build 成功，记录构建日志与产物目录。
4. 启动 API：.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000，以及前端：npm.cmd --cache .cache/npm --prefix frontend run dev；记录本次启动的进程、端口与仅监听回环地址的核对结果。
5. 读取全局 ego-browser SKILL.md 并运行 ego-browser skill 完整读到结束标识，在独立标签页打开 http://127.0.0.1:5173，确认页面 200 且状态文本为“API 已连接，尚未检查数据库。”，保存成功态截图与脱敏页面信息。
6. 仅停止本次启动的 API 进程、保留 Vite，点击“重新检测”，确认状态文本变为“连接失败，请检查本机 8000 端口的预约服务。”，保存断开态截图与 /api/health 请求失败的方法、状态码或代理错误记录。
7. 重新启动 API，再次点击“重新检测”，确认恢复“API 已连接，尚未检查数据库。”并保存恢复态截图；记录请求方法、状态码、控制台与网络异常，最后关闭本次启动的前端与后端进程并核对端口释放。
8. 运行 python scripts/check_project.py、git diff --check 与 git status --short --branch，核对未跟踪文件、.gitignore 与无残留进程，运行 testing 创建 evidence/round-01 并填写 report.md 与 results.json，执行技术验证与审查，停在待用户验收。

## 验收矩阵
必要项为 static、unit、integration、api、build、ui、e2e、regression，全部在本任务证据轮次中逐项给出实际结果与证据文件，证据放入 docs/tasks/active/M0.4/evidence/round-01/，日志使用 .txt。static 对应 python scripts/check_project.py 与 git diff --check；unit 对应 backend 下隔离 .venv pytest；integration 对应隔离安装后 .venv、node_modules、package-lock.json 核验及 Vite 代理到 FastAPI 的 /api/health 联调；api 对应 /api/health 请求方法、状态码与响应体；build 对应 npm run build 的类型检查与生产构建；ui 对应真实 ego-browser 成功态与断开态 PNG/JPEG 截图；e2e 对应浏览器成功、断开、恢复的完整点击交互与脱敏请求；regression 对应构建、pytest 与工程检查复跑通过。本任务不涉及数据库，无 db 相关项；不涉及权限与预约页面，其余阶段用例不适用。

## 停止条件
任一必要项失败或环境缺失（无法访问 PyPI/npm 源、端口被占用、ego-browser 不可用等）时保留现场并 block 报告，不跳过、不伪造、不以构建成功或直接调 API 代替真实浏览器交互。安装范围、依赖清单或应用代码需要变更时先停下申请重新确认。计划批准后按顺序逐步实施；技术验证通过后运行 verify、review 并停在 ACCEPTANCE 等待用户验收，未获用户验收前不得 commit、push、archive 或开始 M0.1 及后续任务。用户驳回时按 reject/retry 在原分支返工。
