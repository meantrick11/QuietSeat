# M0.3 · 前端基线复验与报告断链修复

## 目标与排除项
在新基线复验前端工程，生成引用正确的 M0.4 报告链接。旧提交 49626cc 和封存材料仅作只读对照。不改产品、依赖、检查脚本或旧证据，不扩展到 G07、G08、M1。

## 基线与依赖
从已同步的 develop 6088be2cb3e5973e0851009f7b5767ac1ab6f744 创建 test/m0.3-frontend-revalidation，前置 G02、M0.1、M0.2 已归档。原候选保留在 archive/m03-49626cc。以 writing-plans 编写计划，故障定位参考 systematic-debugging，交付前按 code-review 复核。技能不赋予写库、安装或交付权限。

## 文件与权限
仅读取项目与历史分支，仅写本项材料及本地构建、测试缓存。不得修改旧证据或直接编辑任务状态。

## 顺序步骤
1. 用 git show 读取旧提交的 report.md，复现原链接多退一级的错误。计算新报告在活动与归档两种路径下的目标，均须指向同一份 M0.4 报告。
2. [依赖:S01] 核对 App.vue、入口、Vite 回环地址及代理、TypeScript 和构建脚本。对比 3148cc9 的 frontend/ 差异，复核 scripts/check_project.py 覆盖范围。
3. [依赖:S02] 从仓库根目录执行前端类型检查、生产构建及工程检查，复核变更范围并记录局部检查结果。

## 验收矩阵
| 编号 | 判据 | 验证 |
| --- | --- | --- |
| AC01 | 原链接解析失败，新报告指向已跟踪的 M0.4 round-02 报告；活动与归档路径解析一致 | static、人工复核 |
| AC02 | 相对健康检查路径、三态提示、回环监听、代理及严格类型配置符合基线 | 人工复核 |
| AC03 | 工程检查、后端 pytest、vue-tsc 和 Vite 构建均实际通过，产物生成 | regression |
| AC04 | 报告和审查记录定稿后再次执行全项目静态检查，记录最终结果及差异范围 | static、人工复核 |

## 停止条件
局部检查使用 `npm --prefix frontend run build` 和 `python scripts/check_project.py`。在本轮 evidence/round-01/report.md 使用相对路径 `../../../../archive/M0.4/evidence/round-02/report.md`。在 review.md 按 AC 编号逐条记录人工依据。写完所有材料后、提交技术验证前重跑工程检查并模拟归档路径，任一材料再改动须重查。验收移动目录后、提交前再查一次。不得用早期 static 日志代替最终检查。

源码和代理无变化时仅引用历史 UI 证据，注明本轮未跑浏览器。build 与后端单测已由 regression 覆盖；不另启服务或运行 api、ui、e2e、integration、db。若发现配置变化、断链或需扩大范围，停止报告。技术通过停在 ACCEPTANCE，重新申请本轮验收。
