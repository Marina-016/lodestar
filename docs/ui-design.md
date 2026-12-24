# 交互设计

## 页面与入口

| 页面 | 入口 | 主要职责 |
| --- | --- | --- |
| 主对话和任务 | `/` | 连续交流、运行、来源与工作目录 |
| 日程 | `/agenda` | 默认显示整月，可切换周视图。选择日期即可查看或编辑当天日程 |
| 论文 | `/papers` | 论文库、发现、收藏和 arXiv 检索，保留学习状态筛选 |
| 项目 | `/projects` | 项目概览、工程设计、关联论文、实验记录与文件变更 |
| 知识 | `/memory` | 知识点、学习记录、笔记和原有各类记忆 |
| 工程设计 | `/engineering` | 产品规格、设计文档、编辑与代码对齐 |
| 数据库结构 | `/engineering?doc=data-design.md` | 左侧搜索并选择表，右侧显示用途说明，用页签查看字段、外键、索引和 SQL；窄屏上下排列 |
| 论文 · 发现 | `/research` | 汇集对话、学习和推荐中的论文，按项目管理候选、订阅与适用性评估 |
| 历史检索 | `/history` | 找回保留的原始消息 |

| 交互 | 当前规则 |
| --- | --- |
| 全局导航 | 服务端统一生成当前入口。四个一级入口是对话、论文、项目、知识。项目内进入工程设计，论文内进入发现，底部保留日程与设置。子页面共用内容最大宽度与左右留白。工程设计保留工作空间侧栏和收起偏好，顶栏独立收放文档目录 |
| 窄屏工程设计 | 顶栏提供「文档目录」，打开文档后返回正文。工作空间导航由统一菜单打开 |
| 移动导航 | 打开侧栏后键盘焦点留在侧栏内，关闭后返回导航按钮 |
| 搜索 | Ctrl+K 或 ⌘K 打开本地检索。按方向键选择、回车打开。仅查询本地资料与消息，未发送内容不入索引 |
| 对话 | 顶栏可确认切换项目。长对话先渲染最近 60 条，点击加载更早内容。指定消息深链直接定位，执行回执可折叠 |
| 设置 | 全部工作区用同一原生对话框，支持 Ctrl/Cmd + 逗号、方向键与 Escape。外观、聊天样式和小 lolo 偏好即时生效；模型与推理按对话保存，切页保留草稿，关闭放弃未保存的更改。非对话页优先使用链接指定的任务，再取最近对话，读取配置无需聊天或记忆。点点使用已配置的模型列表。 |
| 任务与日程 | 任务与归档入口共用可滚动区域。主对话中只有归档任务时仅显示归档入口，日程便签保持独立 |
| arXiv 查找 | 对话与论文共用搜索窗口。宽屏最大宽度 1080 px，摘要字号 16 px。结果独立滚动，搜索栏保持可见 |
| 外观 | 加载前恢复侧栏偏好和主题色；对话、论文笔记和工程表格的表头及重点边框随主题更新；标签页、侧栏和欢迎页使用版本化的浅紫圆角底的无限沙漏标志。侧栏图标为 26 px，内部沙漏高约 17 px。空白对话以输入框为中心，下方提供「找 arXiv 论文」「学习记录」「改进项目」。已有消息时在输入框工具栏找论文。实际读到 arXiv 内容后，回答上方展示原文链接，区分正文片段和仅摘要。审阅差异时可放大查看，审批期间小 lolo 自动避让 |
| 论文详情 | 各宽度独立呈现，链接保留论文 ID。学习记录与论文资料各用独立页签 |
| 窄屏项目和记忆 | 列表与详情切换，返回时恢复列表位置 |
| 日程入口 | 一级导航打开日程独立页。日历默认显示整月，宽屏把当天安排放在日历旁边，窄屏放在下方。切换月、周视图时保留所选日期。对话便签和回执直达对应日期或安排。刷新保留日期、视图和编辑目标；新增和编辑在页面内完成 |
| 月历标题 | 有安排的日期直接显示最多两个日程标题。月历和当天列表均按开始时间从早到晚排列，只填日期的安排排在最后。已填写的开始时间显示在标题前，跨日安排只在开始当天显示该时间。超出时标出剩余数量，长标题悬停可看完整。点击日期查看当日列表，列表较长时可继续加载 |
| 跨天与周期日程 | 月历将跨天安排画成连续条，跨周续接时沿用同一条安排，整个月历只在第一个可见片段显示标题。点覆盖的任意日期都可查看。周期日程按日期展开，编辑表单标明整组范围 |
| 项目与代码入口 | 收件箱能返回当前项目，项目可直达对应收件箱。工程设计的「关联文档与代码」可只读预览已登记的实现与测试文件 |
| 论文编辑与回顾 | 保留页签、草稿和学习来源，比较表在自身容器滚动。见[论文与研究](papers-design.md) |

