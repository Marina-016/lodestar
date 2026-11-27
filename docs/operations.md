# 运行与维护

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 启动

Python 3.10+，在仓库根目录创建虚拟环境并安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m lodestar ui --port 8124 --no-browser
```

打开 `http://127.0.0.1:8124/`。已有 `.env` 时保留原配置，不重复覆盖。模型服务与密钥只在本机配置；默认模板禁用真实调用。离线试用显式设置模拟模型和模拟搜索。独立试用数据可增加 `--data-dir workspace/trial-web`；这不隔离云端账户或获得新额度。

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

## 数据和备份

默认 Web 数据根是 `workspace/web`，核心库 `web.db`；工程修订另存于 `engineering/revisions.db`，产物和导入仓库也有独立文件。只复制 `web.db` 不等于完整工作空间备份。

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

`autostart-on` / `autostart-off` 管理 Windows 当前用户登录任务，不自动提权。服务进程与网页标签分开；关闭页面不停止服务，关闭服务后订阅停止检查。登录自启和页面中的论文订阅检查开关相互独立；当前没有日程闹钟投递。

当前仅支持本地单用户，旧 Vercel 回放部署入口已移除。公网服务需要另行实现认证、隔离、HTTPS、持久化和运维，不能直接把本机服务暴露出去作为已完成方案。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/maintenance.py`、`lodestar/web/background.py`、`lodestar/config.py` |
| 回归 | `tests/test_local_release.py`、`tests/test_background_service.py`、`tests/test_smoke.py` |

继续阅读：[开发约定](development.md)、[验证方法](validation.md)。
