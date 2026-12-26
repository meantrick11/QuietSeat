# M2.2 · 历史预约与演示场景数据

## 目标与排除项
扩展 scripts/generate_demo_data.py，在 M2.1 已写入的 quietseat_test 基础数据之上增加 --stage reservations：以 --base-date 为终点向前 90 天窗口生成 10,000 条预约，覆盖 COMPLETED、CANCELLED、NO_SHOW、BOOKED、CHECKED_IN 五种状态并为每条 NO_SHOW 生成唯一违约记录；准备基准日可签到、待违约、空闲与维修座位样例；保证同座位与同用户均无历史重叠。排除项：不重建或清空 M2.1 基础数据，不修改 DDL 与源码、不生成审计日志或闭馆数据、不安装依赖、不改 Harness 或旧证据、不进入 M2.3、不自行验收提交合并。

## 基线与依赖
分支 feat/m2.2-history-reservations，从已同步的 develop 提交 b9bc4bd 经 task.py create 创建；依赖 G02、M0.1～M0.4、M1.1～M1.4、M2.1 均已归档。quietseat_test 已含 M2.1 基础数据：5 间房、35 条周计划、216 座、302 账号，预约与违约表为空；生成器当前仅支持基础数据阶段，默认预览与目标库限制在 M2.2 保持。技能路由沿用执行手册：计划前 writing-plans，故障排查 systematic-debugging，交付前 code-review；技能不扩大写库或交付权限。

## 文件与权限
仅允许修改 scripts/generate_demo_data.py、database/README.md 的生成器阶段说明及 docs/tasks/active/M2.2/ 本项材料与 evidence/round-NN 证据。仅在 127.0.0.1:5432 的 quietseat_test 限定事务内写入预约、违约与座位状态；凭据与演示口令仅临时通过环境变量传入且不落盘、不打印；禁止连接其他数据库、禁止清库或删除既有数据、禁止修改 DDL、后端、前端、Harness、task.json，禁止直接暂存、提交、推送、验收或合并。

## 顺序步骤
1. 复核 M2.1 生成器结构与 quietseat_test 当前基础数据，明确窗口口径：过去 90 天（base_date 前 89 天至 base_date），终端状态分布在历史日，BOOKED 与 CHECKED_IN 位于基准日；目标行数与样例定义固定。
2. 扩展 scripts/generate_demo_data.py：新增 --stage（默认 base 保持 M2.1 行为；reservations 先校验基础数据完整且预约与违约表为空），固定种子生成 10,000 条预约（COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100），每条 NO_SHOW 同步一条 unique 违约记录。
3. 生成算法维护座位与用户占用区间，时段对齐半小时、时长 30 分钟至 4 小时、同日且不跨开放时段；保证历史与基准日均无同座或同用户重叠，并按状态填充签到、签退、取消时间通过 CHECK；单事务写入，失败回滚。
4. 准备演示场景：基准日固定可签到 BOOKED（14:00–17:00）与待违约 BOOKED（08:00–09:00）各一条，保留空闲座位并把固定 4 个空闲座位设为 MAINTENANCE，确保维修座位不承载基准日有效预约；预约与违约表非空时拒绝重复执行。
5. 更新 database/README.md 的生成器章节：补充 --stage reservations 命令、状态分布、样例说明与拒绝规则，保留 M2.1 说明含义且不写凭据。
6. 局部验证：预览确定性；异常阶段、缺目标或预约非空时拒绝；在 quietseat_test 执行 reservations 后核对 reservations=10000 与五状态数量、violations=800、MAINTENANCE=4、空闲座位存在、无同用户或同座重叠、无孤儿；重复执行被拒且数量不变。
7. 运行 python scripts/check_project.py、git diff --check 与 git status，核对改动仅限计划文件且日志无凭据残留。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 最近 90 天生成 10,000 条预约，状态数量为 COMPLETED 8000、CANCELLED 800、NO_SHOW 800、BOOKED 300、CHECKED_IN 100，且每条 NO_SHOW 有唯一违约记录 | db、人工复核 |
| AC02 | 同座位或同用户均无历史重叠、无孤儿引用，固定种子预览可复现 | db、人工复核 |
| AC03 | 基准日存在可签到 14:00–17:00 BOOKED、待违约 08:00–09:00 BOOKED、CHECKED_IN、空闲座位与 4 个 MAINTENANCE 座位且维修座位无基准日有效预约 | db、人工复核 |
| AC04 | 仅允许 quietseat_test 完整基础数据与空预约表时写入，重复执行拒绝且数据不变；database/README.md 同步，工程检查与回归通过 | static、regression、人工复核 |

## 停止条件
本任务必测项为 db、regression、static。db 为人工类证据：将脱敏原始日志放入本轮缓存原始目录后经 task.py collect 导入，再在 results.json 记录实际结果与日志路径，不伪造自动采集；static 与 regression 由 Harness 采集。实施步骤完成后按生命周期执行 testing、run、collect、preflight、verify、review，这些属于测试与交付环节而非实施步骤。若基础数据不完整、约束冲突、生成数量无法满足或需清空数据重来，立即保留现场并 block 或 fail，不删库、不清库、不放宽断言。技术验证 PASS 后停在 ACCEPTANCE 等待用户验收，未获明确验收前不得 accept、commit、push、archive，也不得进入 M2.3。