## 对话反馈

```mermaid
stateDiagram-v2
  [*] --> 草稿
  草稿 --> 运行中: 发送
  运行中 --> 已完成: 收到最终结果
  运行中 --> 已停止: 停止
  运行中 --> 待确认: 申请命令
  待确认 --> 运行中: 批准或拒绝后接续
  已停止 --> 运行中: 继续回答
  已完成 --> 运行中: 重新生成
```

| 区域 | 规则 |
| --- | --- |
| 任务切换 | 保留本任务的草稿、参考和滚动位置；隔离其他任务迟到的结果 |
| 刷新页面 | 工作空间各页右上角直接重新打开当前页面。对话加载中暂不显示欢迎页，刷新时保留草稿和进行中的回答。临时连接失败保留当前对话，任务已不存在时回到主对话 |
| 回答菜单 | 重新生成与删除回答放在「更多回答操作」中；错误、授权请求和范围变化在对应位置显示 |
| 消息间距 | 收紧对话轮次、气泡内边距、正文段落和回答操作区，保持主要正文易读 |
| 消息时间 | 消息时间默认隐藏，悬停或键盘聚焦时显示。主对话间隔达到两小时保留分隔线，分隔日期也在悬停或聚焦时显示 |
| 等待与停止 | 显示当前阶段和可采取的操作；超过五分钟提示等待处理 |
| 思考过程 | 等待卡片与正文同宽，思考区最多显示四行。合并多余空行并平滑跟随底部，手动上翻时保留位置；正文开始、停止或运行结束时清除思考文本 |
| 正文输出 | 网络批次拆成短步显示，成功结束后先播完剩余文字，再呈现完整的回答和操作 |
| 回复版式 | 短到中等长度的普通文字用紧凑气泡。较长或带标题、表格、流程图和代码块的回复用正文版式，左侧与助手头像对齐。正文和图表随对话宽度展开，短气泡按内容自适应。窄屏保留两侧对话边距，收紧标题间距和图表内边距，宽流程图可在图内横向滚动。流式文字在版式未确定时直接显示，完整内容符合气泡条件时才显示气泡，气泡不因后续逐字呈现而消失。标题开头的 Markdown 标记等到标题文字出现再显示。等待与错误提示沿用独立状态 |
| 正文高亮 | LOLO 在解释、比较、判断和汇报结果时自行挑选关键结论、原因或限制，用 `==关键短语==` 做主题色高亮。短回答通常标一处，加粗用于标题或标签。历史回答和带高亮的论文笔记沿用同一呈现方式 |
| 学习回执 | 写入后可打开论文或主题，失败可在原回复下重试 |
| 输入区 | 默认两行，随内容增高，最大 190 px 且不超过视口 30%，超出后在输入区滚动 |

## 术语解释

| 操作 | 行为 | 实现 |
| --- | --- | --- |
| 引用选段 | 将选段加入当前草稿，保留普通选段里的粗体。展开参考文本可编辑源文，用「加粗」或 Ctrl+B 切换，收起预览和发送后均显示粗体。参考文本中的 HTML、链接和代码保持纯文本，选词解释和摘录仍用原选段 | `static/quote.mjs`、`static/composer.mjs` |
| 记录选段 | 唯一明确论文直接整理，多篇或来源不明时让用户选择。整理结果进入学习记录 | `static/paper-excerpts.mjs`、`web/paper_clips.py` |
| 解释术语 | 优先本地词表；需要模型时复用当前配置和有界段落 | `static/term-help.mjs`、`web/term_help.py` |
| 接收解释 | 校验选词、回答及会话。产品名和普通词隐藏多余缩写全称。失败时提供重试 | `static/term-help.mjs`、`web/term_help.py` |
| 展示追问 | 最新完整回答可展示模型的具体未决问题，通用句不显示。点击发送完整问题，已有输入草稿时保留 | `static/message-view.mjs`、`static/followups.mjs`、`static/app.mjs` |

## 工程目录

