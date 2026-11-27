# 系统架构

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 主运行链

```mermaid
flowchart LR
  UI[浏览器] --> WEB[本机服务]
  WEB --> RUN[会话运行]
  RUN --> LOOP[模型循环]
  LOOP <--> MODEL[模型服务]
  LOOP <--> TOOLS[工具]
  TOOLS --> DB[(持久数据)]
  RUN --> EVENTS[回答与回执]
  EVENTS --> UI
```

## 职责与修改位置

| 层 | 负责 | 不应混入 |
| --- | --- | --- |
| `web/server.py` | 应用状态、配置、任务访问和服务启停 | 页面模板拼接和领域全部规则 |
| `web/http_server.py` | 请求解析、本机与令牌校验、响应及错误映射 | 模型决策和记忆推理 |
| `web/http_routes.py` | 页面与静态资源白名单、API 适配 | 独立的第二套任务状态 |
| `web/chat_runs.py` | 运行、续写、上下文快照、事件落库 | 前端展示状态 |
| `agent/conversation.py` | 会话上下文、普通回合与回答接续 | HTTP 生命周期 |
| `agent/dialogue.py` | 模型工具循环、证据、预算和最终回答 | 系统任务调度 |
| `web/tools.py`、`local_tools.py` | 工具参数、范围和真实执行回执 | 从自然语言猜造执行结果 |
| `web/static/app.mjs` | 当前会话唯一状态、发送与流式生命周期 | 复制多份会话状态 |
| `model-settings.mjs`、`context-panel.mjs`、`message-view.mjs` | 设置、依据查看、纯消息渲染 | 在渲染函数中发起执行 |

## 数据与并发

Web 默认使用 `workspace/web/web.db`；CLI 的研究数据库由自身配置管理，两者不能当作同一个历史库。Web 每个任务保存独立会话、运行和设置；身份、个人记忆及同项目资料按范围共享。连接和事务沿既有 Workspace 生命周期管理，HTTP 写操作在应用锁内串行化相关状态。

静态资源随包分发，Mermaid 与公式渲染使用本地构建产物。页面导航由服务端统一输出，避免各页自行维护不同导航结构。

## 另一条仍在使用的路径

`agent/loop.py` 是 CLI 显式结构化研究入口，研究简报、实验和部分 MCP 工具仍依赖它；不能因名称或年代删除，也不能把其固定流程当作普通聊天架构。旧橙色回放界面、专用 Codex 对话适配与对应 Vercel 入口已退休；`build` 中实际实验执行器仍保留。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/server.py`、`lodestar/web/http_server.py`、`lodestar/web/http_routes.py`、`lodestar/web/chat_runs.py`、`lodestar/agent/conversation.py`、`lodestar/agent/dialogue.py`、`lodestar/providers/dialogue.py`、`lodestar/web/static/app.mjs` |
| 回归 | `tests/test_web_dispatch.py`、`tests/test_conversation.py`、`tests/test_dialogue.py`、`tests/test_runtime_initialization.py` |

继续阅读：[对话 Harness](dialogue-harness.md)、[开发约定](development.md)。
