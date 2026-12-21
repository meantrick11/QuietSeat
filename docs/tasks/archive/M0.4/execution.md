# 执行记录

按计划步骤逐项记录动作、结果及证据。仅在实测后勾选，不能留未勾选项。

- [x] S01 预览并执行 python scripts/bootstrap.py --install，退出码 0；生成 .venv、frontend/node_modules 与 frontend/package-lock.json（45 包），Python 3.13.5、pip 25.1.1、Node v24.22.1、npm 11.19.1，pip check 无损坏依赖，npm ls --depth=0 五个直接依赖与清单一致。
- [x] S02 backend 下 ../.venv/Scripts/python.exe -m pytest -q 退出码 0，1 passed，/api/health 200 与完整响应体断言通过。
- [x] S03 npm.cmd --cache .cache/npm --prefix frontend run build 退出码 0，vue-tsc --noEmit 与 vite build 通过，产物位于 frontend/dist。
- [x] S04 启动 API 与 Vite 并确认仅监听 127.0.0.1，实施阶段验证与正式轮次复测的进程和端口见下方说明。
- [x] S05 读取全局 ego-browser SKILL.md 并运行 ego-browser skill 至结束标识，独立任务空间打开 http://127.0.0.1:5173，状态文本为“API 已连接，尚未检查数据库。”，保存成功态截图。
- [x] S06 仅停止本次 API 进程后保留 Vite，点击“重新检测”，状态文本变为“连接失败，请检查本机 8000 端口的预约服务。”，页面请求 GET /api/health 返回 500，Vite 日志记录 ECONNREFUSED 127.0.0.1:8000，保存断开态截图。
- [x] S07 重新启动 API 后再次点击“重新检测”，状态恢复“API 已连接，尚未检查数据库。”，GET /api/health 返回 200 与约定 JSON；结束后关闭本次浏览器标签与前后端进程，netstat 确认 8000、5173 无监听。
- [x] S08 运行 python scripts/check_project.py 与 git diff --check，核对 git status 与本任务材料，原始输出、截图与报告在 evidence 轮次目录保存并接受技术验证与审查。

## 两次执行说明与返工记录

- 实施阶段联调（20:26–20:27 本地时间）：为验证 S04～S07 并满足 testing 前步骤全部勾选的要求，先真实启动 API（PID 25956，重启后 31688）与 Vite（PID 35844），在 ego-browser 任务空间 3 完成任务。产物保存在被 Git 忽略的 .cache/api.log、.cache/api2.log 与 .cache/ego-m04/，不作为正式证据提交。
- 正式 round-01 复测（20:28–20:29 本地时间）：testing 创建 evidence/round-01 后完整重跑，API PID 27960（重启后 28832）、Vite PID 37120、任务空间 4，证据归属于这一次执行；execution.md 的 S04～S07 当时记录的是实施阶段首轮进程，未写明两次执行对应关系，现补记。
- 独立复核返工：用户复核指出 round-01 的 3 个 browser-*.txt 存在 Git blank-at-eof、env.txt 含本机用户名与 UID、execution 与正式证据的两轮进程未说明。经用户授权并在 reject 封存 round-01 之前完成仅限格式与脱敏的修正：删除 3 个文件末尾多余空行各 2 字节，env.txt 第 21 行将用户名与 UID 替换为 <user> <uid>。改前 SHA-256：browser-connected 4caaf7c4edd303964d9297e64e7fdc2f330c65e33de7d31c07ad5c28d49df093，browser-disconnected 1026ecbe1862a5f6f54343adfec8ab66405b50932b674197d5b5cd87dbc0247d，browser-recovered 93861f599dac1a2b7f9577745d04973799a9ba4d530279fe632f0b35afc0d1e1，env 14fe63ce1ede289e0121dce8fe35418467756b0007aeb291b515ac1636b739e8；改后 SHA-256：browser-connected f01f9c95ff844290a51cecbcfee55fe9f81ff92146212c31407fd66d71ffeab8，browser-disconnected c115db4f398fffc12430b71beb4d102ba6d38c74b0818fbe0ec4dcc0e88f0cf6，browser-recovered 0617393d4e83064d2f9500b42f8d27255847597675b00edf0706ec4634009072，env 960a9258ebff6a604da36a4c68cf32847080d2513dca3caa62b3666c79d7330f。随后 reject 封存 round-01 并 retry 进入返工，round-02 全量重测结果见 evidence/round-02/report.md。
