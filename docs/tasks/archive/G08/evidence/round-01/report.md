# G08 自动回归与证据可信度

## 环境与变更
基于 develop 6c97b55。复用项目已有 Node、Python、Git 和隔离依赖。固定测试范围为 static、unit、regression。正式回归使用已授权的回环 quietseat_test，未安装依赖、修改业务或运行项目真实分支的发布操作。

## 实测结果
回归包含 66 项脚本测试、工程检查、28 套件 134 项前端测试、118 项后端测试及类型检查和生产构建，均通过。另跑专项 19 项，属于上述 66 项的子集，不重复累计。前端失败、跳过、空用例、漏登用例、清单与截图损坏、开轮前格式异常均有反例。

- [全量回归](logs/regression.txt) · [专项](logs/unit.txt) · [静态检查](logs/static.txt)
- [自动采集清单](manifest.json) · [结果](results.json)

## UI 联调
本项无页面改动。临时目录的真实历史 PNG 副本仅验证导入、尺寸和摘要，未冒充浏览器交互或重新验证历史 UI。

## 回归与风险
九表行数按 users、study_rooms、seats、room_schedules、room_closures、reservations、violations、audit_logs、sessions 顺序，前后均为 302、5、216、35、0、10000、800、0、0，非内部触发器均为 10。上述计数不能证明逐字段相同。未重置序列。收据只在本机留存，不能抵抗相同权限的协同改写。旧归档按原有封存机制复核。集成负例使用命令注入与临时仓库，没有改动远端。

## 用户复验
用 task.py summary G08 复核当前证据，检查自动日志及 review.md 的 AC01–AC06。独立运行脚本单测可用 python -B -m unittest discover -s scripts。真实后端重测需要独立的测试库授权。
