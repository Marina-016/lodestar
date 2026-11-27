# 项目与资料

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 项目与工作目录不是同一种许可

项目保存目标、说明、状态、关联任务及 Git 工作区。主对话的工作目录另外保存当前对话的读取或修改授权；建立或绑定项目不自动授予整个仓库读写、执行和外发权限。

```mermaid
flowchart TD
  A[登记项目或导入 GitHub] --> B[保存项目与本地 Git 状态]
  B --> C[本地预览资料]
  C --> D[用户授权具体材料与版本]
  D --> E[保存有界授权快照]
  E --> F[仅绑定项目的模型按需读取]
  B --> G[目录权限另行连接]
  G --> H[本地文件工具]
```

## Git 工作区

GitHub 导入使用服务端凭据或系统已有 Git 凭据，不在网页输入密钥。只克隆所选分支的浅历史，当前深度为 50；不自动安装依赖、执行代码、拉子模块或 LFS 内容、提交或推送。工作区有未提交改动、分支不符或历史分叉时，拒绝自动覆盖。

导入目录位于 Web 数据根的 `repositories/<工作区标识>/`。导入失败可能保留已登记项目和已创建文件，应保留现场并准确显示，不声称完全回滚。

## 模型可见资料

项目名称和说明、README、具体文件分别授权，默认不等于全部允许。README 按需交付的上限为 4000 字符；文件许可绑定内容摘要和 Git 提交，内容改变或撤销后旧评估不能继续沿用。

资料库和索引用于在获准范围查找材料，不绕过文件许可。个人事实、项目资料、当前对话目录和工程 Markdown 分别维护，不能以其中一个入口的授权替代其他入口。

## 状态与备份

项目使用修订检查避免覆盖外部修改。数据库备份包含登记信息和已保存快照，不包含真实 Git 工作区；未推送提交、未提交文件和用户连接的外部目录须单独备份。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/projects.py`、`lodestar/web/project_files.py`、`lodestar/web/vaults.py`、`lodestar/tools/project_context.py`、`lodestar/project_sources.py` |
| 回归 | `tests/test_project_workspaces.py`、`tests/test_project_files.py`、`tests/test_project_context.py`、`tests/test_project_acceptance.py` |

继续阅读：[记忆设计](memory-design.md)、[本地工作](local-work-assistant.md)。