| 场景 | 行为 |
| --- | --- |
| 默认入口 | 产品规格 |
| 核心文档 | 产品规格、工程导览、系统架构、对话 Harness、记忆设计、上下文设计，共六篇 |
| 专题导航 | 其他文档按专题折叠。搜索展开匹配组；退出搜索恢复原展开选择 |
| 编辑 | 草稿按文档保留，保存前预览差异 |
| 保存后 | 普通正文变更标记「待对齐」，可复制对齐任务。结构化参数修改显示文档与生成文件差异，确认后同步参数 |

版本和核对规则见[工程文档](engineering-design.md)。

## 检索状态

| 入口 | 行为 |
| --- | --- |
| 对话与论文顶栏 | 查看 arXiv 简要状态，点击「检查状态」可发起探测 |
| 工程设计顶栏 | 展示最近观测、错误原因、耗时与冷却倒计时，「更新记录」只读取本地记录 |
| 页面打开或回到前台 | 自动判断是否需要检测，同一服务的标签页复用近期观测 |
| 无记录、记录过期、离线 | 采用中性色，展示当前实际状态 |

条件和刷新间隔见[检索与证据](retrieval-reliability.md)。

## 实现导航

| 场景 | 数据流 |
| --- | --- |
| 月历日期格的标题与顺序 | `agenda-page.mjs` 的 `renderCalendar` 使用接口的 `previews[day].singles`。完整和截断月份都使用服务端预览；旧服务没有预览时使用本地列表。`agenda.py` 的 `catalog` 构建预览，`_calendar_previews` 通过 `_month_single_order` 决定日期格单日日程排序。月历标题和当天完整列表是独立的排序位置 |
| 当天完整列表 | `agenda.mjs` 的 `agendaRows` 使用 `agendaDayEntries` 排序。后端按日期查询的 `items` 也使用当天排序规则。只改月历标题时须保持当天列表顺序 |
| 验证日程排序 | `tests/test_calendar.py` 覆盖分页预览与当天结果。改月历的一条排序规则时，检查完整和截断两种月份响应，以及当日列表顺序 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 在月历选中跨天日程中间一天，再切到工程设计 | 当天列表包含该日程；工程目录进入可读专题，源码与回归保留关联。 |
| 引用内的粗体跨行，或选中回答中的粗体加入参考文本 | 同一段内跨行的成对 `**` 标记正常加粗。收起和重新打开草稿后仍能看到强调，展开可修改标记。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/static/settings.html`、`lodestar/web/static/settings.css`、`lodestar/web/navigation.py`、`lodestar/web/static/navigation.mjs`、`lodestar/web/static/workspace.mjs`、`lodestar/web/static/app.mjs`、`lodestar/web/static/message-view.mjs`、`lodestar/web/static/response-ui.mjs`、`lodestar/web/static/model-settings.mjs`、`lodestar/web/static/index.html`、`lodestar/web/static/actions.mjs`、`lodestar/web/static/appearance.js`、`lodestar/web/static/engineering.mjs`、`lodestar/web/static/style.css`、`lodestar/web/term_help.py`、`lodestar/web/static/term-help.mjs`、`lodestar/web/static/retrieval-status.mjs`、`lodestar/web/static/quote.mjs`、`lodestar/web/static/paper-excerpts.mjs`、`lodestar/web/paper_clips.py`、`lodestar/web/static/composer.mjs`、`lodestar/web/static/markdown.mjs` |
| 回归 | `tests/test_web_navigation.py`、`tests/web_navigation.test.mjs`、`tests/web_actions.test.mjs`、`tests/web_response_ui.test.mjs`、`tests/web_message_view.test.mjs`、`tests/web_engineering.test.mjs`、`tests/web_timeline.test.mjs`、`tests/web_composer.test.mjs`、`tests/web_drafts.test.mjs`、`tests/test_term_help.py`、`tests/web_term_help.test.mjs`、`tests/retrieval_status_ui.test.mjs`、`tests/web_quote.test.mjs` |
| 日程页及便签 | `lodestar/web/static/agenda.html`、`lodestar/web/static/agenda-page.mjs`、`lodestar/web/static/agenda.mjs`、`lodestar/web/static/agenda.css`、`lodestar/web/agenda.py`、`tests/web_agenda.test.mjs`、`tests/test_calendar.py` |

继续阅读：[工程文档](engineering-design.md)、[小 lolo](companion-design.md)。
