# 工程导览

## 从哪里开始

lolo 是 Lodestar 的本地个人研究与工作助手。当前主入口是 `python -m lodestar ui`，监听本机回环地址；它既能研究论文，也能在明确授权的目录中修改文件、申请执行命令和生成产物。

```mermaid
flowchart TD
  A[产品规格] --> B[系统架构]
  B --> C[对话 Harness]
  B --> D[记忆与上下文]
  B --> E[项目与本地工作]
  B --> F[论文研究]
  C --> G[开发与验证]
  D --> G
  E --> G
  F --> G
  G --> H[运行与维护]
```

## 按问题找文档

| 想弄清的问题 | 文档 |
| --- | --- |
| 产品应该怎样工作，在哪里改需求 | [产品规格](agent-prd.md) |
| 一次对话如何运行，代码各管什么 | [系统架构](agent-architecture.md)、[对话 Harness](dialogue-harness.md) |
| 什么被记住，下一轮到底带了什么 | [记忆设计](memory-design.md)、[上下文设计](context-design.md) |
| 项目资料如何授权，代码如何修改 | [项目设计](projects-design.md)、[本地工作](local-work-assistant.md) |
| 论文、阅读、学习和订阅如何衔接 | [论文与研究](papers-design.md)、[检索可靠性](retrieval-reliability.md) |
| 配置哪个模型，失败如何处理 | [模型与服务](models-and-providers.md) |
| 页面交互和文档编辑如何工作 | [交互设计](ui-design.md)、[工程文档](engineering-design.md) |
| 如何开发、检查、备份和运行 | [开发约定](development.md)、[验证方法](validation.md)、[运行维护](operations.md) |
| 产品数据存在哪里，表和字段怎样关联 | [数据库结构](data-design.md) |
| 周期日程如何校验、展开和维护重复规则 | [周期日程设计](agenda-recurrence-design.md) |
| 独立实验和桌面小 lolo | [研究实验](experiments-design.md)、[小 lolo](companion-design.md) |

## 文档与代码如何对应

每份专题先定义行为和验收，再列出实现和回归入口。实现可以重写，功能以同一套验收为依据。`engineering-index.json` 维护分类、关联及核对基线。`python scripts/check_engineering_docs.py` 检查目录覆盖、链接、代码路径与摘要是否发生变化；它不调用模型。

基线一致只表示这些文件自上次核对后未变化，不能证明设计正确、测试通过或模型回答可靠。代码或正文变化后，应先核对行为并执行对应验证，再用 `--record` 更新基线；不要为了让检查变绿直接登记。

本次归并移除了日期命名的交付记录、旧录屏说明和重复设计；有用的当前约束已归入专题。旧文档链接映射到对应专题，Git 历史仍保留代码演变。用户的聊天、记忆、工程修订库和运行数据不属于文档清理对象。

| 要做什么 | 入口 |
| --- | --- |
| 修改产品规则 | 编辑并保存[产品规格](agent-prd.md)或对应专题 |
| 修改已结构化的规则 | 编辑专题文档中的参数，检查生成文件差异并保存，例如[周期日程设计](agenda-recurrence-design.md) |
| 落实所有待对齐改动 | 在该项目的 Codex 发送「对齐规格」 |
| 仅落实一篇 | 在对应文档点击「复制对齐任务」，交给 Codex |
| 核对完成 | 修改和验收后，按所核对版本更新对应文档基线 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 从产品规格追踪一个改动 | 能找到专题的输入、结果和对应测试，再定位代码实施入口。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/http_routes.py`、`lodestar/web/engineering.py` |
| 回归 | `tests/test_engineering.py`、`tests/test_web.py` |

继续阅读：[系统架构](agent-architecture.md)、[对话 Harness](dialogue-harness.md)、[记忆设计](memory-design.md)、[上下文设计](context-design.md)。
