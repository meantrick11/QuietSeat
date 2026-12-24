# 本轮验收

## 环境与变更
分支 feat/m1.2-db-init-a02，基线 develop 4e7ce76。使用本机 psql 18.4 与 PostgreSQL 18.4（127.0.0.1:5432，postgres 用户），按授权在专用空库 quietseat_test 中执行建库、database/init.sql 与只读 database/check.sql；不连接或修改其他数据库。凭据仅通过临时环境变量传入，脱敏日志与仓库无凭据残留。仓库无源码、脚本或配置修改，仅新增 docs/tasks/active/M1.2/ 本项材料与证据；专用库保留供 M1.3 使用，未清库。

## 实测结果
db 为人工类证据，由本轮原始日志经 Harness collect 导入，见 logs/db.txt。A02 结果：quietseat_test 原不存在，创建后为 public schema、0 张表；init.sql 以 ON_ERROR_STOP=1 执行输出 9 个 CREATE TABLE、CREATE EXTENSION、2 个 ALTER TABLE 与 COMMIT，退出码 0；check.sql 输出 btree_gist 1.8 共 1 行、9 张表（audit_logs、reservations、room_closures、room_schedules、seats、sessions、study_rooms、users、violations）、missing_table 0 行、exclude_seat_time_overlap 与 exclude_user_time_overlap 两条命名排斥约束、missing_constraint 0 行，退出码 0。static 由 Harness 采集，check_project.py 输出“OK: 176 files, 10 stages, 20 cases, local links and SQL includes”，见 logs/static.txt。regression 执行工程检查（177 files）、项目 .venv pytest（1 passed in 0.93s）、vue-tsc --noEmit 与 vite build（v7.3.6，11 modules，built in 499ms），全部 exit=0，见 logs/regression.txt。

## UI 联调
本任务不涉及页面、API 或浏览器交互，未启动服务与浏览器联调。

## 回归与风险
A02 已实测通过；工程检查、后端 pytest、前端类型检查与生产构建回归通过。风险：本轮只验证初始化与对象元数据，未验证 R02/R04 约束的拒绝与放行行为、A03/A04 业务场景，留给 M1.3 在可回滚事务中实测；quietseat_test 已含 9 张表与扩展，后续写入须仅在授权专用库执行。未覆盖范围：未测 A03、A04 与业务接口，未连接其他数据库。

## 用户复验
在仓库根目录执行 psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -U postgres -d quietseat_test -f database/check.sql，预期扩展 1 行、9 表、2 条排斥约束、缺失项 0 行；查看本轮 logs/db.txt、logs/static.txt、logs/regression.txt、results.json 与 external.json。
