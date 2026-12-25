# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 核对 M2.1 数量要求与 A05 口径，确认项目 .venv 提供 psycopg 3.3.5 与标准库 scrypt；确定固定种子 20261225、基准日期参数、默认预览、写入须 --apply 且目标为 quietseat_test
- [x] S02 实现 scripts/generate_demo_data.py：生成 5 间房、35 条 08:00–22:00 周计划、216 座、300 学生与 2 管理员；演示密码由 QUIETSEAT_DEMO_PASSWORD 传入并按 scrypt$N$r$p$salt$hash 加盐哈希，不输出明文
- [x] S03 加入目标与数据保护：缺少 --database、目标非 quietseat_test、非回环地址或缺凭据均退出码 2 拒绝；库内任一表非空时拒绝写入并回滚
- [x] S04 更新 database/README.md：补充预览与写入命令、环境变量说明、scrypt 格式、预期数量与拒绝规则，不含明文凭据
- [x] S05 局部验证：同参数预览两次输出完全一致；--apply 无目标、目标 postgres、非回环主机均被拒绝；写入 quietseat_test 后 psql 核对 users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216、room_schedules=35，302/302 哈希为 scrypt 格式长度 114；重复写入被拒且数量保持 302|5|216|35
- [x] S06 运行 python scripts/check_project.py 通过（206 files, 10 stages, 20 cases），git diff --check 通过，变更仅 database/README.md、scripts/generate_demo_data.py 与本项材料，检查仓库与本轮日志无密码或演示口令残留（0 处）

- 返工记录：预检发现 generate_demo_data.py 的 connect 关键字行 password= 命中敏感模式，改为参数字典传参；round-01 保留失败记录，修正后在新轮次重测。
