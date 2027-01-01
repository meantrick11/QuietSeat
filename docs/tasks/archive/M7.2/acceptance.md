# 审批、返工与验收记录

由 task.py 追加原话。需人工核对会话来源。

- 2027-01-01T02:53:39+00:00 revise · 批准 M7.2 实施计划，附带三项限定修订：一、修正 A16 S2 预期为 no_show_count=1、其余学生统计为 0 且 sessions 为空；二、明确 dashboard include_heatmap 同请求同连接同快照同 T，独立 heatmap 不承诺跨请求并发一致，并要求真实独立连接与屏障的并发时序；三、补充 Q2/Q4/Q5 在演示规模上的 EXPLAIN (ANALYZE, BUFFERS) 性能基线。修订不扩大范围且校验通过后按本次授权直接 start。

- 2027-01-01T02:55:18+00:00 start · 批准 M7.2 实施计划，附带以下三项限定修订。先按 Harness 执行 revise，完成限定修订并重新运行 plan 与 summary 校验。若修订未扩大范围且校验通过，本次授权允许直接 start 并进入实施，无需再次等待审批。

- 2027-01-01T03:28:55+00:00 reject · M7.2 独立复核暂不通过。核心统计 SQL、A16 对账、真实并发快照与性能基线予以认可，保留现有实现和全部历史测试。按 Harness 执行 reject → retry，保留 round-01 全部证据，在原任务分支完成两项限定返工：一、修复超长 room_id 导致 HTTP 500，在整数转换前执行合法性和长度检查，保留 PostgreSQL bigint 范围约束并补齐正反测试；二、落实响应一致性守卫，覆盖 occupied/capacity、signed/eligible、days 完整覆盖、heatmap 168 格、个人明细与累计一致、汇总与逐日一致及零分母 null，不一致时返回脱敏服务端错误，先通过受控替身复现失败再修复。

- 2027-01-01T03:56:06+00:00 accept · 验收 M7.2，允许提交并推送任务分支。批准 M7.2 合入 develop。批准 M7.2 推送 develop。记录 Codex 复核发现的非阻塞事项：include_heatmap=true 时仓储异常返回 None，可能导致响应缺少 heatmap 字段；本轮不再修改已验证源码，后续按实际需要处理。
