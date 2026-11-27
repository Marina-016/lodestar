# 研究与实验

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 与生产聊天的关系

CLI 结构化研究、代码实验、配对评测和上下文策略原型都有独立显式入口，仍在使用。它们不是普通聊天每轮都会执行的隐藏步骤；移除旧演示界面不代表移除这些能力。

| 入口 | 用途 | 执行边界 |
| --- | --- | --- |
| `research` 等研究命令 | 结构化研究与简报 | 使用 `agent/loop.py` 的明确流程 |
| `experiment` | 保存假设、生成骨架、调用配置的编码执行器、执行评估 | 用户显式启动；不能把草案当结果 |
| `ab` / `ab-check` | 固定协议下比较两个已审阅 Python 方案，或复算保存结果 | 新结果目录；准确记录输入、退出与评分 |
| `context-policy-experiment` | 有界合成场景中的工作笔记策略实验 | 默认校验；真实运行需显式参数与费用约束 |
| `context-policy-check` | 离线审计已保存的策略记录 | 不额外调用模型 |
| `agent-demo` / `agent-pipeline-demo` | 隔离数据的确定性管道演示 | 明确标记夹具，不冒充真实研究 |

```mermaid
flowchart LR
  A[候选与假设] --> B[固定协议和输入]
  B --> C[显式执行]
  C --> D[保存原始结果]
  D --> E[离线复算与审计]
  E --> F[讨论适用条件]
  F --> G[人工采用决定]
```

## 结果应如何解释

配对结果只说明固定输入、机器、超时和协议下的观察，不能自动升级为论文复现、一般性能提升或生产采用。报告保留失败、成本、输出和限制；模型自评不作为唯一评分。

上下文策略实验中的压缩或重写笔记不会自动接入生产对话；需要单独设计迁移、失效、范围和可靠性验收。保存的实验目录及账本不能因删除旧说明而重置费用授权。

代码实验执行器可以运行程序，属于显式开发操作。Web 普通聊天中的命令审批是另一条通道，两者的授权和结果不能混称。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/agent/loop.py`、`lodestar/experiment.py`、`lodestar/eval/paired.py`、`lodestar/eval/context_policy.py`、`lodestar/eval/context_audit.py`、`lodestar/build/__init__.py`、`lodestar/cli.py` |
| 回归 | `tests/test_paired.py`、`tests/test_context_policy.py`、`tests/test_context_policy_cli.py`、`tests/test_pipeline_demo.py`、`tests/test_lifecycle.py` |

继续阅读：[对话 Harness](dialogue-harness.md)、[验证方法](validation.md)。
