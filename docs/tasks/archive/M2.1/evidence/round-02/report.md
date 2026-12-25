# 本轮验收

## 环境与变更
分支 feat/m2.1-demo-generator，基线 develop 3d0a755。使用项目 .venv（Python 3.13、psycopg 3.3.5）与本机 PostgreSQL 18.4（quietseat_test）。新增 scripts/generate_demo_data.py 并更新 database/README.md；本轮为修正 connect 参数写法以消除敏感模式误报后的复测，功能与数据口径未变。未修改 DDL、后端、前端、依赖或旧证据；凭据与演示口令仅通过临时环境变量传入，仓库与本轮日志无残留。

## 实测结果
db 为人工类证据，脱敏原始日志经 Harness collect 导入，见 logs/db.txt。固定种子 20261225 与基准日期 2026-12-25 的预览两次输出完全一致且退出码 0；--apply 缺 --database、目标为 postgres、主机为 10.0.0.1 均退出码 2 拒绝。quietseat_test 中种子数据为 5 间房、216 座、35 条周开放计划、302 账号，psql 核对 users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216、room_schedules=35；302/302 条 password_hash 为 scrypt 前缀且长度 114 的格式；再次 --apply 被拒绝（users 已有 302 行，退出码 2），四表数量保持 302、5、216、35。static 由 Harness 采集，check_project.py 输出“OK: 212 files, 10 stages, 20 cases, local links and SQL includes”，见 logs/static.txt。regression 执行工程检查（213 files）、项目 .venv pytest（1 passed in 0.74s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 401ms），全部 exit=0，见 logs/regression.txt。

## UI 联调
本任务为演示数据生成脚本与数据库种子数据，不涉及页面或 API 交互，未启动服务与浏览器联调。

## 回归与风险
quietseat_test 保留 M2.1 基础数据供 M2.2 生成历史预约；生成器仅允许 quietseat_test 回环连接，越界目标与重复写入均拒绝。风险：本轮未生成预约、违约、闭馆与审计数据，A05 的 5 种状态与冲突检查由 M2.2、M2.3 完成；演示口令由运行方通过环境变量提供，未写入仓库；scrypt 参数 N=16384、r=8、p=1 后续认证实现需保持一致。未覆盖范围：未测试 API、认证与统计。

## 用户复验
在仓库根目录执行 .\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 可复现预览输出；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json 与 external.json，数据库当前包含 5 房、216 座、35 条开放计划、302 账号。
