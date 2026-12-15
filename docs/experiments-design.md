# 研究与实验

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

| 证据 | 解释与使用 |
| --- | --- |
| 固定协议配对结果 | 只解释给定输入、机器、超时和评分下的表现；报告保留失败、开销和实际输出 |
| 工作笔记策略 | 独立上下文实验。生产采用前需要验证范围、迁移和失效规则 |
| 费用与报告 | 费用受累计账本约束，撤除旧说明或产物不重置授权 |
| 编码执行器 | 用户显式启动开发实验。Web 普通聊天的命令另走审批 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 运行离线实验并阅读结果 | 结果包含固定输入与证据，实验状态独立于正式聊天和用户数据。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/agent/loop.py`、`lodestar/experiment.py`、`lodestar/eval/paired.py`、`lodestar/eval/context_policy.py`、`lodestar/eval/context_audit.py`、`lodestar/build/__init__.py`、`lodestar/cli.py` |
| 回归 | `tests/test_paired.py`、`tests/test_context_policy.py`、`tests/test_context_policy_cli.py`、`tests/test_pipeline_demo.py`、`tests/test_lifecycle.py` |

继续阅读：[对话 Harness](dialogue-harness.md)、[验证方法](validation.md)。
