# 阿里搜索适配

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

| 设置 | 值或规则 |
| --- | --- |
| 依赖 | `pip install -e ".[web-search]"` |
| 后端和密钥 | `LODESTAR_WEB_SEARCH_BACKEND=aliyun_mcp`，读取本机 `DASHSCOPE_API_KEY` |
| 额度 | `search_quota.grant()` 登记实际账户已核验额度、调用上限、证据和到期时间 |
| 本地账本 | 默认 `workspace/search/free-quota.db` |
| 请求 | 网络前原子扣减，失败或超时也计入；凭当前有效账本启用网络 |
| `inspect` | 初始化并发现工具，搜索使用另一显式入口 |

## 实际限制

| 验证方式 | 可核对范围 |
| --- | --- |
| 本地账本 | 共用当前额度记录的 Lodestar 实例 |
| 离线测试 | 额度、并发、发现、参数及来源 |
| 实际服务 | 用账户控制台核对额度与有效期，真实测试按已有授权执行 |

服务方文档见[外部调用说明](https://help.aliyun.com/zh/model-studio/mcp-external-calls/)和[MCP 服务说明](https://help.aliyun.com/zh/model-studio/mcp-introduction)。

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 缺少配置或检索开关关闭 | 无法调用外部搜索时保留原因，不把本地结果描述为已联网检索。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/providers/aliyun_search.py`、`lodestar/providers/search_quota.py`、`lodestar/tools/web_search.py`、`lodestar/config.py` |
| 回归 | `tests/test_aliyun_search.py`、`tests/test_web_search.py` |

继续阅读：[检索与证据](retrieval-reliability.md)、[模型与服务](models-and-providers.md)。
