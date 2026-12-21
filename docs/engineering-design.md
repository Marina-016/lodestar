# 工程文档

## 文档是什么

| 对象 | 当前规则 | 实现 |
| --- | --- | --- |
| [产品规格](agent-prd.md) | 进入工程设计默认打开此文档 | `static/engineering.mjs` |
| 文档导航 | 保留共用工作空间侧栏和收起偏好。宽屏在正文旁显示独立目录，顶栏可收放目录，不影响当前文档和编辑草稿 | `static/engineering.html`、`static/engineering.mjs`、`static/engineering.css` |
| 窄屏导航 | 默认显示正文，点顶栏「文档目录」选择文档，选中后回到正文 | `static/engineering.mjs` |
| [数据库结构](data-design.md) | 浏览当前应用的数据库结构，查看产品对象与数据表的关系 | `web/database_schema.py`、`static/database-schema.mjs` |
| Markdown 正文 | 直接读写仓库 `docs/`，目录从索引补充分组和名称 | `engineering.py::EngineeringStore` |
| 设计与实现状态 | 用户管理的文档元数据，与核对状态独立 | `EngineeringStore._metadata` |
| 待对齐代码 | 最新正文与核对基线不同，或文档尚无基线 | `EngineeringStore.detail` |
| 实现待复核 | 正文已核对，关联代码或测试发生变化 | `engineering_audit.py::verification` |
| 关联代码预览 | 从文档底部打开实现映射里登记的本地代码或测试；预览为有界只读文本 | `EngineeringStore.read_source` |
| 设计参数 | 从专题的结构化参数生成运行配置，预览检查生成文件差异 | `engineering_source.py::assemble` |
| 已核对 | 文件摘要与登记一致；行为结论以对应验收为准 | `verification` |

## 编辑和讨论

```mermaid
flowchart TD
  A[读取仓库 Markdown] --> B[本地草稿]
  B --> C[预览差异]
  C --> D[核对文件摘要与元数据版本]
  D -->|一致| E[保存原文修订并原子替换]
  D -->|冲突| F[保留草稿 提示重新合并]
  E --> G[普通规格标记待对齐]
  D --> N[参数变更同时预览生成文件差异]
  N --> O[确认并重新核对文件后同步文档与运行参数]
  G --> K[发起 Codex 对齐任务]
  K --> L[按正文差异修改代码并核对测试]
  L --> M[登记已核对版本]
  A --> H[选择段落或有界正文]
  H --> I[加入主对话待发送参考]
  I --> J[用户明确发送或要求实施]
```

| 操作 | 用户可见结果 |
| --- | --- |
| 页面内保存普通 Markdown | 对已登记的行为规格自动核对正文 diff，让已授权的 Dot 模型提出代码差异，运行对应回归。原草稿与版本按各自生命周期处理 |
| 页面内编辑结构化参数 | 检查文档和生成文件差异，确认后同步运行参数。参数无效或文件已独立修改时保留草稿 |
| 重试或复制对齐任务 | 模型不可用、测试失败或文件已变化时保留代码，页面支持重试，超出当前映射时也可以转交 Codex |
| 围绕文档讨论 | 将有界节选加入主对话草稿，最多 12000 字符 |

## 文件与历史

| 规则 | 当前实现 |
| --- | --- |
| 文件范围 | 只读写 `docs/` 内规范的 Markdown 相对路径，拒绝越界、保留名和符号链接 |
| 读取限额 | 单份正文最多 240000 字节，目录最多检查 300 份 |
| 修订 | `engineering/revisions.db` 保存旧正文与已保存版本，已有文件保存时以同目录临时文件原子替换 |
| 编辑冲突 | 同时校验正文摘要与编辑版本，冲突时保留草稿 |
| 旧路径 | 别名读时跳转，写时拒绝，历史仍按原路径查找 |
| 目录或基线更新 | 导航标签和核对摘要不改变编辑版本 |

## 从工程规格重建并验收

