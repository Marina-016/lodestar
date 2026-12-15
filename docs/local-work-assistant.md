# 本地工作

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

## 对话内优化代码

前台模型在当前对话有修改授权时可调用 `optimize_code`。先读取真实代码，给出依据、风险、验证标准和候选替换。引用字段逐字对照本轮参考文本，匹配只能证明文字来自所选材料。一次操作改一个已有 UTF-8 文件，最多 12 处互不重叠的唯一替换。Python 做编译检查，JSON 做解析检查。差异超过展示上限时拆分操作。

| 状态 | 实际处理 |
| --- | --- |
| 等待审阅 | 差异保留在运行内存中，重新打开当前对话可继续。拒绝、停止、五分钟超时或服务重启均不自动应用。 |
| 已确认 | 选填对照命令时先逐次批准基线，失败不写。复核目录权限和原始摘要后使用文件备份及原子替换。 |
| 已写入 | 再次请求同一条命令的许可，失败或拒绝时保留改动及撤销入口。没有命令时仅报告未实测。 |
| 对照 | 两次退出成功、输出完整、目标文件版本一致才配对最后一行 JSON 的同名有限数值，最多 12 项。单位、样本及噪声需要结合命令和输出核对。 |
| 边界 | 逐文件确认与恢复，不承诺跨文件事务。普通文件工具仍按原有授权操作。只有文件工具的写入能直接撤销，命令的副作用需另外核对。 |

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

| 场景 | 行为 | 实现 |
| --- | --- | --- |
| 文件工具写入 | 先写预备日志，再原子替换。重启按实际摘要恢复，不确定时保留待核对 | `local_files.py` |
| 命令中断 | 重启后标记中断。命令改动与文件工具回执分别保存 | `local_commands.py`、`recovery.py` |
| 产物位置 | 可写工作目录用 `artifacts/`，否则用 `local-work/outputs/<对话ID>/` | `local_artifacts.py` |
| 新版本与移除 | 同名追加编号。当前会话可以读取旧源并另存；已移除产物只保留回执 | `local_artifacts.py`、`static/actions.mjs` |
| HTML 预览 | 隔离预览限制网络、提交表单和顶部导航。源文件检查覆盖常见交付问题 | `artifact_review.py`、`html-design.md` |
| DOCX | 保存原生可编辑文件，页面提供提取后的文字 | `local_artifacts.py` |
| 支持范围 | 文字、文档和表格产物见上表；笔记图片与 PNG/SVG 图组生成已退休 | `local_artifacts.py` |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 已连接目录下出现指向范围外的重解析点，或根路径变为重解析点 | 读取被拒绝，列表隐藏该入口。可创建真实目录连接时验真实连接，其余环境验同一属性检查。 |
| 文件在预览后被其他程序改动 | 摘要核对失败，保留外部版本。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/optimization.py`、`lodestar/web/local_files.py`、`lodestar/web/local_commands.py`、`lodestar/web/local_command_worker.py`、`lodestar/web/local_artifacts.py`、`lodestar/web/local_tools.py`、`lodestar/web/artifact_review.py`、`lodestar/web/static/local-work.mjs`、`lodestar/web/static/local-work.css`、`lodestar/web/recovery.py`、`lodestar/web/static/actions.mjs`、`lodestar/web/html-design.md` |
| 回归 | `tests/test_optimization.py`、`tests/test_local_work.py`、`tests/test_runtime_receipts.py`、`tests/local_work_ui.test.mjs` |

继续阅读：[对话 Harness](dialogue-harness.md)、[项目与资料](projects-design.md)。
