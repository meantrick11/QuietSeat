# 项目内依赖规范

只使用本机已有 Python、Node.js、npm、Git、PostgreSQL 客户端和全局 Agent 技能作为外部工具。应用库、开发工具包、下载缓存与依赖安装临时文件归本项目所有。禁止全局 pip/npm 安装、用户级安装、复用其他项目的 node_modules、裸 npx 自动下载、修改系统 PATH 或全局配置。不得将用户浏览器配置复制入项目。

| 用途 | 目录 |
|---|---|
| Python 包与可执行程序 | .venv/ |
| npm 包、可执行程序和锁文件 | frontend/node_modules/、frontend/package-lock.json |
| pip 缓存、npm 缓存、安装临时目录 | .cache/pip/、.cache/npm/、.cache/tmp/ |
| 后续自动化若确需下载独立浏览器 | .cache/browsers/，必须另批。已有 ego-browser 直接调用 |

使用 scripts/bootstrap.py 的预览模式核对命令。只有用户确认安装现有清单后才执行 --install。脚本只为子进程设置目录，不修改系统设置。第三方安装脚本若需要另行联网下载或使用外部路径，暂停并先审查。禁止为解决缺包静默走全局回退。

首次 npm install 生成锁文件，后续 npm ci 会重建 node_modules，执行前核对授权和目录。变更清单须说明用途、替代方案、安装范围及回退办法。确认后更新锁文件，保留版本差异。提交依赖清单与锁文件，排除安装目录和缓存。

验收时运行 .venv\Scripts\python.exe -m pip --version、.venv\Scripts\python.exe -m pip check 和 npm.cmd --prefix frontend --cache .cache/npm ls --depth=0。核对模块实际来自 .venv、npm 根目录为 frontend/node_modules，缺包即阻塞。全局 Python 仅用于创建虚拟环境及运行无第三方依赖的检查脚本。
