# 本轮验收

## 环境与变更
使用项目内既有 frontend/node_modules（Vue 3.5.43、Vite 7.3.6、typescript 5.9.3、vue-tsc 3.3.11）与 .venv，未安装或升级依赖。源码无变更：git diff 3148cc9 HEAD -- frontend/ 为空，3148cc9 是当前 HEAD 的祖先，前端页面、Vite 配置、TypeScript 配置与 check_project.py 均保持 M0.4 验收时状态。未启动服务、未连接或写入数据库。

## 实测结果
static 由 Harness 采集 python scripts/check_project.py，输出“OK: 143 files, 10 stages, 20 cases, local links and SQL includes”，exit=0。regression 依次执行工程检查（144 files）、项目 .venv pytest（1 passed in 0.53s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 655ms），全部 exit=0。局部实测中 npm --prefix frontend run build 已包含 typecheck 步骤并通过。源码核对确认：App.vue 以相对路径 /api/health 请求并校验服务与状态；vite.config.ts 开发与预览仅监听 127.0.0.1 且 strictPort，/api 代理到 127.0.0.1:8000；tsconfig.json 启用 strict 与 noEmit；check_project.py 只读检查文件、编码换行、JSON、本地断链、阶段用例与 SQL 引用。

## UI 联调
本轮未重跑 UI 联调。理由：与 3148cc9 相比 frontend/ 无差异，前端源码、Vite 代理与构建配置均未变化，M0.4 已归档的 [round-02 报告](../../../../../archive/M0.4/evidence/round-02/report.md) 已包含真实浏览器 A01 已连接、断开、恢复三态截图（connected.png、disconnected.png、recovered.png）与脱敏请求记录（interaction.txt、browser-*.txt）；本轮仅复验类型检查、生产构建与静态检查，未新增独立服务或浏览器操作。

## 回归与风险
工程检查、后端 pytest、前端类型检查与生产构建复跑全部通过，无已跟踪源码差异。风险：check_project.py 仅覆盖文件存在性与文本、链接、阶段与用例及 SQL 引用检查，不验证 SQL 执行语义或运行时页面行为；UI 结论依赖 M0.4 已归档证据，本轮未重新执行浏览器交互。未覆盖范围：未运行数据库、未启动 API 或 Vite 服务、未做浏览器联调。

## 用户复验
在根目录执行 npm --prefix frontend run build，预期 vue-tsc --noEmit 与 vite build 成功；执行 python scripts/check_project.py，预期 OK。可查看本轮 logs/static.txt、logs/regression.txt 与 results.json，并对照 M0.4 round-02 三态截图。
