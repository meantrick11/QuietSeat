# 本轮验收（round-02 返工复测）

## 环境与变更
Windows（10.0.22635），分支 chore/m0.4-local-setup，基线 b712d8f。使用本机 Python 3.13.5、pip 25.1.1、Node v24.22.1、npm 11.19.1。项目内已通过 scripts/bootstrap.py --install 创建 .venv/、frontend/node_modules/ 与 frontend/package-lock.json（48452 字节，45 个 npm 包）。本轮为独立复核驳回后的全量返工复测：未修改业务源码、依赖清单或 Harness 脚本；round-01 已在 reject 时封存；本文件所在目录为 round-02。

## 实测结果
按计划的 8 个必要项，结果均为 PASS：
- static：python scripts/check_project.py 输出 OK: 69 files, 10 stages, 20 cases，git diff --check 退出码 0，见 [static.txt](static.txt)。
- unit：backend 下隔离 .venv 执行 pytest -v，1 passed in 0.30s，test_health_without_database 断言 /api/health 返回 200 与完整响应体，见 [pytest.txt](pytest.txt)。
- integration：.venv 中 pip check 输出 No broken requirements found.，npm ls --depth=0 显示 5 个直接依赖与 package.json 一致，package-lock.json 存在且 48452 字节，见 [env.txt](env.txt)。
- api：经 Vite 代理的 GET /api/health 正常返回 200 与 {"service":"quietseat","status":"ok"}，断开时返回 500 且 Vite 记录 ECONNREFUSED，重启后恢复 200，见 [server.txt](server.txt) 与 [interaction.txt](interaction.txt)。
- build：npm run build 完成 vue-tsc --noEmit 与 vite build，11 modules transformed，产物 index.html、index-B7eoswK-.css、index-D9OAls27.js，见 [build.txt](build.txt)。
- ui：ego-browser 真实页面三态截图 [connected.png](connected.png)、[disconnected.png](disconnected.png)、[recovered.png](recovered.png)。
- e2e：真实浏览器完整交互（已连接→停 API→点击重新检测失败→重启 API→再次点击恢复）记录在 [interaction.txt](interaction.txt)，原始输出见 [browser-connected.txt](browser-connected.txt)、[browser-disconnected.txt](browser-disconnected.txt)、[browser-recovered.txt](browser-recovered.txt)。
- regression：复跑 check_project、pytest、构建与 git diff --check 全部退出码 0，无回环监听残留，见 [regression.txt](regression.txt)。

## UI 联调
先读取全局 ego-browser SKILL.md 并运行 ego-browser skill 至结束标识（v2.2.1）。本轮启动进程：API pid 8280（127.0.0.1:8000），Vite pid 35192（127.0.0.1:5173），netstat 确认仅回环监听。ego-browser 任务空间 quietseat m04 round02（id 5），页面 p1 打开 http://127.0.0.1:5173，标题“静隅 QuietSeat · 开发环境”，初始状态文本“API 已连接，尚未检查数据库。”，浏览器内 GET /api/health 为 200。仅停止 API 后保留 Vite，点击“重新检测”，状态文本变为“连接失败，请检查本机 8000 端口的预约服务。”，浏览器内 GET /api/health 返回 500，Vite 日志记录 http proxy error: /api/health 与 connect ECONNREFUSED 127.0.0.1:8000。重新启动 API（pid 31068）后再次点击“重新检测”，状态恢复“API 已连接，尚未检查数据库。”，GET /api/health 返回 200 与约定 JSON，Uvicorn 日志记录 200 OK。失败态的控制台错误来自页面按设计的 console.error，未出现未处理异常或 500 白屏。结束后调用 task.finish 释放任务空间并停止本次启动的 API 与 Vite，netstat 确认 8000、5173 均无监听。未保存 Cookie、令牌、密码或无关个人内容，未清空全局浏览器数据。

## 回归与风险
回归：pytest 1 passed、类型检查与构建通过、check_project 69 files OK、git diff --check 退出码 0。返工处置：round-01 的 3 个 browser-*.txt 尾部多余空行已在封存前删除，env.txt 第 21 行用户名与 UID 已替换为占位符，改前/改后 SHA-256 与两轮执行 PID 说明记录在 execution.md；round-02 全部文本证据按 UTF-8 无 BOM、LF、单尾换行、路径脱敏生成，并通过新增文件的 Git 空白自检。风险与说明：npm install 提示 esbuild@0.28.2 的 postinstall 未列入 allowScripts，但构建与预览均成功；ego-browser 提示新版本可用（当前 0.6.4.33），未执行升级，需用户另行批准；docs/tasks/active/M0.4/ 与 frontend/package-lock.json 处于未跟踪状态，待用户验收后按规范提交与推送；数据库未连接，无 db 项；M0.1～M0.3 仍待用户逐项核验。

## 用户复验
在 quietseat 根目录核对 git status --short --branch 应为 chore/m0.4-local-setup 且无已暂存改动；运行 .venv\Scripts\python.exe -m pip check、npm.cmd --cache .cache/npm --prefix frontend ls --depth=0、backend 下 ..\.venv\Scripts\python.exe -m pytest -q、npm.cmd --cache .cache/npm --prefix frontend run build、python scripts/check_project.py，预期全部通过；对全部未跟踪文件运行 git diff --no-index --check /dev/null <file> 应无空白错误；查看本目录三张截图与 interaction.txt。按 README 启动 API 与前端后访问 http://127.0.0.1:5173 可复现已连接、断开、恢复三态。未获确认前不执行 commit、push、archive 或开始 M0.1 及后续任务。
