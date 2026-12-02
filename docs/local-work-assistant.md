# 本地工作

核对日期：2026-11-25。本文描述当前实现；未实现的部分单独列出。

## 用户流程

在对话顶部连接“工作目录”，选择读取或读取和修改；授权只作用于当前对话。lolo 可以浏览、搜索、读取和精确修改获准文本，命令则在原任务内等待逐次批准。无需连接目录也可以生成产物。

```mermaid
sequenceDiagram
  participant U as 用户
  participant A as 模型
  participant H as 宿主工具
  U->>H: 连接目录与选择权限
  U->>A: 提出工作任务
  A->>H: 读取或修改获准文件
  H-->>A: 真实内容或变更回执
  A->>H: 申请命令
  H->>U: 展示用途 完整命令 目录
  U->>H: 批准或拒绝
  H-->>A: 退出码 输出 超时或停止
  A->>H: 保存真实产物
  H-->>U: 预览 下载及执行记录
```

## 范围和上限

| 能力 | 当前范围 | 限制 |
| --- | --- | --- |
| 浏览与搜索 | 分层目录、字面搜索、按行读 | 目录约 200 项；搜索最多 1000 文件、8 MB、60 条命中 |
| 文件修改 | UTF-8 写入、精确替换、新建、单文件移除 | 单文件 256 KB；覆盖需要当前摘要；没有递归删除工具 |
| 撤销 | 保存差异、原内容与版本 | 文件被外部修改时拒绝覆盖式撤销 |
| 命令 | Windows PowerShell 或系统 sh | 最长 120 秒；等待批准最长 300 秒；输出最多约 40 KB，超量停止 |
| 产物 | md、html、docx、txt、json、csv | 源内容 200 KB 以内，生成文件 2 MB 以内 |

路径检查拒绝穿越、越界、凭据路径、符号链接、Windows 重解析点和常见依赖目录。命令剥离密钥类环境变量并过滤已知凭据输出，但**命令不是操作系统沙箱**：批准的命令仍可能访问目录外和网络，批准前须展示这一实际权限。

## 写入、恢复和产物

文件写入先保存预备日志，再用同目录临时文件原子替换；重启根据实际摘要恢复状态，不确定时保留待核对。命令未完成状态在重启后标记中断，不自动重放。命令造成的改动不自动伪装成文件工具记录。

允许修改的目录使用 `artifacts/` 保存产物，否则使用应用数据根的 `local-work/outputs/<对话ID>/`。文件名冲突追加编号，不覆盖已有文件。当前会话可读取已保存产物源文件并另存新版本，不能跨会话读取。

已移除文件的历史执行回执保留为“已移除”，不再展示失效的预览或下载按钮。当前不提供笔记图片制作与 PNG/SVG 图组输出。

HTML 预览隔离运行且禁止联网、表单提交和顶部导航；源码检查只提示常见交付问题，不证明审美或内容正确。DOCX 为原生可编辑文件，站内只提取文字，复杂排版应在 Word 或可用渲染器中核对。`web/html-design.md` 是工具按需读取的运行指南，本次保留。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/local_files.py`、`lodestar/web/local_commands.py`、`lodestar/web/local_command_worker.py`、`lodestar/web/local_artifacts.py`、`lodestar/web/local_tools.py`、`lodestar/web/artifact_review.py`、`lodestar/web/static/local-work.mjs`、`lodestar/web/static/local-work.css` |
| 回归 | `tests/test_local_work.py`、`tests/test_runtime_receipts.py`、`tests/local_work_ui.test.mjs` |

继续阅读：[对话 Harness](dialogue-harness.md)、[项目与资料](projects-design.md)。
