# G09 专项建议与经验回流

## 环境与变更
基于 develop f357a6e。Python 标准库匹配器独立于计划和业务，项目适配只向摘要追加建议。复用已有环境与依赖。

## 实测结果
74 项脚本测试通过，含 8 项新增专项。固定 unit 的 19 项是交付与证据验证子集，不重复计数。前端 28 套件 134 项通过，无跳过，后端 118 项通过，类型检查、生产构建与工程检查通过。

- [完整回归](logs/regression.txt) · [专项](logs/unit.txt) · [静态](logs/static.txt) · [采集清单](manifest.json) · [结果](results.json)

只读回放 M5.1 至 M6.3 七份计划。M5.3 首两项为写入归属与跨源一致，M6.3 为写入归属与并发竞争。以路线图 M7.1 的视图和初始化描述试算，得到统计口径与初始化兼容建议。未创建 M7 任务。

## UI 联调
本项仅影响命令行摘要与文档，无页面变更，未启动浏览器或业务服务。

## 回归与风险
测试前连接探测发现服务停止，仅临时在本机回环启动现有 PostgreSQL 实例，回归后已停止。quietseat_test 的 users、study_rooms、seats、room_schedules、room_closures、reservations、violations、audit_logs、sessions 计数前后均为 302、5、216、35、0、10000、800、0、0，非内部触发器均为 10。计数不证明逐行相等。

全部 49 轮历史封存摘要匹配。建议只做字面匹配，不能证明判据有效或测试充分，实际适用性仍由审查者判断。

## 用户复验
查看任务摘要、专项索引和审查记录。可独立运行 python -B -m unittest discover -s scripts -p test_guidance.py -v 复查七类场景和边界。完整真实数据库回归须使用授权隔离环境。
