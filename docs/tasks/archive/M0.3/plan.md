# M0.3 · 前端工程基线核验

## 目标与排除项
核验已有前端工程基线与静态检查满足 M0.3：frontend/src/App.vue 经相对路径 /api/health 校验响应并展示连接状态与重试；Vite 开发与预览服务仅监听回环地址且将 /api 代理到 127.0.0.1:8000；TypeScript 与 Vue 工程配置支持下类型检查与生产构建；scripts/check_project.py 提供只读静态检查；完成类型检查、生产构建与必要回归。已有实现经初步核对符合要求，计划不修改源码。与 M0.4 的关系：M0.4 已验收隔离环境安装、构建与真实浏览器 A01 三态联调，本任务不重复浏览器联调，仅在源码不变前提下核验配置、静态检查能力与构建回归。排除项：不修改源码与依赖清单、不安装或升级依赖、不安装 Git Hooks、不启动前后端服务、不写库、不修改 Harness、不进入 M1、不自行验收、提交、推送或合并。发现缺陷时停下并在计划中明确最小修复范围后再申请批准。

## 基线与依赖
分支 test/m0.3-frontend-baseline，从与 origin/develop 一致的 develop 提交 6292ba15 经 task.py create 创建，依赖 G02、M0.1、M0.2 已归档。继承项目 AGENTS.md、执行手册与 Git 规范，使用项目内 .venv 与既有 frontend/node_modules。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；本次不涉及真实浏览器交互。

## 文件与权限
仅读取 frontend/、scripts/check_project.py 与相关文档，仅写入 docs/tasks/active/M0.3/ 下本项材料与 evidence/round-NN 证据；允许运行既有类型检查、构建与静态检查产生本地缓存和 dist 产物。禁止修改源码、Harness、task.json 与依赖清单，禁止写库、直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 frontend/src/App.vue、main.ts、index.html 与 vite.config.ts：相对路径 /api/health、服务与状态校验、状态提示与重新检测按钮；开发与预览仅监听 127.0.0.1、strictPort、/api 代理指向 127.0.0.1:8000；记录是否需要修改。
2. 核对 frontend/tsconfig.json、package.json 与 scripts/check_project.py：strict、noEmit、类型检查与构建脚本；静态检查覆盖必需文件、UTF-8 与 LF、JSON 解析、文档本地断链、阶段与用例数量、SQL 初始化引用且只读不连库；记录是否需要修改。
3. 局部实测：在根目录执行前端类型检查与生产构建和 python scripts/check_project.py，复查 git status --short --branch、git diff --check、git diff，确认无计划外改动。

## 验收矩阵
必测项为 static、regression，均由 Harness run 采集本轮结果与日志。static 对应 python scripts/check_project.py：核验必需文件存在、文本 UTF-8 无 BOM 与 LF、JSON 可解析、文档本地链接、10 阶段与 20 用例、SQL 初始化引用顺序，不验证 SQL 执行语义。regression 对应固定命令：工程检查、项目 .venv 后端 pytest、vue-tsc --noEmit 类型检查、Vite 生产构建，用于验证 tsconfig、Vue 工程配置、构建产物生成与后端健康检查回归。真实浏览器联调本次不需要：M0.4 已归档的 round-02 已含真实浏览器 A01 三态截图与脱敏请求记录，本任务不改动前端源码、Vite 代理与构建配置，重复启动服务与浏览器不能提供新增覆盖；若核对发现配置或页面缺陷，则停下申请范围变更并在修复后重新评估。不连接数据库，db 不适用；ui、e2e、api、build、integration 不作为独立必测项，构建与后端回归已包含在 regression 中。全部必测项须为 PASS 且证据为本轮真实非空文件。

## 停止条件
实施步骤完成后按生命周期进入 testing、run、preflight、verify、review，这些属于测试与交付环节而非实施步骤。任一必测项失败、隔离环境缺失、计划外文件需要变更或发现配置与源码缺陷时保留现场并 fail 或 block，不跳过、不放宽断言、不手填结果、不临时改代码。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M1 或其他任务。
