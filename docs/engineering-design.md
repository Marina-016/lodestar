# 工程文档

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 文档是什么

`docs/*.md` 是仓库中的设计与运行说明，`engineering-index.json` 保存分类、关联代码和核对基线。页面直接读取这些文件，不另建一份脱离代码的知识库；设计状态、实现状态和基线状态表达不同问题。

| 标记 | 回答的问题 | 不能代表 |
| --- | --- | --- |
| 设计状态 | 草案、已采纳还是待核对 | 代码已经实施 |
| 实现状态 | 人工登记的实现与验证情况 | 自动证明正确 |
| 基线一致 | 正文与关联文件自核对后是否变化 | 语义一致或测试一定通过 |

## 编辑和讨论

```mermaid
flowchart TD
  A[读取仓库 Markdown] --> B[本地草稿]
  B --> C[预览差异]
  C --> D[核对文件摘要与元数据版本]
  D -->|一致| E[保存原文修订并原子替换]
  D -->|冲突| F[保留草稿 提示重新合并]
  E --> G[正文变化后实现状态待验证]
  A --> H[选择段落或有界正文]
  H --> I[加入主对话待发送参考]
  I --> J[用户明确发送或要求实施]
```

保存不触发模型调用、代码修改、构建或部署。引用最多 12000 字符，带路径、内容版本和状态；不会自动发送，也不会覆盖原对话草稿。工程材料不默认进入长期记忆。

## 文件与历史

只允许 `docs` 内规范的 Markdown 相对路径，拒绝越界、保留名和符号链接；单文件上限 240 KB，目录最多处理 300 个文件。修订数据库位于当前数据根 `engineering/revisions.db`，保存原文及版本。

本次归并的旧路径通过索引别名跳转到当前专题，旧版本记录仍按原路径保留。对旧别名发起写入会明确拒绝，防止重新生成已退休的文档；旧浏览器草稿不静默覆盖新文档。

## 持续核对

`python scripts/check_engineering_docs.py` 离线检查目录覆盖、相对链接、别名、代码及测试入口和核对摘要。修改正文或实现后检查会失败并列出漂移路径；审阅与回归完成后执行 `--record`。工具只读源码和摘要，不读取用户数据库或发起模型请求。

基线元数据与导航标签不参与编辑版本摘要，单独更新核对记录不会制造正文冲突。没有核对记录的新文档显示“未核对”；关联文件或正文变化显示“需复核”。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/engineering.py`、`lodestar/web/engineering_audit.py`、`lodestar/web/http_routes.py`、`lodestar/web/static/engineering.mjs`、`lodestar/web/static/engineering-view.mjs`、`lodestar/web/static/engineering-handoff.mjs`、`scripts/check_engineering_docs.py` |
| 回归 | `tests/test_engineering.py`、`tests/test_engineering_audit.py`、`tests/web_engineering.test.mjs` |

继续阅读：[工程导览](engineering-guide.md)、[开发约定](development.md)。
