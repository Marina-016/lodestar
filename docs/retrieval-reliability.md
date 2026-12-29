# 检索与证据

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

| 情形 | 处理规则 |
| --- | --- |
| 网络超时、验证码或限流 | 保存本次入口的失败状态，既有证据继续有效 |
| 普通论文关键词查询未命中或 arXiv 连接失败 | 对话工具和已勾选备用检索的选论文面板对每个查询最多请求一次 Hugging Face 论文索引。只接收有规范 arXiv 编号的候选链接，标明备用来源。限定提交日期、字段或排序时沿用 arXiv 结果和失败状态 |
| PDF 或正文无法提取 | 可用摘要按已读摘要展示 |
| 工具暂停 | 回执区分存在、失败和本轮暂停。DuckDuckGo 故障暂停本轮同一入口，下一轮重新判断 |
| 最终整理 | 使用已有证据，提示限制。工具注册状态按新一轮的实际配置判断 |
| 权限与收费 | 网页、本地文件、历史分别校验范围；失败沿用当前已授权服务 |

## 近期论文查询可靠性

- 检索参数中的 queries 若被网关序列化成 JSON 数组字符串，先解码再校验。单个普通关键词字符串作为一次查询。损坏的数组、不合法的元素或超出 3 项的数组仍然拒绝，实际执行的每条查询各计一次操作。

- 模型按技术概念使用 2–3 个英文关键词；时效性通过提交日期窗口和日期排序表达，不把年份、latest、breakthrough、new direction 等描述性限定词当作摘要中的必含词。已有足够候选时结束搜索；窄查询零命中不是检索服务不可用，也不抹掉先前候选。
- 日期排序且有明确窗口的普通未加引号英文查询，宿主仅在首尾删除明确冗余的时效修饰；窗口完全在当前年时可去除首尾重复年份。保留原查询、实际执行查询及规范化原因。引号、显式字段、跨年日期和其他技术词不改写；不放宽真实日期约束，也不额外请求备用索引。
- 已取得真实论文候选的推荐请求若模型因网络、限流或协议错误无法完成筛选，保留实际候选链接并明确尚未完成排序；用户停止、其他有副作用的请求和没有证据的回答不兜底。

## 检索诊断与接口限制

| 入口 | 读取内容 |
| --- | --- |
| 对话与论文 | arXiv 简要状态，可手动请求检查 |
| 工程设计 | 最近实际请求时间、耗时、错误与冷却 |
| `POST /api/retrieval-probe` | 打开、回到前台或手动检查时按需检测固定公开元数据。请求使用本机令牌 |
| `GET /api/retrieval-status` | 只读取本地观测，「更新记录」调用此路径 |

```mermaid
flowchart TD
  A[打开页面或回到前台] --> B{近期结果或冷却中?}
  B -->|成功未满5分钟 / 失败未满1分钟 / 冷却中| C[复用实际记录]
  B -->|需要检测| D[后台检测中]
  D --> E[共享串行限流 单条元数据请求]
  E --> F[显示成功 / 超时 / 限流原因]
```

| 调度项 | 当前参数和结果 | 实现 |
| --- | --- | --- |
| 探测复用 | 成功 300 秒、失败 60 秒，与同服务标签页共享探测任务 | `retrieval_status.py::ArxivProbe` |
| 探测超时 | 连接和读取各 6 秒；到期探测绕过缓存，离线模式跳过网络 | `retrieval_status.py` |
| 页面刷新 | 可见时 15 秒，检测中 1 秒，隐藏时暂停 | `retrieval-status.mjs` |
| 状态失效 | 最近成功超过 900 秒显示过期；冷却结束可重试，实际成功后显示正常 | `retrieval_status.py::arxiv_status` |
| arXiv 共用客户端 | SQLite 跨进程序列化，间隔 3.1 秒，元数据缓存 900 秒 | `tools/arxiv_client.py` |
| 冷却 | 连接或读取失败后 10 秒；服务错误遵循 `Retry-After` 或按客户端规则处理 | `tools/arxiv_client.py` |
| 观测与隐私 | 保留耗时、状态、失败分类。诊断界面只使用 arXiv 状态，网页检索留实际观测 | `retrieval_status.py::snapshot`、`retrieval-status.mjs` |

依据：[API 使用规则](https://info.arxiv.org/help/api/tou.html)、[官方容量说明](https://groups.google.com/a/arxiv.org/g/api/c/pNB3lnxf4mQ)。

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 搜索失败或只有摘要 | 回执说明来源和失败阶段；只能按实际取得的标题、摘要或正文证据下结论。 |
| arXiv 限流时搜索论文关键词、再查询指定提交时间窗 | 普通关键词可返回备用索引中的 arXiv 候选。时间窗查询保留原日期约束并明确显示限流，不能拿未核实提交日期的候选充数。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/tools/web_search.py`、`lodestar/tools/web_read.py`、`lodestar/tools/paper_read.py`、`lodestar/providers/aliyun_search.py`、`lodestar/agent/dialogue.py`、`lodestar/agent/evidence.py`、`lodestar/web/history.py`、`lodestar/web/conversation_search.py`、`lodestar/tools/arxiv_client.py`、`lodestar/tools/arxiv_search.py`、`lodestar/web/arxiv_picker.py`、`lodestar/web/retrieval_status.py`、`lodestar/web/server.py`、`lodestar/web/http_routes.py`、`lodestar/web/static/retrieval-status.mjs` |
| 回归 | `tests/test_retrieval.py`、`tests/test_sources.py`、`tests/test_web_search.py`、`tests/test_search_recovery.py`、`tests/test_tool_failure_paths.py`、`tests/test_arxiv_client.py`、`tests/test_retrieval_status.py`、`tests/retrieval_status_ui.test.mjs` |

继续阅读：[论文与研究](papers-design.md)、[阿里搜索适配](aliyun-web-search.md)。
