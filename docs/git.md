# Git 与 Conventional Commits

## 分支与边界

唯一授权远端为 origin，拉取和推送地址均为 https://github.com/meantrick11/QuietSeat.git。先核对 git status -sb、git branch --show-current、git remote get-url --all origin 和 git remote get-url --push --all origin。地址、权限或基线异常立即停止。

新任务先 git fetch origin，确认位于与远端 SHA 一致的 develop，运行 python scripts/task.py ready。用 [执行手册](harness.md) 中的 task.py create 创建独立分支，不要手动重复创建。分支名 type/小写任务编号-英文短描述，示例为 feat/m4.1-reservation。原任务返工保留原分支，重名先排查，禁止重置。

G01 已发布到 chore/g01-project-harness，首个提交 4615cbb。任务状态以 task.py list 和 audit 为准，集成线保留完整合并历史；任务分支从 develop 创建，仅生成一个交付提交，是否合回 develop 需用户另行授权。用户明确验收后先运行 accept 整理材料，再暂存。不要将本地回执加入提交。

## 提交格式

```text
type(scope)[!]: 中文动作和对象

可选正文说明动机、实现取舍和真实测试结果

Task: M4.1
```

本项目要求 scope 和 Task 尾注。方括号表示可选的感叹号，不写入消息。标题使用英文半角冒号加一个空格，含类型与范围在内的整行标题不超过 72 字符，描述使用中文，不写句号。破坏兼容性时加 ! 并提供 BREAKING CHANGE: 中文影响与迁移方法。任务编号须对应已确认的变更，正文不可声称未执行的测试。

| type | 使用场景 |
|---|---|
| feat / fix | 新功能 / 缺陷修复 |
| docs / test | 文档 / 测试 |
| refactor / perf / style | 保持行为的重构 / 性能 / 仅格式 |
| build / ci / chore / revert | 构建依赖 / 持续集成 / 工具维护 / 回退 |

scope 使用 web、api、db、auth、reservation、admin、stats、docs、tooling、repo 之一。每次只提交一个可解释的变更。示例仅说明格式，不代表已执行。

```text
fix(reservation): 拒绝同一用户的重叠预约

Task: M4.1
```

禁止使用 update、修改一些问题、feat: finish project 或把无关功能混在一个提交里。

## 提交前检查

1. 用户已明确授权每项任务验收后提交并推送同名开发分支。核对用户对该编号的验收原话、时间、范围、证据及实际分支，先记录验收再提交。计划获批、单元测试通过或 Agent 自评均不足以触发推送。
2. 先检查 git diff --cached --name-status，发现已有无关暂存立即停止。逐路径审阅并 git add -- 指定文件，禁止 git add . 或 git add -A。
3. 运行 git diff --cached --check、git diff --cached --stat、git diff --cached，确认不带密钥、缓存、真实用户信息和无关改动。
4. 通过下方 commit 命令按中文 Conventional Commits 和 Task 尾注提交，检查 git log -1 与 git status -sb。远端已有同名分支时核实属于本任务且能快进，否则停止。不得绕过钩子。

## 交付与集成

以下示例的每行都是单独操作。先查看结果，不能复制整段自动执行。仅用户已明确验收后逐路径暂存，核对差异。commit 接受单行标题并生成 Task 尾注，当前入口不支持破坏性变更正文，遇此类变更先停止评审。

```powershell
python scripts/task.py commit G04 --subject "feat(tooling): 增加任务交付与归档门禁"
python scripts/task.py push G04
python scripts/task.py integrate G04 --check
```

在任务分支核对已验收 SHA，确保 develop 未被占用且仍等于任务起点。任务推送授权不包含合入或发布 develop。下列 reason 必须来自用户对相应操作的明确原话，不能由 Agent 自行补齐。

```powershell
python scripts/task.py integrate G04 --apply --reason "批准 G04 合入 develop"
python scripts/task.py integrate G04 --publish --reason "批准 G04 推送 develop"
python scripts/task.py archive G04
```

首次集成从已验收 G04 分支启动，脚本在切换前加载模块。仅允许 develop 是该任务唯一父提交。使用 no-ff、no-commit 形成候选，验证暂存树与任务树相同。G08 起，候选树与新治理任务共用完整回归入口，覆盖 Harness、工程检查、前端测试清单与实际用例、pytest、类型和构建。历史任务由清单复核。全部通过才产生双亲合并提交，Regression 尾注绑定树对象与回归清单摘要。原始记录在 .cache/harness 下，发布前复核。禁止在 develop 直接做业务提交。

失败保留现场。若 MERGE_HEAD 和候选树完整，可在 develop 用同一授权重试 apply。若切换中断且未合并，人工核对后返回任务分支重新预检。冲突、基线漂移、工作树损坏或本地发布证明缺失均停止，不重置、不强推。网络中断先核对远端，已发布同一 SHA 时可重试 publish 后恢复归档。若异常退出留下 quietseat/delivery.lock，核对所属工作树及进程，确认无活动写操作后由用户决定清理。禁止抢锁。

ready 检查关联工作树的活动任务和已发布未集成分支，不能发现另一台机器尚未推送的工作。可选的[项目 Hooks](git-hooks.md)复核原生 Git 操作，实际启用情况以 hooks.py status 为准。远端保护独立管理。不要用原生 Git 绕过。归档恢复见[手册](harness.md)。
