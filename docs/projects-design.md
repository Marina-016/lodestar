# 项目与资料

## 项目档案与改进建议

项目的目标、架构、数据流、指标、问题、资源限制与决策按修订号编辑，仅本地保存。模块和依赖基于授权版本前 4000 字符静态提取。刷新时复核 Git HEAD、受跟踪路径与全文指纹，仅重建变化的模块索引。符号同名仅表示可能调用。文件许可撤销时清理索引。

精读页按当前对话绑定项目检查论文，项目页按最近 30 篇已关联论文的最新本地版本分析。术语匹配只生成待评估假设，排除仅摘要、参考文献与失效许可。每条展示代码行、论文原句及原文链接。成本为启发式估计，不表示实测收益。采纳、延后、忽略按项目、论文与代码版本存储，不执行修改或实验。新版本不继承旧判断。项目页保留独立实验记录与文件变更入口。交给 lolo 评估时，只把论文引文和用户勾选的档案字段放入已关联对话草稿，切换项目后拒绝接收。代码由对话工具按当前许可重新核对。

## 项目与工作目录不是同一种许可

项目保存目标、说明、状态、关联任务及 Git 工作区。主对话的工作目录另外保存当前对话的读取或修改授权；建立或绑定项目不自动授予整个仓库读写、执行和外发权限。

项目详情可打开对应研究收件箱；切入项目后的收件箱可返回同一项目。工程设计的代码预览来自 Lodestar 仓库的文档实现映射。项目的 Git 工作区通过项目页单独关联。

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

| 操作 | 当前行为 | 实现 |
| --- | --- | --- |
| 导入 | 克隆 GitHub 所选分支，深度 50。使用 `GITHUB_TOKEN` 或从本机 Git 凭据获取授权 | `project_workspaces.py::credential`、`clone` |
| 工作区路径 | Web 数据目录下的 `repositories/<工作区标识>/` | `workspace_path` |
| 同步 | 工作区干净、分支及来源一致、远端版本匹配时进行快进合并 | `sync` |
| 导入失败 | 展示实际失败，可能保留项目或已有文件 | `web/projects.py` |
| 执行边界 | 由受限 Git 子进程处理克隆、检出和同步；依赖安装、提交及推送属于其他显式操作 | `project_workspaces.py::_run` |

## 模型可见资料

| 资料 | 许可与范围 |
| --- | --- |
| 项目名称和说明 | 依绑定项目范围提供 |
| README | 单独授权，按需读取至多 4000 字符 |
| 指定文件 | 许可绑定内容摘要和 Git 提交；变化或撤销后重新核对 |
| 资料库索引 | 在已允许的范围中定位资料 |
| 工作目录、个人记忆与工程 Markdown | 按各自授权及范围处理 |

## 状态与备份

| 对象 | 保存与保护 |
| --- | --- |
| 项目登记与授权快照 | 数据库持久化，写入校验修订 |
| 实际 Git 目录 | 单独备份未推送提交和未提交文件 |
| 用户连接目录 | 按本地工作范围单独保存 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 无脏改动的工作区可快进，另有分叉的工作区 | 快进更新内容且不执行仓库钩子，分叉保留本地提交。离线回归在传输边界提供固定对象和引用，实际使用 Git 检查工作区、检出与合并。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/project_insights.py`、`lodestar/web/static/project-insights.mjs`、`lodestar/web/projects.py`、`lodestar/web/project_files.py`、`lodestar/web/vaults.py`、`lodestar/tools/project_context.py`、`lodestar/project_sources.py`、`lodestar/project_workspaces.py` |
| 回归 | `tests/test_project_insights.py`、`tests/web_project_insights.test.mjs`、`tests/test_project_workspaces.py`、`tests/test_project_files.py`、`tests/test_project_context.py`、`tests/test_project_acceptance.py` |

继续阅读：[记忆设计](memory-design.md)、[本地工作](local-work-assistant.md)。
