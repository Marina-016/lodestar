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

Windows 的 `scripts/Start-Lodestar.cmd` 从项目根目录运行。缺少虚拟环境时新建，缺少依赖时使用 requirements.txt 安装。仅在两个本地环境文件都不存在时复制模板。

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
| Web 数据根 | `workspace/web` |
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

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/maintenance.py`、`lodestar/web/background.py`、`lodestar/config.py` |
| 回归 | `tests/test_local_release.py`、`tests/test_background_service.py`、`tests/test_smoke.py` |

继续阅读：[开发约定](development.md)、[验证方法](validation.md)。
