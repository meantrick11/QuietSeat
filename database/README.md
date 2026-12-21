# 数据库实施说明

当前提供首版 DDL，尚未在 PostgreSQL 执行。仅在明确授权的独立空库中使用。保留原课程库，禁止用清库脚本代替初始化。需要 PostgreSQL 提供 btree_gist，扩展不可用时停止并报告，不自动提权。

## 首次建库验收

先确认已创建本机空库 quietseat_test、当前用户和目标 schema。以下命令从项目根目录执行，使用本机已有的 PostgreSQL 认证方式。

```powershell
psql -X -h 127.0.0.1 -d quietseat_test -c "SELECT current_database(), current_user, current_schema();"
psql -X -h 127.0.0.1 -d quietseat_test -c "\dt"
```

确认目标和写入授权后，单独执行初始化。init.sql 使用 psql 相对路径引入文件，任一错误会中止，未提交的事务回滚。脚本仅执行一次，不会自动删除旧表。

```powershell
psql -X -h 127.0.0.1 -d quietseat_test -f database/init.sql
psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/check.sql
```

核对 9 张表和 exclude_seat_time_overlap、exclude_user_time_overlap 两条约束。check.sql 仅展示元数据，仍需执行计划中的行为测试。

## 关系与职责

| 表 | 标识与关系 | 维护原则 |
|---|---|---|
| users | username 唯一 | 学生与管理员共表，停用保留历史 |
| sessions | token_hash 唯一，引用用户 | 只存令牌摘要 |
| study_rooms | 建筑、楼层、名称联合唯一 | 布局配置仅保存门窗等装饰几何 |
| seats | 房间内座号、坐标分别唯一 | 只保存设施及维护状态 |
| room_schedules | 房间与 ISO 星期为联合主键 | 每日一个开放区间 |
| room_closures | 多个区间引用同一房间 | 临时闭馆优先于周计划 |
| reservations | 引用用户和座位 | 保留计划时间与实际到离场时间 |
| violations | reservation_id 唯一 | 通过预约关联学生，避免重复存学号 |
| audit_logs | operator_id 可空 | 系统任务允许空操作人，只记录脱敏字段 |

容量由座位统计得到，所属房间经座位关联，预约状态按指定时段计算。存在历史预约的座位禁止跨房间移动。完整字段与约束见 [建表脚本](01_schema.sql) 和 [冲突约束](02_constraints.sql)。

## 后续脚本

按依赖顺序追加 03_indexes.sql、04_views.sql、05_functions.sql、06_triggers.sql，实际创建后才纳入 init.sql。视图如需调用函数，先调整加载顺序。演示数据和性能数据独立加载，禁止在初始化时自动导入。
