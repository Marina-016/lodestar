# 对话 Harness

核对日期：2026-11-27。本文描述当前实现；未实现的部分单独列出。

## 谁决定，谁约束

模型决定直接回答、找资料、读证据、管理任务或使用本地工具。宿主检查输入、授权、操作预算、取消和工具结果，并保存真实执行证据。没有为普通聊天设立固定研究阶段，也不引入多 Agent 反思流水线。

代码中仍有范围很窄的连续追问及论文推荐辅助逻辑，位于 `continuity.py` 和 `paper_recommendations.py`。它们服务明确的引用与连续性问题，不意味着所有请求都经过关键词意图分类器。

```mermaid
flowchart TD
  A[冻结本轮设置和范围] --> B[组装有界上下文]
  B --> C[请求当前模型]
  C --> D{返回工具调用?}
  D -->|否| F[流式回答与保存]
  D -->|是| E[检查参数 权限 预算 取消]
  E --> G[执行并记录回执]
  G --> H{预算及状态允许?}
  H -->|是| C
  H -->|否| F
```

## 状态与中断

| 操作 | 当前行为 | 必须保留 |
| --- | --- | --- |
| 停止 | 请求取消，拒绝迟到的工具执行，保存已有证据 | 已发生的动作、未完成状态 |
| 继续回答 | 根据保存的回答契约续写文本 | 遵守当前退休边界，不重新执行工具 |
| 重新生成 | 复用原用户消息、证据及副作用账本 | 不重复已完成或结果未知的写操作 |
| 运行中补充 | 停止原回答，以补充后的请求启动新回答 | 原运行状态与新运行独立 |
| 工具报错 | 记录错误，保留先前可用证据 | 不将只读失败误写成全部研究失败 |

原生工具循环保留单轮操作预算，默认上限为 8；耗尽后准确说明剩余工作。预算不代表云端免费额度。普通对话请求默认最长 360 秒，可通过 `LODESTAR_CONVERSATION_TIMEOUT` 显式设置 15–600 秒；心跳不能无限延长截止时间。

每次原生请求附带当前宿主工具状态。服务端请求失败与工具缺失分开：保留本轮最初提供的工具、当前仍可调用工具、失败入口及仅本轮暂停的入口；失败记录同时进入最终证据包。临时暂停不会写成跨轮配置，下一轮重新初始化；没有替模型强制选择新的搜索策略，也不自动切换收费服务。

每轮提供上海时区的宿主时间、日期与星期；历史消息及衔接摘要保留原发送时间。最终整理和继续回答沿用时间约束，禁止将历史的“明天”按今天重新计算。近期已过日程仅作日期对照，不作为未来安排或完成凭据；细节见[上下文设计](context-design.md)。


## 副作用与结果

写文件、发起任务、执行命令等动作使用宿主记录的标识、状态和去重信息。结果未知时先核对现场，不自动再做一次。批准命令只批准展示的那一次命令及工作目录版本，不扩大为后续通用执行许可。

回答中的引用来源、阅读深度、文件变更与产物卡片必须来自宿主回执。模型自然语言声明不能生成虚构的成功卡片；有限产物声明核对也不能替代完整语义验收。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/time_context.py`、`lodestar/agent/conversation.py`、`lodestar/agent/dialogue.py`、`lodestar/agent/continuation.py`、`lodestar/agent/continuity.py`、`lodestar/agent/paper_recommendations.py`、`lodestar/web/chat_runs.py`、`lodestar/web/tool_effects.py`、`lodestar/web/interruptions.py` |
| 回归 | `tests/test_time_context.py`、`tests/test_dialogue.py`、`tests/test_dialogue_handoff.py`、`tests/test_runtime_receipts.py`、`tests/test_task_handoff.py`、`tests/test_tool_failure_paths.py` |

继续阅读：[上下文设计](context-design.md)、[本地工作](local-work-assistant.md)。
