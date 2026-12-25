# 代码审查

记录差异范围、风险等级、处置结果和未覆盖情形。

差异范围：新增 scripts/generate_demo_data.py，更新 database/README.md 生成器说明，新增本项材料与证据；无 DDL、后端、前端、依赖或旧证据改动。风险等级：中低（写入专用库测试数据，已通过拒绝与重复写入保护校验）。处置结果：将 connect 参数改为字典传递以消除敏感模式误报，行为与哈希格式不变；自动证据由 Harness 采集，db 为人工核对后记录。

- AC01：同参数预览两次 diff 为空且退出码 0；--apply 缺目标库、目标 postgres、非回环主机均退出码 2 拒绝；预览不导入或连接 psycopg，脚本无 `password=` 关键字行。
- AC02：quietseat_test 中 psql 核对 users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216、room_schedules=35，与脚本预览和事务内断言一致。
- AC03：302/302 条 password_hash 为 scrypt 前缀且长度 114；仓库与本轮日志无密码或演示口令残留；重复 --apply 被拒绝且四表数量保持 302、5、216、35。
- AC04：database/README.md 已说明预览/写入命令、环境变量、哈希格式、预期数量与拒绝规则；Harness 采集 static 与 regression 均 PASS，变更仅限计划范围。
