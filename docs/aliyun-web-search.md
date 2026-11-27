# 阿里搜索适配

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 接入方式

保留 `search_web(query, max_results)` 接口，可选 `aliyun_mcp` 后端。使用官方 MCP Python SDK 与本地 `DASHSCOPE_API_KEY`，通过配置中的 Streamable HTTP 地址发现工具，再按服务提供的 schema 调用搜索。

只发送查询和数量，不发送整段聊天或项目代码；已知网页读取、论文检索和模型内置联网是不同能力。适配不会自动打开模型的 `enable_search`。

```mermaid
flowchart TD
  A[明确启用 aliyun_mcp] --> B[检查本地有效额度记录]
  B -->|缺失 过期 耗尽或账户变化| X[拒绝连接并返回原因]
  B -->|有效| C[网络尝试前原子扣减]
  C --> D[初始化与发现工具]
  D --> E[一次搜索调用]
  E --> F[保存来源或原始文本]
```

## 启用前置条件

安装 `pip install -e ".[web-search]"`，配置 `LODESTAR_WEB_SEARCH_BACKEND=aliyun_mcp`。操作者须从实际账户核实服务开通、可用额度和有效期，再通过 `search_quota.grant()` 登记 `verified_remaining`、不超过它的 `call_limit`、核对依据和有效期；模型没有发放额度的工具。

额度记录默认位于被 Git 忽略的 `workspace/search/free-quota.db`。每次尝试持久扣减，并发原子预约；失败、超时不退回，不自动重试、不切收费搜索。没有记录或记录无效时不连接服务。inspect 仅初始化和发现工具，不执行搜索。

## 实际限制

本地账本只覆盖共用此记录的 Lodestar 实例，不是云端账户总账，也不是云端禁止付费开关。同账户其他客户端可能消耗额度，启用前必须以实际控制台为准。本说明不记录历史账户余额或过时价格，也不宣称当前真实服务已经验收。

离线测试覆盖额度、并发、工具发现、参数及来源保存；真实可用性仍需在既有授权内小量验证。官方开通与计费信息应在使用时核对：[外部调用说明](https://help.aliyun.com/zh/model-studio/mcp-external-calls/)、[MCP 服务说明](https://help.aliyun.com/zh/model-studio/mcp-introduction)。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/providers/aliyun_search.py`、`lodestar/providers/search_quota.py`、`lodestar/tools/web_search.py`、`lodestar/config.py` |
| 回归 | `tests/test_aliyun_search.py`、`tests/test_web_search.py` |

继续阅读：[检索与证据](retrieval-reliability.md)、[模型与服务](models-and-providers.md)。
