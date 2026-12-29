# 代码审查

## 范围与结论
- 本轮返工变更限于 frontend/src/lib/seatState.ts（countAvailableSeats 复用 isSeatSelectable 并接受本人预约集合）、frontend/src/lib/seatMapSession.ts（一致性判断前计算本人预约集合，检测本人有效预约与 available=true 的跨接口矛盾，以实际可选数对账并沿用有限两次尝试与可重试错误态）、frontend/src/composables/useRoomMapQuery.ts（传递本人预约集合）、frontend/tests/seatMapOwnConsistency.test.ts（新增 6 项实际会话控制器反例）、frontend/tests/seatMapSession.test.ts 与 seatState.test.ts（同步口径断言）、frontend/package.json（仅追加测试文件）、docs/design.md 同步说明与本项任务材料。未改 UI 模板/CSS、未新增依赖、未改 package-lock.json、未改后端/数据库结构/Harness/历史证据。
- 修复正确且最小：可选数量与座位可选资格现在共用 isSeatSelectable 单一判定；本人有效预约（BOOKED/CHECKED_IN）与座位 available=true 同时出现被判定为跨接口不一致；不一致时同一版本最多尝试两次（首次请求 + 一次额外重试），持续不一致清空动态状态与选择并进入错误重试提示；不显示矛盾数据，不修改页面数字掩盖。
- 风险等级：低。修复前反例真实失败、修复后全部通过；真实 PostgreSQL 页面与接口对账通过；未发现阻塞缺陷。

## 逐项人工复核
- AC01：检查仅修改纯逻辑、组合函数与测试/文档，保持既有模块职责与视觉，无后端、数据库、Harness 或依赖变更。
- AC02：核对构建与 package 差异，package-lock.json 未变化，package.json 仅追加测试脚本文件，vue-tsc 与 Vite 构建通过。
- AC03：核对沿用既有布局与座位渲染，真实房间数量与接口一致，本项未改变坐标/旋转逻辑。
- AC04：核对可选数量与选座资格统一为 ACTIVE、available、设施匹配且非本人预约；核对真实 PostgreSQL 下 BOOKED/CHECKED_IN 同时满足页面 0 座、本人预约不可选、接口 seat.available=false 与 availability=0；不重叠时段恢复 1 座可选。
- AC05：核对本人预约集合在一致性判断前计算；非重叠预约不参与判断；刷新、旧响应忽略与有限重试逻辑未回归；重试描述已按 maxAttempts=2 为最多两次尝试（首次请求加一次额外重试）更新。
- AC06：核对未调整 UI 样式与模板；既有键盘、缩放与响应式代码未受影响，构建与回归通过。
- AC07：核对确认区仍只展示真实信息与预览说明，无虚假提交与预约写入；本人预约仅来自当前用户只读预约列表。
- AC08：核对本轮保存 4 张真实页面一致性截图并沿用既有已认可视觉方案，无额外 UI 设计变更。
- AC09：核对新增 6 项反例使用实际会话控制器（含脚本化跨接口响应与并发/重试）；修复前失败日志为 6 项中 4 项失败，修复后 14 套件 65 项全部通过，包含此前全部反例。
- AC10：核对 static、build、regression 日志；backend pytest 76 passed；最终清理后 users=302、rooms=5、seats=216、reservations=10000、violations=800、sessions=0 等与基线一致；无凭据或临时账号残留。

## 剩余风险与未覆盖
- 跨接口冲突由会话控制器脚本化测试覆盖；真实后端正常事务下不会对同一本人预约同时返回 available=true 与 availability 计数，页面只展示通过一致性校验的数据。
- 同一版本最多两次尝试，持续不一致进入可重试错误态，不无限重试；页面不主动轮询，不引入 WebSocket。
- 本人预约与当前查询时段不重叠时正常显示可选，符合座位时段重叠语义。
- 演示数据 rotation 全为 0、无停用座位等既有限制未变化；预约提交与签到属于 M5.3。
