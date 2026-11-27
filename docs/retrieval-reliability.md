# 检索与证据

核对日期：2026-11-25。本文描述当前实现；未实现的部分单独列出。

## 来源链

```mermaid
flowchart TD
  A[用户问题或已知链接] --> B[搜索或直接读取]
  B --> C[校验来源与读取范围]
  C --> D[保存片段 阅读深度 截断信息]
  D --> E[依据片段回答并引用]
  E --> F[查看当时证据]
  B --> G[失败记录]
  G --> H[说明限制或选择仍获准的下一步]
```

## 必须区分

| 看到的材料 | 能支持什么 | 不能宣称什么 |
| --- | --- | --- |
| 搜索标题与摘要 | 候选线索、进一步读取入口 | 已读论文全文 |
| arXiv 摘要 | 作者摘要范围内的目标与结论 | 所有方法细节与实验条件 |
| 正文或 PDF 文本片段 | 被实际读取部分的内容 | 未读取部分、图表精确内容 |
| GitHub 或官网说明 | 项目声称的能力与使用方式 | 独立复现实验已成功 |
| 聊天历史命中 | 当时原始讨论与保存结果 | 已失效事实仍然有效 |

论文优先使用稳定标识和原始页面；引用回到实际来源，去重不丢失可追溯信息。引用编号、版本与阅读证据由宿主保存，不从模型文字反推“已经读过”。

## 失败与退化

网络超时、引擎验证、无可提取文本、PDF 解析失败及权限不足分别报告。已有摘要可以继续作为明确标记的摘要证据，不伪装成全文成功；没有来源时不编造卡片。失败不触发未授权的收费搜索或模型更换。

工具存在、单次服务请求失败、单轮内暂停重复调用分别记录。搜索服务失败时，回执保留 `tool_status`，说明工具本轮确实可用、失败范围及其它工具是否受影响；宿主在后续原生请求中更新可调用工具和失败入口，不能将验证码、超时或冷却解释为“搜索工具都不在”。DuckDuckGo 故障只暂停本轮同一网页入口，下一用户轮重新提供；其它入口仍按自身权限与状态执行。最终整理阶段不提供新工具，也不代表应用删除了搜索能力。过往助手的能力说法不能覆盖当前宿主状态。

网页读取有网络与内容边界，文件工具有独立本地目录边界，历史检索有任务和退休边界。这三类检查不能互相替代。当前通用搜索的可用性依赖外部服务，离线夹具通过不能证明线上搜索质量。

## 常驻状态与接口限制

各页面顶部只常驻 arXiv 状态，点击查看最近实际请求的记录时间、耗时、错误原因和冷却倒计时；顶部及详情均不展示网页检索状态。打开页面或回到前台时，通过带本机令牌的 `POST /api/retrieval-probe` 启动一次后台 arXiv 检测；页面立即可用，顶部显示“检测中”。检测读取一条固定公开论文的元数据，不发送聊天内容、不调用模型，也不写入论文收藏或学习笔记。

```mermaid
flowchart TD
  A[打开页面或回到前台] --> B{近期结果或冷却中?}
  B -->|成功未满5分钟 / 失败未满1分钟 / 冷却中| C[复用实际记录]
  B -->|需要检测| D[后台检测中]
  D --> E[共享串行限流 单条元数据请求]
  E --> F[显示成功 / 超时 / 限流原因]
```

多个标签页共用后台任务，跨进程仍由共享 SQLite 请求锁合并。检测复用任何近期真实 arXiv 请求：成功 5 分钟内、失败 1 分钟内不重复发起；遵守现有冷却和 Retry-After。到期检测绕过元数据缓存，确保结果来自接口响应；连接和读取超时各为 6 秒，排队仍遵守共享限流。检测失败不自动循环重试，下次打开或回到前台时再判断是否需要检测。离线模式不联网。

`GET /api/retrieval-status` 与“更新记录”仍只读本地记录；页面可见时每 15 秒刷新，检测中每秒刷新，隐藏时暂停。网页搜索不主动探测，原有实际调用结果保留供内部诊断，前端仅展示 arXiv。冷却结束只显示“可重试”，下一次实际请求成功才恢复正常；成功记录超过 15 分钟显示“待更新”。离线夹具、尚无记录及状态不可读分别处理，不能伪装成在线正常。

arXiv 官方要求至少 3 秒间隔、同一时间一个连接；当前共享客户端以 SQLite 跨进程序列化、间隔 3.1 秒并缓存 15 分钟，冷却时可读取已缓存元数据。收到 429 或服务错误时遵守 Retry-After；连接/读取失败后进入 10 秒冷却。超时不等于限流，429 也不能仅凭状态码归因于用户操作过快。请求记录保留耗时、HTTP 状态及连接/读取失败分类，状态展示不输出查询词、凭据或聊天内容。

依据：[API 使用规则](https://info.arxiv.org/help/api/tou.html)、[官方容量说明](https://groups.google.com/a/arxiv.org/g/api/c/pNB3lnxf4mQ)。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/tools/web_search.py`、`lodestar/tools/web_read.py`、`lodestar/tools/paper_read.py`、`lodestar/providers/aliyun_search.py`、`lodestar/agent/dialogue.py`、`lodestar/agent/evidence.py`、`lodestar/web/history.py`、`lodestar/web/conversation_search.py`、`lodestar/tools/arxiv_client.py`、`lodestar/web/retrieval_status.py`、`lodestar/web/server.py`、`lodestar/web/http_routes.py`、`lodestar/web/static/retrieval-status.mjs` |
| 回归 | `tests/test_retrieval.py`、`tests/test_sources.py`、`tests/test_web_search.py`、`tests/test_search_recovery.py`、`tests/test_tool_failure_paths.py`、`tests/test_arxiv_client.py`、`tests/test_retrieval_status.py`、`tests/retrieval_status_ui.test.mjs` |

继续阅读：[论文与研究](papers-design.md)、[阿里搜索适配](aliyun-web-search.md)。
