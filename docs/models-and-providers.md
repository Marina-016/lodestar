# 模型与服务

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 配置关系

`.env` 配置服务、端点、密钥和默认模型；页面维护当前任务的模型与推理偏好。新任务沿用主对话偏好，运行开始时冻结完整请求配置。浏览器不接收服务端密钥。

```mermaid
flowchart LR
  A[环境默认配置] --> B[任务设置]
  B --> C[运行配置快照]
  C --> D[能力与参数适配]
  D --> E[当前指定服务]
  E --> F[结果 错误 用量与健康记录]
```

## 目录与健康

模型目录只表示当前服务提供的候选，不证明有余额。默认优先最近 24 小时内同服务、同账户、相同请求配置成功的模型；不覆盖仍有效的手动选择，不因打开目录额外探测模型。

确认额度耗尽或模型不存在的候选可隐藏并手动恢复尝试。普通限流、连接错误、未知余额不能标成“免费额度耗尽”。点点的一般 404 只记录当轮失败，后续请求仍可正常提交；服务明确返回模型不可用时仍会停用对应模型。健康记录绑定端点、账户和请求配置，不能把其他账户或不同推理参数的成功复用过来。

## 推理与错误

推理开关和预算按模型能力提供，不把某一家服务的参数机械发给所有模型。服务错误、空响应、超时、工具格式错误和取消分别处理，保留可诊断信息与已有证据；不自动换模型或打开付费回退。

每次原生请求先清除上次观测，避免失败时沿用旧回执。OpenAI 兼容流遇到 `finish_reason=length` 时仍拒绝不完整调用，同时记录结束原因、思考是否出现、可见文字长度及工具参数长度；不保存思考原文和半截参数。保留用户的思考配置和输出上限，不自动续接或重放未完成的调用。

本地请求/token 账本及禁用开关用于约束当前程序，不代表云端免费保护。真实验证沿用当前授权和累计账本，重试计入请求；删除报告或重启服务不能重置费用授权。

离线体验显式使用 `LODESTAR_LLM_MODE=mock`、`LODESTAR_SEARCH_MODE=mock`。模拟结果是测试夹具，不是配置模型真实能力的验收。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/config.py`、`lodestar/chat_settings.py`、`lodestar/providers/dialogue.py`、`lodestar/providers/capabilities.py`、`lodestar/web/model_health.py`、`lodestar/web/static/model-settings.mjs` |
| 回归 | `tests/test_model_catalog.py`、`tests/test_model_health.py`、`tests/test_native_provider.py`、`tests/test_model_budget_dashscope.py`、`tests/web_models.test.mjs` |

继续阅读：[对话 Harness](dialogue-harness.md)、[验证方法](validation.md)。
