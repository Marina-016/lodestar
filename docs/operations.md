# 运行与维护

## 启动

Python 3.10+，在仓库根目录创建虚拟环境并安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m lodestar ui --port 8124 --no-browser
```

| 场景 | 配置 |
| --- | --- |
| 工作区地址 | `http://127.0.0.1:8124/` |
| 已有配置 | 继续使用现有 `.env` |
| 离线试用 | `LODESTAR_LLM_MODE=mock`、`LODESTAR_SEARCH_MODE=mock` |
| 隔离试用数据 | 增加 `--data-dir workspace/trial-web`，仅切换本地数据根 |

Windows 上解压安装包后，双击 `scripts/Start-Lodestar.cmd`。它会按需建立虚拟环境和安装依赖，再为当前用户创建桌面及开始菜单的 Lodestar 快捷方式。之后可用快捷方式打开独立窗口。优先使用 Edge 或 Chrome 的应用模式，缺少可用浏览器时用系统默认浏览器。

每个 Windows 用户和安装路径对应独立的 `%LOCALAPPDATA%\Lodestar\profiles\<安装标识>`。数据放在其 `web` 目录，模型设置放在同目录的 `.env` 或 `.env.local`，首次从安全模板创建。首次启动控制台会显示设置文件路径。应用窗口有独立浏览器资料目录，后台服务按实例标记复用，重启时端口可用则保留原端口，使浏览器能找回草稿。

命令行启动仍可显式指定数据目录。旧的 `workspace/web` 工作区可用 `python -m lodestar ui --port 8124 --data-dir workspace/web` 打开。发给新用户的包应由已验证的重建基底生成，从仓库根运行 `python scripts/package_lodestar.py dist/Lodestar-Windows.zip`。新用户使用自己的模型配置。分享包排除聊天库、记忆、备份、浏览器资料、虚拟环境和本机环境文件。

## 启动保护

```mermaid
flowchart TD
  A[绑定端口] --> B[取得数据目录租约]
  B --> C[备份已有数据库并检查完整性]
  C --> D[初始化与迁移]
  D --> E[恢复未完成运行状态]
  E --> F[启动服务与调度器]
```

端口或目录被占用时拒绝第二实例，不先重写活动运行。已有数据库备份失败则停止启动。备份不自动轮转删除，含个人数据，应自行管理磁盘和保护范围。

Web 服务启动时完成数据库初始化和迁移。后续请求各自打开已初始化的数据库连接，流式轮询也沿用这一方式。

## 数据和备份

| 数据 | 默认位置或范围 |
| --- | --- |
| Web 数据根 | Windows 快捷方式使用当前用户的安装目录下的 `web`，命令行默认 `workspace/web` |
| 核心 SQLite 库 | `web.db` |
| 工程修订 | `engineering/revisions.db` |
| 产物、导入仓库及外部目录 | 按实际文件位置单独备份 |

当前数据库的表、字段和约束可在工程设计的[数据库结构](data-design.md)中查看。

```powershell
python -m lodestar.web.maintenance check --database workspace/web/web.db
python -m lodestar.web.maintenance backup --database workspace/web/web.db --output workspace/backup/web-new.db
```

备份使用 SQLite 在线 backup API，包含已提交 WAL，目标必须是新文件。恢复前停止对应实例，把快照复制到全新的试用数据目录，执行完整性检查，再以 `--data-dir` 启动核对；确认前不覆盖当前库。Git 工作区、外部目录、产物文件及工程修订库应另外一致备份。

## 后台服务

```powershell
python -m lodestar background start --data-dir workspace/web --port 8124
python -m lodestar background status --data-dir workspace/web
python -m lodestar background stop --data-dir workspace/web
```

| 开关或动作 | 影响 |
| --- | --- |
| `autostart-on` / `autostart-off` | 管理 Windows 当前用户登录任务 |
| 关闭网页 | 服务进程继续运行 |
| 停止服务 | 停止订阅检查 |
| 论文订阅开关 | 与登录自启独立，默认关闭 |
| 日程便签 | 用于保存日期和时间计划，提醒投递未实现 |

当前仅支持本地单用户，旧 Vercel 回放部署入口已移除。公网服务需要另行实现认证、隔离、HTTPS、持久化和运维，不能直接把本机服务暴露出去作为已完成方案。

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 用新数据目录启动并退出实例 | 初始化独立工作区。服务标记对应当前实例，关闭不会停止其他端口上的实例。 |
| 从干净分享包首次点击 Windows 启动器 | 建立空聊天和记忆库，生成当前用户的桌面和开始菜单快捷方式。重复打开使用相同工作区，Edge 或 Chrome 以应用窗口呈现。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/maintenance.py`、`lodestar/web/background.py`、`lodestar/web/desktop.py`、`lodestar/config.py`、`scripts/package_lodestar.py` |
| 回归 | `tests/test_local_release.py`、`tests/test_background_service.py`、`tests/test_desktop.py`、`tests/test_smoke.py` |

继续阅读：[开发约定](development.md)、[验证方法](validation.md)。
