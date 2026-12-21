# Git 与 Conventional Commits

## 分支与边界

唯一授权远端为 origin，拉取和推送地址均为 https://github.com/meantrick11/QuietSeat.git。先核对 git status -sb、git branch --show-current、git remote get-url --all origin 和 git remote get-url --push --all origin。地址、权限或基线异常立即停止。

每个新任务写计划前，先运行 git fetch origin 核对基线，从最近已验收且已推送的前置提交创建独立分支。示例为 git switch -c chore/m0.4-local-setup origin/chore/g01-project-harness。记录基线 SHA。分支名采用 type/小写任务编号-英文短描述，例如 feat/m4.1-reservation。禁止在上一任务分支直接改下一项。原任务返工保留原分支，分支重名先排查，禁止强制重置。

首次例外仅针对无提交的空仓库。G01 使用 chore/g01-project-harness，首次验收时请用户明确基线范围。若仅验收治理文件，不带入未验收的应用源码。若用户同时确认初始化骨架可作为版本基线，可在逐文件审查后纳入首个提交，这不代表业务功能已通过验收。未跟踪文件不随分支隔离，禁止依赖未提交文件宣称远端可复现。首推后核对远端默认分支，不自行创建、改写或切换主分支。

## 提交格式

```text
type(scope)[!]: 中文动作和对象

可选正文说明动机、实现取舍和真实测试结果

Task: M4.1
```

本项目要求 scope 和 Task 尾注。方括号表示可选的感叹号，不写入消息。标题使用英文半角冒号加一个空格，中文描述不超过 72 字符，不写句号。破坏兼容性时加 ! 并提供 BREAKING CHANGE: 中文影响与迁移方法。任务编号须对应已确认的变更，正文不可声称未执行的测试。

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
4. 使用中文 Conventional Commits 和 Task 尾注提交，检查 git log -1 与 git status -sb。远端已有同名分支时核实属于本任务且能快进，否则停止。不得绕过钩子。

## 验收后的必做推送

以下 PowerShell 示例仅用于已验收的 M0.4，其他任务替换为计划记录的精确分支。逐步检查退出码。推送前再次核对 origin 仅有上述一个推送地址。

```powershell
$branch = 'chore/m0.4-local-setup'
if ((git branch --show-current) -ne $branch) { throw '分支不符' }
$urls = @(git remote get-url --push --all origin)
if ($urls.Count -ne 1 -or $urls[0] -ne 'https://github.com/meantrick11/QuietSeat.git') { throw '推送地址不符' }
$sha = git rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0) { throw '缺少提交' }
git push --no-follow-tags -u origin "HEAD:refs/heads/$branch"
if ($LASTEXITCODE -ne 0) { throw '已验收，推送阻塞' }
$remote = git ls-remote --exit-code origin "refs/heads/$branch"
if ($LASTEXITCODE -ne 0 -or ($remote -split '\s+')[0] -ne $sha) { throw '远端提交未核实' }
```

报告任务编号、分支、提交 SHA、远端核对结果及提交链接，随后停止。网络错误先查询远端是否已收到原提交，恢复时只重试未成功的步骤。禁止额外空提交、强推、推送其他分支或标签、自动合并及推送 main/master。验收后若代码有变化，先复测并重新验收。
