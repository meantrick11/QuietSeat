# G05 第一轮验证

## 环境与变更
从 631f08c 创建 feat/g05-git-governance。Python 标准库与 Git，沿用已隔离的后端和前端依赖。新增纯策略模块、Git 适配层、四个入口、安装器、测试与文档。

## 实测结果
- [静态检查](logs/static.txt)通过，采集时 124 个文件、10 个阶段、20 个用例。
- [专项](logs/unit.txt)通过交付 9 项、策略 6 项，两组计数均有效。
- [全量回归](logs/regression.txt)通过 37 项 unittest，包含上述两组。后端 pytest 1 项通过，vue-tsc 和 Vite 退出码为零。
- 原始输出摘要、时长和命令见[采集清单](manifest.json)。测试在临时裸仓库完成真实 Git 操作，涵盖 Hook 启用与未启用对照、拒绝操作、转发、回滚、工作树与交付。

## UI 联调
本项无界面、代理、业务接口或数据库变更。浏览器与数据库场景不适用。

## 回归与风险
用户仓库只执行只读诊断和预览。真实安装、全局环境适配和远端保护均未执行，需另行授权。短期许可及本机缓存不能防止同权限操作者刻意绕过。现有归档材料保持原样。

## 用户复验
在当前工作树查看 python scripts/task.py summary G05、python scripts/task.py audit 与 python scripts/hooks.py status。需要独立复跑时使用 python -B -m unittest discover -s scripts -p "test_*.py" -v，不改写本轮证据。
