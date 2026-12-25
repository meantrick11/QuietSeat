# M2.1 · 演示基础数据生成器

## 目标与排除项
编写 scripts/generate_demo_data.py，支持固定随机种子、基准日期与默认只预览模式；未明确指定目标库或未启用写入时拒绝写入。按 M2.1 生成 5 间自习室及 35 条周开放计划、216 个座位、300 名学生与 2 名管理员；演示密码使用标准库 scrypt 加盐哈希，不落明文。排除项：不生成预约、违约、审计与闭馆数据（留给 M2.2），不连接其他数据库、不清库删表、不安装依赖、不改 DDL 与 Harness、不改旧证据、不进入 M2.2、不自行验收提交合并。

## 基线与依赖
分支 feat/m2.1-demo-generator，从已同步的 develop 提交 3d0a755 经 task.py create 创建；依赖 G02、M0.1～M0.4 与 M1.1～M1.4 均已归档，create 事件已记录 M1 阶段验收关联原话。quietseat_test 已由 M1.2 初始化为空表结构，M1.3 测试回滚后无业务数据。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不赋予写库或交付权限。

## 文件与权限
仅允许新增 scripts/generate_demo_data.py、更新 database/README.md 的生成器说明与 docs/tasks/active/M2.1/ 本项材料及 evidence/round-NN 证据。仅在 127.0.0.1:5432 的 quietseat_test 执行授权写入，凭据与演示密码仅临时通过环境变量传入且不落盘、不打印；禁止连接其他数据库、禁止清库或删除数据、禁止修改 DDL、源码、依赖、Harness、task.json，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 核对 M2.1 数量要求与 A05 口径，确定生成方案：固定种子与基准日期，默认只预览；写入必须同时给出 --apply、目标库 quietseat_test 与临时环境凭据，否则拒绝。
2. 实现 scripts/generate_demo_data.py：生成 5 间房与 7 天开放计划（08:00-22:00）、216 座（房内座号与坐标唯一）、300 学生与 2 管理员；演示密码由运行时环境变量取得，以标准库 scrypt 加盐哈希为 scrypt$N$r$p$salt$hash 格式，不输出明文。
3. 在生成器中加入目标库限制与已有数据检测：未指定目标库、目标不是 quietseat_test 或库内已有种子数据时拒绝写入并保持数据不变，预览模式不连接数据库。
4. 更新 database/README.md：补充生成器命令、种子与基准日期参数、预览与写入区别、哈希格式与预期对象数量，不写明文凭据。
5. 局部验证：预览输出确定性摘要；缺目标与错误目标被拒绝；在 quietseat_test 写入后核对 users=302（300 STUDENT、2 ADMIN）、study_rooms=5、seats=216、room_schedules=35 且哈希列为 scrypt 格式；再次运行被拒绝且数量不变。
6. 运行 python scripts/check_project.py、git diff --check 与 git status，核对改动仅限计划文件，未连接其他数据库或留下凭据。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 默认预览不连接数据库且固定种子与基准日期输出确定性摘要，未指定目标库或未启用写入时拒绝写入 | db、人工复核 |
| AC02 | quietseat_test 写入后 5 间房、35 条周计划、216 座、302 账号（300 学生、2 管理员）数量与唯一键符合 M2.1 | db、人工复核 |
| AC03 | 演示密码为 scrypt 加盐哈希且库内与日志无明文凭据，重复运行被拒绝且不改变数据 | db、人工复核 |
| AC04 | database/README.md 用法与哈希说明同步，工程检查、后端 pytest、前端类型检查与构建回归通过，改动仅限计划范围 | static、regression |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若连接失败、种子数量与约束冲突、哈希方案不可用或需写入 quietseat_test 之外目标，立即保留现场并 block 或 fail，不删库、不清库、不临时放宽校验。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M2.2。