专题正文说明用户入口、输入、状态、异常和可观测结果。每份专题的「行为验收」和最后的实现、回归映射是修改代码的依据。允许替换算法、实现结构和文件内容，只要保留已约定的行为、数据迁移和权限边界。

| 修改类型 | 执行路径 |
| --- | --- |
| 一般行为规格 | 以已核对正文为基线，自动计算差异。模型接收变更范围和经选中的关联源码，返回精确文本替换。已登记的月历排序可由 Dot 识别普通规则的先后含义，再生成月历实现与回归改动。新增或修改的回归要在旧实现上复现差异，再在候选实现上通过。宿主运行已登记的 Python 或 Node 测试后才同步实现、验收摘要与实现基底 |
| 已结构化参数 | 日程的重复边界与上下文窗口由专题正文中的参数生成。检查文档和生成文件差异后一起保存 |
| 关联实现 | 每篇文档可打开映射的源码和回归，源码预览用于定位实现 |
| 重建基底 | 文档包包含实现基底与原始资源，重建会恢复基底并重新应用文档中的参数 |
| 验收 | 从空目录启动，用稳定的输入和用户可见结果验证。源码字节和目录结构的比较不作设计验收标准 |

复制整个文档包后运行 `python -I -S docs/rebuild.py --out <空目录> --verify`。验收需要已安装的 Python 项目依赖和 Node。重建脚本重定向到管道或文件时以 UTF-8 输出进度和错误，使用系统短路径的 Windows 临时目录也执行相同的回滚与目录保护检查。输出可用 `python -m lodestar background run --offline --data-dir workspace/web --port 8124` 启动。源码核对和重建排除运行数据库及 `lodestar/data`，既有数据和凭据由使用者自己的工作区提供。

自动对齐使用已授权的 Dot 模型，遵守主对话的在线调用开关。回归失败时把测试结果交给 Dot，最多重新提出两次候选。若仍未通过、服务关闭或文件已并行改动，保留当前实现与文档版本，可以重新对齐。正在运行的 Python 进程在重启后加载验证通过的后端改动。外部编辑或手动实施后可运行 `python scripts/pack_design_implementation.py` 更新重建基底。

## 持续核对

| 验证入口 | 输出或动作 |
| --- | --- |
| `python scripts/check_engineering_docs.py --pending` | 列出新增、修改或移除的正文与可用摘要 |
| `python scripts/check_engineering_docs.py` | 核对文件、链接、别名和摘要漂移；文末列出的「实现」「回归」入口须在索引中登记 |
| `--record --doc <相对路径> --expect <摘要>` | 在实现和验收之后登记已核对的正文，同步关联文件摘要。较新的编辑仍待对齐 |
| 语义核对 | 按本页行为表检查实际入口与测试。CI 负责重复执行可自动化的核对 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 修改一般行为说明并保存 | 生成正文差异并保存修订，显示自动对齐进度及关联实现、回归结果。 |
| 保存已登记的月历排序规则 | 自动生成限定于关联实现的代码 diff，运行映射的测试，通过后可在新进程与重建目录观察到新排序。 |
| 修改已登记的运行参数 | 同时显示生成文件差异；合并冲突时保留草稿。用新区间运行可观察验收。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `AGENTS.md`、`lodestar/web/engineering.py`、`lodestar/web/engineering_alignment.py`、`lodestar/web/engineering_audit.py`、`lodestar/web/engineering_source.py`、`lodestar/web/http_routes.py`、`lodestar/web/static/engineering.html`、`lodestar/web/static/engineering.mjs`、`lodestar/web/static/engineering.css`、`lodestar/web/static/engineering-view.mjs`、`lodestar/web/static/engineering-handoff.mjs`、`scripts/check_engineering_docs.py`、`scripts/rebuild_from_design.py` |
| 回归 | `tests/test_engineering.py`、`tests/test_engineering_alignment.py`、`tests/test_engineering_audit.py`、`tests/web_engineering.test.mjs` |

继续阅读：[工程导览](engineering-guide.md)、[开发约定](development.md)。
