# 本轮验收

## 环境与变更
分支 feat/m2.1-demo-generator，基线 develop 3d0a755。使用项目 .venv（Python 3.13、psycopg 3.3.5）与本机 PostgreSQL 18.4（quietseat_test）。新增 scripts/generate_demo_data.py 并更新 database/README.md；未修改 DDL、后端、前端、依赖或旧证据。凭据与演示口令仅在命令环境变量中临时传入，不落盘、不打印，仓库与本轮日志扫描残留为 0。

## 实测结果
db 为人工类证据，脱敏原始日志经 Harness collect 导入，见 logs/db.txt。固定种子 20261225 与基准日期 2026-12-25 的预览两次输出完全一致且退出码 0；--apply 缺 --database、目标为 postgres、主机为 10.0.0.1 时分别退出码 2 拒绝。写入 quietseat_test 退出码 0，psql 核对 users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216、room_schedules=35；密码哈希 302/302 符合 scrypt 前缀与长度 114 的格式，无明文；再次执行 --apply 因 users 已有 302 行被拒绝（退出码 2），数量保持 302、5、216、35。static 由 Harness 采集，check_project.py 输出“OK: 208 files, 10 stages, 20 cases, local links and SQL includes”，见 logs/static.txt。regression 执行工程检查（209 files）、项目 .venv pytest（1 passed in 0.59s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 314ms），全部 exit=0，见 logs/regression.txt。

## UI 联调
本任务为演示数据生成脚本与数据库种子数据，不涉及页面或 API 交互，未启动服务与浏览器联调。

## 回归与风险
基础数据已按 M2.1 写入 quietseat_test 并保留，供 M2.2 继续生成历史预约；生成器仅接受 quietseat_test 回环连接，重复写入与越界目标均拒绝。风险：本轮未生成预约、违约、闭馆与审计数据，A05 的 5 种预约状态与冲突检查由 M2.2、M2.3 完成；演示口令由运行方通过环境变量提供，未写入仓库，后续需使用同一约定验证登录；scrypt 参数 N=16384、r=8、p=1 在 M3.2 认证实现中须保持一致。未覆盖范围：未测试 API、认证与统计。

## 用户复验
在仓库根目录执行 .\.venv\Scripts\python.exe scripts\generate_demo_data.py --seed 20261225 --base-date 2026-12-25 可复现相同预览输出；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json 与 external.json，数据库当前包含 5 房、216 座、35 条开放计划、302 账号。
