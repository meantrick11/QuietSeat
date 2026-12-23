# 本轮验收（round-01 新基线复验）

## 环境与变更
分支 test/m0.3-frontend-revalidation，基线 develop 6088be2。使用项目内既有 .venv 与 frontend/node_modules（Vue 3.5.43、Vite 7.3.6、typescript 5.9.3、vue-tsc 3.3.11），未安装或升级依赖。源码、依赖、check_project.py 与旧证据均未修改：git diff --name-only 3148cc9 HEAD -- frontend/ scripts/check_project.py 为空，3148cc9 为当前 HEAD 祖先。改动范围仅本项任务材料与 round-01 证据。旧候选 49626cc 及其封存材料仅作只读对照，未修改。

## 实测结果
regression 由 Harness 采集：工程检查输出“OK: 157 files, 10 stages, 20 cases, local links and SQL includes”；项目 .venv pytest 为 1 passed in 0.65s；vue-tsc --noEmit 通过；vite build 为 v7.3.6、11 modules、built in 345ms；全部 exit=0，见 logs/regression.txt。static 在本报告与 review.md 定稿后采集，用于最终全项目静态检查，覆盖修正后的 M0.4 报告链接，见 logs/static.txt 与 results.json。核对确认：App.vue 以相对路径 /api/health 请求并校验 service 与 status，展示已连接、连接失败三态提示；vite.config.ts 开发 127.0.0.1:5173 与预览 127.0.0.1:4173 均 strictPort，/api 代理到 127.0.0.1:8000；tsconfig.json 启用 strict、isolatedModules、noEmit 并包含 src 与 vite.config.ts；check_project.py 只读检查必需文件、UTF-8 与 LF、JSON、文档本地链接、阶段与用例及 SQL 初始化引用。

## UI 联调
本轮未重跑浏览器 UI 联调。理由：与 3148cc9 相比 frontend/ 无差异，前端源码、代理与构建配置未变化；M0.4 已归档的 [round-02 报告](../../../../archive/M0.4/evidence/round-02/report.md) 已包含真实浏览器 A01 的已连接、断开、恢复三态截图（connected.png、disconnected.png、recovered.png）与脱敏请求记录（interaction.txt、browser-*.txt）。修复说明：旧提交 49626cc 的归档报告使用 5 级 .. 导致目标解析为不存在的 docs/archive/M0.4/...；本报告改用 4 级 ..，在活动与归档两种路径下均指向同一份已跟踪的 M0.4 round-02 报告。

## 回归与风险
工程检查、后端 pytest、前端类型检查与生产构建复跑全部通过，无已跟踪源码差异。风险：UI 结论依赖 M0.4 已归档证据，本轮未重新执行浏览器交互；check_project.py 不验证 SQL 执行语义或运行时页面行为。未覆盖范围：未连接数据库、未启动 API 或 Vite 服务、未运行 api/ui/e2e/integration/db。

## 用户复验
在仓库根目录执行 npm --prefix frontend run build，预期 vue-tsc --noEmit 与 vite build 成功；执行 python scripts/check_project.py，预期 OK 且覆盖 report.md 内新链接。可查看本轮 logs/regression.txt、logs/static.txt、results.json，并对照 M0.4 round-02 三态截图。
