# 上下文设计

## 一轮对话带入什么

```mermaid
flowchart TD
  A[当前消息与显式参考] --> G[本轮上下文]
  B[有效边界后的近期历史] --> G
  C[个人与同项目事实] --> G
  D[有界学习记录] --> G
  E[当前证据与执行记录] --> G
  F[近期日程便签] --> G
  G --> H[当前模型的原生工具循环]
```

| 材料 | 当前上限或筛选 | 重要含义 |
| --- | --- | --- |
| 用户消息与参考文本 | 合计不超过 24000 字符 | 工程参考也占用这个总预算 |
| 聊天历史 | 在有效边界之后、本轮原始问题之前，从数据库直接取最多 24 条。字符预算为 24000，有显式参考时为 8000 | 重新生成旧回复时仍从原始问题附近取历史 |
| 事实记忆 | 最多 20 条、约 8000 字符 | 按个人、同项目和当前任务筛选 |
| 学习画像 | 有界，最多约 12000 字符 | 不包含全部学习事件原文 |
| 来源恢复 | 总计约 4000 字符，最多 3 条记忆、单条片段约 1200 字符 | 恢复来源线索，不重建全部原文 |
| 日程 | 上海时区的今日、近期与过去日期对照，按下方配置展开周期日程 | 优先今天。周期发生项携带系列 ID，编辑整组使用原版本。只有日期时不补时间 |
| 工程文档引用 | 选中文本或正文节选，最多 12000 字符 | 手动带入草稿，不自动发送 |

这些是不同阶段的上限，不能相加后宣称模型总输入一定等于该数值；角色提示、工具定义、证据和服务本身仍影响请求大小。实现中的截断信息应保留给用户。

## 日程上下文参数

按上海自然日计算范围。先取当天和进行中的优先条数，再取未来事件；若有剩余额度，继续补当天事件。过去事件单独收录，不能当作任务完成证据。下面的数值控制运行时的范围和条数，并同步进入模型上下文说明。

```json source=lodestar/web/static/agenda-context-rules.json#window
{
  "future_days": 30,
  "recent_days": 7,
  "upcoming_limit": 12,
  "today_minimum": 6,
  "recent_limit": 6
}
```

## 时间与历史的关系

| 时间材料 | 处理规则 | 实现 |
| --- | --- | --- |
| 当前时间 | 宿主按 `Asia/Shanghai` 提供日期、星期与相对日期 | `time_context.py::clock_context` |
| 历史时间 | SQLite 无时区时间按 UTC 解析，再转换为 `+08:00`；衔接摘要保留消息日期，未知不推测 | `time_context.py::message_time`、`agent/continuity.py` |
| 历史相对日期 | 绑定原消息日期。例如 11 月 25 日说「明天」，11 月 27 日回看仍指 11 月 26 日 | `time_context.py::TIME_POLICY` |
| 重新生成与最终整理 | 重新发起的运行采用当时宿主时间，最终整理遵守同轮时钟 | `agent/dialogue.py` |
| 续写 | 新时间记录保存在 `continuation_time_context`，原回答仍保留 `time_context` | `agent/continuation.py` |
| 已过日程 | 只作近期时间对照，排除取消项；日期已过不表示完成 | `web/agenda.py` |

```mermaid
flowchart LR
  A[当前宿主时钟 日期 星期] --> D[本轮时间依据]
  B[历史消息与原发送时间] --> D
  C[当前日程与近期已过日期] --> D
  D --> E[按原日期理解历史相对时间]
  E --> F[回答当前问题]
```

## 下一轮设置与回答依据

| 场景 | 行为 |
| --- | --- |
| 修改设置或切换任务 | 影响后续运行，当前运行沿用开始时冻结的配置 |
| 查看回答依据 | 展示生成时保存的配置与材料 |
| 纠正、停用、遗忘或撤回授权 | 更新退休边界与缓存；续写和显式检索使用仍有效的记录 |
| 其他任务结果 | 按需读取，受任务和项目可见范围约束 |

## 草稿与实验边界

| 对象 | 规则 |
| --- | --- |
| 草稿与参考文本 | 随任务分别保存；工程引用先进入草稿，由用户发送 |
| 上下文实验 | `eval/context_policy.py` 保持为有界实验，采用与评测见[研究实验](experiments-design.md) |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 请求中含用户原话、学习证据和近期日程 | 载入有界的独立上下文对象，当前请求仍完整。使用上海日期，过去安排不当作完成证据。 |
| 改变近期日程的窗口或上限 | 读取结果、截断标记和给模型的范围说明使用同一组专题参数。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/time_context.py`、`lodestar/agent/conversation.py`、`lodestar/agent/dialogue.py`、`lodestar/agent/evidence.py`、`lodestar/agent/continuation.py`、`lodestar/agent/continuity.py`、`lodestar/web/chat_runs.py`、`lodestar/web/agenda.py`、`lodestar/web/static/context-panel.mjs`、`lodestar/web/static/engineering-handoff.mjs` |
| 回归 | `tests/test_time_context.py`、`tests/test_calendar.py`、`tests/test_context_audit.py`、`tests/test_learning_context.py`、`tests/test_personal_workflow.py`、`tests/web_engineering.test.mjs` |

继续阅读：[记忆设计](memory-design.md)、[对话 Harness](dialogue-harness.md)。
