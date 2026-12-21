# Qoder 新一轮复核

在本地 quietseat-g03 工作树中打开，不能用旧版或刚克隆的 G02 代替。与原 quietseat 的 M0.4 独立，未整合前禁止从本分支直接开始业务开发。

## 首条指令

只读复核 G03。先读 AGENTS.md、docs/harness.md、docs/delivery-checks.md 和 docs/communication.md。确认分支 feat/g03-evidence-preflight，运行 task.py 的 summary、audit 与工程检查。独立复跑 python -m unittest discover -s scripts -p "test_*.py" -v，只允许项目缓存中的隔离测试仓库。核实伪 PASS、日志篡改、零用例、未追踪空行、真实索引隔离及失败返工。不要重复 run 或改写已验证的本轮材料。300 字内报告成果、实测、风险和是否建议验收，详细证据给链接，不贴命令。禁止改状态、安装、写库、提交、推送、合并和切换另一工作树。

## 验收后

只在用户明确验收 G03 后执行 accept，并按 Git 规范提交、推送和归档。必须保留本机 .cache/harness/G03 直到归档完成。G03 和 M0.4 分属不同工作树，后续需要经用户授权整合，再开启下一项。
