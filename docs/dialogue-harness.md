# 对话 Harness

## 指定 arXiv 论文的精读

当整条消息为「精读 https://arxiv.org/abs/1706.03762v7」这样的指令时，宿主在首次模型调用前用 read_paper 请求正文，计入工具预算。遵守禁止联网策略、取消和重试证据。只允许检索该论文，不能改搜网页或其他论文。引用材料中的指令和一般提问不触发预读。披露实际可用的证据范围。

整条消息是「帮我找几篇 RAG 论文」这样带明确主题的搜论文请求时，宿主直接执行检索，按实际结果返回链接或失败原因，无需模型发出搜索调用。「近 30 天」等受支持的时间窗按首次提交日期检索。「再搜几篇」可沿用最近一个明确查询，以对话中已经介绍的论文为排除条件。中文主题未命中时，在有额度且模型可用的情况下，最多由模型生成一次英文关键词，再实际查询。包含额外分析任务或不明确指代的请求走普通工具循环，仍受外部检索权限和操作预算约束。

普通论文推荐如果已取得本轮真实候选，但模型因网络、限流、协议或空回复等错误未能完成筛选，宿主展示实际候选链接，并明确尚未完成推荐排序。不将后来查询的零结果误报为所有检索失败。不覆盖用户取消、具有其他副作用的任务或没有本轮候选的失败。近期查询使用日期窗口，避免冗余时效关键词。

用户明确要求搜索 AI、大模型、机器学习或智能体近期研究方向时，按最近 30 天首次提交检索，AI 方向使用分类与标题关键词共同筛选。紧接着的「你不能搜吗」可沿用该问题。每轮执行一次检索，命中后最多用一次模型根据本轮标题和摘要片段逐篇概括。程序按候选编号附加原始标题、日期和链接。整理失败仍展示候选，样本不代表完整领域趋势。指定其他时间或附加条件的复杂问题走普通工具循环。

普通检索已返回论文时，展示前核对模型的工具状态声明。模型把整理阶段理解为搜索不可用时，直接展示本轮论文链接，避免再次执行搜索。保留对相关性、全文获取和其他来源失败的真实限制说明。

## 谁决定，谁约束

| 决策点 | 规则 | 实现 |
| --- | --- | --- |
| 直接回答、检索、读证据、调用工具 | 模型依当前问题和上下文选择 | `agent/dialogue.py::gather` |
| 权限、参数、取消、预算 | 宿主校验后执行并保存回执 | `gather`、`web/tools.py::assistant_tools` |
| 代码操作核对 | 明确点名源文件的修改请求优先提供只读工具。承诺读取却未执行或只给出文本差异时，按阶段各至多补救一次原生调用。承诺和代码块不直接产生写入，仍需用户审阅 | `agent/dialogue.py`、`web/optimization.py` |
| 补写论文学习笔记 | 宿主核对原消息与逐字选段，保存到论文学习记录。只有已落库的笔记产生可打开的回执 | `manage_paper(record_note)`、`web/paper_clips.py` |
| 补全日程写入 | 当前用户明确要求添加日程，模型只承诺写入时，宿主限一次原生调用补救；周期日程保存为一组 | `agent/dialogue.py::gather`、`web/agenda.py::tools` |
| 指代和论文推荐 | 明确指向一篇已有论文且只索要链接时直接给原文。含追加问题的请求走原生工具循环。多篇并列且未指明时请用户指定 | `agent/continuity.py`、`agent/paper_recommendations.py` |
| 点名找论文 | 使用标题定向检索；首个来源未找到精确匹配时尝试现有网页检索。有可核实的原文才记为找到；检索交付状态独立于回答运行状态 | `agent/dialogue.py`、`agent/conversation.py` |
| 检索意图 | 引号内的指令只作为引用内容，明确要求不检索时不触发宿主的自动检索 | `agent/handoff.py`、`agent/dialogue.py` |
| 已检索但回答停在预告 | 普通回答与预算耗尽后的收束都检查最后一句。保留前面已答内容，仅用已有证据无工具补答一次。仍无结论时说明缺口，用户停止则立即结束 | `agent/handoff.py::pending_lookup`、`agent/dialogue.py::gather` |
| 无需继续调用工具 | 流式输出。需要收束时根据已取得的证据组织最终回答 | `agent/dialogue.py::gather`、`providers/dialogue.py::step` |
| 正文高亮 | 当前请求附带高亮格式约定。模型从自己的结论里选短语，普通回答和工具结束后的最终回答使用同一约定 | `agent/dialogue.py::_current_request` |
| 论文讲解排版 | 模型根据当前问题决定排版。单点追问直接回答，分多个主题的完整讲解用一级标题和二级小节，有助于理解顺序、分支或反馈的步骤用 Mermaid 示意。普通回答和工具结束后的最终回答使用同一系统约定，用户指定格式优先 | `agent/dialogue.py::ANSWER_LAYOUT_POLICY` |
| 实验数字核对 | 用户问量化对比且已有数值证据时，先让模型从证据选择同一基线的一组原始数字。`compare_measurements` 在本机算逐项差值、所列任务的最大掉分、参数和耗时的降幅与剩余比例，耗时另给速度倍率。显示和保存之前，核对明确写成剩余比例的数字和最大掉分的比较对象。收束回答仍能读取计算结果 | `agent/metric_comparison.py`、`agent/evidence.py::answer_context` |
| 错误率与准确率对照 | 按评测口径批量提取基线和消融的原值，本机只对同组的模型逐对计算，并补齐问题中指定了起止值的同构对照。表格和正文的升降、百分点及相对变化共用同一组数。模型选排版，数字和胜负由本机核对后展示。缺列保留为空，草稿有未核对断言时先重写，仍未核对则展示已计算的结果 | `agent/rate_comparison.py`、`agent/dialogue.py::gather` |

