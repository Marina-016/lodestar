# 模型与服务

## 配置关系

`.env` 保存服务端配置。任务沿用主对话偏好创建，开始运行时保存独立请求快照。浏览器使用的是可公开展示的配置。

```mermaid
flowchart LR
  A[环境默认配置] --> B[任务设置]
  B --> C[运行配置快照]
  C --> D[能力与参数适配]
  D --> E[当前指定服务]
  E --> F[结果 错误 用量与健康记录]
```

## 目录与健康

| 情形 | 当前行为 |
| --- | --- |
| 打开目录 | 读取服务目录及历史健康记录，无需主动探测 |
| 默认选择 | 优先最近 24 小时同服务、同账户、同配置成功记录，保留有效手动选择 |
| 模型不可用或额度确认为零 | 可隐藏该候选，由用户手动恢复尝试 |
| 点点普通 404、未知余额、普通限流 | 按实际错误记录，仍允许以后再次发起 |
| 管理范围 | 健康记录按端点、账户和配置边界隔离 |

## 推理与错误

点点等兼容接口实际返回的推理段可独立流式展示。关闭思考的运行保留上游返回诊断，界面只展示回答。思考正文使用有界运行内存，在正文开始或运行结束时释放；聊天库保存最终回答及实际响应指标。

| 情形 | 当前行为 | 实现 |
| --- | --- | --- |
| 推理开关与强度 | 从当前服务和模型的能力计算允许选项 | `providers/capabilities.py`、`chat_settings.py` |
| 空响应、超时、工具错误、取消 | 分别保留诊断与已有证据，继续使用当前用户选择的模型 | `providers/dialogue.py` |
| 兼容流输出被截断 | 观测结束原因、是否有思考及输出长度；拒绝不完整工具调用 | `providers/dialogue.py` |
| 请求和 token 预算 | 真实请求按授权累计，重试计入，记录只覆盖本程序约束 | [验证方法](validation.md) |
| 离线体验 | `LODESTAR_LLM_MODE=mock`、`LODESTAR_SEARCH_MODE=mock` | `config.py` |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 提供方不可用或推理选项变更 | 显示能力和错误状态，保留设置边界，需要模型的新请求按当前配置执行。 |

## 对应实现与验证

DashScope 和点点共用非流式请求发送、用量记录和关闭流程。各自决定认证头、端点、结构化输出参数和模型目录。

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/config.py`、`lodestar/chat_settings.py`、`lodestar/providers/dialogue.py`、`lodestar/providers/openai_chat.py`、`lodestar/providers/dashscope.py`、`lodestar/providers/diandian.py`、`lodestar/providers/capabilities.py`、`lodestar/web/model_health.py`、`lodestar/web/static/model-settings.mjs` |
| 回归 | `tests/test_model_catalog.py`、`tests/test_model_health.py`、`tests/test_native_provider.py`、`tests/test_model_budget_dashscope.py`、`tests/web_models.test.mjs` |

继续阅读：[对话 Harness](dialogue-harness.md)、[验证方法](validation.md)。
