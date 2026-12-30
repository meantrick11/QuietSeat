# 代码审查

## 范围与结论
- 本轮为限定返工最终轮次（round-03；round-01 保留，round-02 因测试文件末尾空行修正触发源码哈希变化按 Harness 记为失败轮次并保留材料），沿用分支与基线，不扩大业务范围：修复 `services/admin.py` 日期查询上界溢出与坐标 integer 范围；`api/admin.py` 管理写请求模型改为严格类型并限制带偏移 ISO 8601 字符串；增强 `test_admin_concurrency.py` 目标锁等待 PID/阻塞关系证据并新增无关锁等待反例；补充 `test_admin.py` 日期边界与严格类型正反测试；同步 `docs/design.md`。未修改前端、DDL/触发器、Harness、Git Hooks、依赖、旧版封存证据或学生接口契约。
- 风险与处置：日期边界不加全局 `except Exception`，仅显式判定无法构造上界并返回 422 `VALIDATION_ERROR`；严格模型与服务层双重校验坐标/楼层/设施/时间；并发证据通过 `pg_stat_activity` 与 `pg_blocking_pids()` 证明目标等待/持锁 backend PID 关系，仅对实际发生锁等待的测试要求该关系，未对无等待测试虚构数据。原有 105 项后端测试全部保留，新增 3 项后为 108 项，前端 101 项保留不变。
- 遗留风险：房间/座位无版本列，expected 只比较锁内当前值；跨表互斥依赖写入口遵守锁序；既有学生创建请求入口取时语义未改；9999-12-31 因次日上界不可表示按批准要求返回 422；审计触发器/管理界面/统计属于后续任务。

## 逐项人工复核
- AC01：复核 `logs/admin-api.txt` 与 round-01 保留断言：匿名/过期/停用 401、学生/受限学生 403、伪造 operator_id/role 与未知字段 422、同源 Origin 防护、鉴权先于对象存在性、敏感字段不泄露；新增严格类型不改变鉴权顺序与字段白名单，越权与非法输入均无数据库残余。
- AC02：复核 `logs/admin-api.txt`：嵌套创建固定 DISABLED/真实坐标/7 天计划、重复位置与整笔回滚、停用房间可配置、expected STALE_WRITE；新增严格测试覆盖 `position_x=true`/2147483648、position_y 上溢/负数、rotation 布尔/字符串、设施 1/"false"、floor 32768/-32769/true、weekday true/"1"、open_time 数字均 422 且无新建残余，合法边界 `2147483647` 与 `floor=-32768/32767` 成功；关闭时间/限制时间数字时间戳与无偏移均 422。
- AC03：复核 `logs/admin-api.txt` 与 round-01 保留证据：BOOKED/CHECKED_IN 座位维修/停用/房间停用冲突及 10 条明细上限、恢复语义、周计划未来同星期冲突与不同星期/其他房间/相邻边界、闭馆并集与重复起止、待签到取消后维修重试与已签到保护均保持通过；本轮未新增业务规则或放宽断言。
- AC04：复核 `logs/admin-db.txt` 23 条 CONCURRENCY 事件全部记录目标 waiter/blocker PID、`wait_event_type=Lock` 与包含 blocker 的 `blocking_pids`；独立连接与同步屏障下三类维护的学生先提交/维护先提交/维护回滚、两管理员 expected STALE_WRITE、相同闭馆 DUPLICATE_RESOURCE、不同合法闭馆均成功与各自数据库终局断言保持通过；无死锁挂起。
- AC05：复核 `logs/admin-api.txt` 与 `logs/admin-db.txt`：限制解除、仅 STUDENT 目标、未来时间与旧值 STALE_WRITE、并发限制/创建双向竞争、同一学生两管理员限制、解除保留违约与重复按用户过期不重限制保持通过；新增数字/无偏移 restricted_until 与 expected_updated_at 422 且用户行未变。
- AC06：复核预约筛选与稳定分页、取消截止边界 14:14:59 允许与 14:15:00 409 待结算、CHECKED_IN/COMPLETED/NO_SHOW 409、重复取消保留首次原因时间、超期不触发全库扫描、取消后乙重新抢座维修再次 409 与独立查询、等待跨截止/签到/终态重判与已取消幂等、签到竞态唯一合法转换；新增日期正常日/跨年/闰日/9999-12-30 成功与 `date=9999-12-31`、非法日期、闭馆 `to=9999-12-31` 等 422 `VALIDATION_ERROR` 无 500。
- AC07：复核管理写事务局部上下文提交/回滚不泄漏与 `audit_logs=0`；`pg_trigger` 仅既有三个触发器，未创建审计触发器、未修改 database/ 结构；本轮修改保持该边界。
- AC08：复核 `docs/design.md` 已同步严格 JSON 类型、坐标/楼层范围、带偏移 ISO 时间与日期边界 422 契约；README 与设计一致；改动仅限计划允许文件，无新依赖、锁文件变化、历史证据修改或凭据残留。
- AC09：核对 round-03 Harness 日志：`regression` 中 backend pytest **108 passed in 169.35s**（M5 76 + 管理 API 11 + 并发 21；原 105 项全部保留，新增日期/类型 2 项与 LOCK_HELPER 1 项，无跳过），vue-tsc 与 Vite 构建成功；独立前端 20 套件 101 项通过；`static` 519 文件与 `build` 4615ms 通过；`package-lock.json` 未变。
- AC10：复核 round-03 `logs/admin-ui.txt` 与三张新 PNG：管理员 `/pending` 占位页、学生 `/home` 真实房间加载，1440×900 与 390×844 无横向溢出、底部导航正确、`homeErrors=[]`；PNG IHDR 为 1440×900、1440×900、390×844；未建设管理界面。
- AC11：复核 API 与并发测试后九表基线一致（users=302/rooms=5/seats=216/schedules=35/closures=0/reservations=10000/violations=800/audit_logs=0/sessions=0，触发器仅三个，序列未重置）；临时 UI 账号与会话已清理、回环服务与临时辅助脚本已关闭/删除；round-01 全部封存文件保持原样。