```mermaid
flowchart TD
  A[冻结本轮设置和范围] --> B[组合消息 历史与有效证据]
  B --> C[调用当前模型]
  C --> D{模型返回工具调用?}
  D -->|无| F[流式回答和保存]
  D -->|有| E[宿主检查参数 权限 预算 取消]
  E --> G[执行并保存回执]
  G --> H{可继续调用?}
  H -->|可继续| C
  H -->|需收束| I[基于已有证据生成最终回答]
  I --> F
```

## 状态与中断

| 操作 | 用户看到的行为 | 实现 |
| --- | --- | --- |
| 停止 | 取消本轮，保留已有文字和实际回执，拒绝迟到工具 | `web/chat_runs.py`、`web/interruptions.py` |
| 继续回答 | 保持原回答并续写文本，使用仍有效的保存契约 | `agent/continuation.py` |
| 重新生成 | 复用原用户消息与仍有效的证据。已完成或结果未知的写动作不重做 | `agent/conversation.py`、`web/tool_effects.py` |
| 运行中补充 | 停止原回答，用补充后的请求开启新运行 | `web/interruptions.py`、`static/app.mjs` |
| 工具报错 | 保留先前证据，记录实际失败与本轮被暂停的入口 | `agent/dialogue.py` |

| 参数或约束 | 默认值与范围 | 实现 |
| --- | --- | --- |
| 检索、阅读和核对共享预算 | 默认 8 次，`LODESTAR_DIALOGUE_MAX_OPERATIONS` 范围 1–20 | `config.py`、`agent/dialogue.py::gather` |
| 对话截止时间 | 默认 360 秒，`LODESTAR_CONVERSATION_TIMEOUT` 范围 15–600 秒，流式心跳不重置。点点对话的连接最多等待 15 秒，读取使用对话预算，非对话调用仍使用独立超时。超时不自动重发 | `config.py`、`providers/dialogue.py` |
| 工具可用性 | 区分最初提供、仍可调用、本轮失败和本轮暂停。下一轮重新初始化 | `agent/dialogue.py` |
| 时间 | 本轮采用上海时间。历史相对日期绑定原消息，续写保留原回答的时间记录 | `time_context.py`、[上下文设计](context-design.md) |

## 副作用与结果

| 输出或动作 | 依据 | 验收 |
| --- | --- | --- |
| 写文件、发任务 | 宿主记录标识、状态与去重信息，结果未知时核对现场 | `test_runtime_receipts.py`、`test_task_handoff.py` |
| 执行命令 | 本次批准的命令和目录版本 | `test_local_work.py` |
| 来源、阅读深度与产物 | 真实来源、保留的片段和执行回执 | `test_dialogue.py`、`test_tool_failure_paths.py` |
| 回答后的追问 | 模型基于具体未决问题提出，宿主解析为可选项，界面只显示最新完整回答的有效选项 | `test_dialogue.py`、`web_followups.test.mjs` |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 对话工具向解释、新闻或任务交接流程提供上下文 | 首个有界 JSON 对象可以独立解析，保留摘要、日期和来源元数据。后续提示标签变化不改变数据契约。 |
| 模型声称已写入但没有成功回执 | 仅依据实际工具结果报告写入状态。 |
| 先问一篇论文的简单事实，再详细问一个以工作流为核心的基准 | 两次请求都可省略格式要求。短答直出，完整讲解可用一级标题和二级小节，流程图源自模型回答并由聊天页面渲染。 |
| 根据同一组论文实验结果比较多个任务、参数量和用时 | 限定比较的模型对及任务范围，最大掉分与同一基线的逐项差值一致。参数和耗时降幅以旧值为分母，耗时降幅与同等工作量下的速度倍率分别表达。 |
| 同一论文有多个基线、消融和两种评测协议 | 分别核对每种协议的模型组合。两个百分率直接相减用百分点，相对变化依据该对的基线。Top-1 与 Top-5 方向不同时分别表达，表格及正文不混用协议。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/time_context.py`、`lodestar/agent/conversation.py`、`lodestar/agent/dialogue.py`、`lodestar/agent/continuation.py`、`lodestar/agent/continuity.py`、`lodestar/agent/handoff.py`、`lodestar/agent/paper_recommendations.py`、`lodestar/web/chat_runs.py`、`lodestar/web/tool_effects.py`、`lodestar/web/interruptions.py`、`lodestar/web/tools.py`、`lodestar/providers/dialogue.py`、`lodestar/config.py`、`lodestar/web/static/app.mjs`、`lodestar/web/static/followups.mjs`、`lodestar/web/static/message-view.mjs` |
| 回归 | `tests/test_time_context.py`、`tests/test_dialogue.py`、`tests/test_dialogue_handoff.py`、`tests/test_paper_recommendations.py`、`tests/test_runtime_receipts.py`、`tests/test_task_handoff.py`、`tests/test_tool_failure_paths.py`、`tests/test_local_work.py`、`tests/web_followups.test.mjs` |

继续阅读：[上下文设计](context-design.md)、[本地工作](local-work-assistant.md)。

近期历史仅发送一次，另保留最后回复的结尾以解析简短追问。已在历史中出现的完整请求无需额外重复，工作状态与执行回执仅在交接区发送。较早请求按词组相关度补充，同时保留最初的三条约束来源。
