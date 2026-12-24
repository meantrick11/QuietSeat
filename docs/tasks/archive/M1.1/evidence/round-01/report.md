# 本轮验收

## 环境与变更
分支 feat/m1.1-schema-design，基线 develop 6217bc9。仅修改文档与 SQL 脚本，未连接数据库、未写库、未安装依赖、未启动服务。改动文件：database/01_schema.sql 增加 CHECK (check_out_time IS NULL OR check_out_time >= start_time)；database/check.sql 增加 btree_gist 扩展、9 张表、两条命名排斥约束与缺失对象只读核验；database/README.md 更新结构说明、check.sql 预期输出与待数据库验证假设；从 quietseat-m0-review 原样同步 README.md、docs/evidence/README.md、docs/milestones/README.md、docs/milestones/M0.md 与路线图说明，5 个文件 SHA-256 与来源逐一一致。其余 9 张表结构、两条 GiST 排斥约束与 init.sql 加载顺序复用未改。

## 实测结果
static 由 Harness 采集，python scripts/check_project.py 输出“OK: 167 files, 10 stages, 20 cases, local links and SQL includes”，exit=0，见 logs/static.txt。regression 依次执行工程检查（168 files）、项目 .venv pytest（1 passed in 0.77s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 355ms），全部 exit=0，见 logs/regression.txt。人工复核确认 R02 对齐、30 分钟至 4 小时时长与跨日 CHECK、R04 两条部分 GiST 排斥约束（BOOKED、CHECKED_IN，左闭右开）均存在；新增约束使 COMPLETED 的 check_out_time 不早于 start_time，符合 R08。check.sql 保持只读，期望输出扩展 1 行、9 表、2 条约束且缺失项 0 行。

## UI 联调
本任务不涉及页面、API 代理或浏览器交互，未启动服务与浏览器联调；M0 已验收的前端基线不受影响。

## 回归与风险
工程检查、后端 pytest、前端类型检查与生产构建回归通过，git diff --check 无空白问题。风险：本轮未执行 PostgreSQL，DDL 语法、btree_gist 可用性、init.sql 事务加载、check.sql 实际输出与 A02～A04 的约束行为均仅为静态推断，已在 database/README.md 列为待 M1.2、M1.3 实测假设；R03、R05、R08、R10 等跨行或触发规则仍由后续事务与触发器处理。未覆盖范围：未连接数据库、未执行 SQL。

## 用户复验
核对 git diff 中 database/01_schema.sql、check.sql、README.md 及同步的 M0 文档；运行 python scripts/check_project.py 预期 OK；查看本轮 logs/static.txt、logs/regression.txt 与 results.json。数据库相关验证待 M1.2 获得独立空库写入授权后执行。
