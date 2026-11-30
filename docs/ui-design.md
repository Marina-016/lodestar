# 交互设计

核对日期：2026-11-25。本文描述当前实现；未实现的部分单独列出。

## 页面与入口

| 页面 | 入口 | 主要职责 |
| --- | --- | --- |
| 主对话和任务 | `/` | 连续交流、运行、来源与工作目录 |
| 论文 | `/papers` | 收藏、学习状态与证据 |
| 项目 | `/projects` | 目标、关联任务和工作区 |
| 记忆 | `/memory` | 个人、项目及任务事实管理 |
| 工程设计 | `/engineering` | 设计目录、阅读、编辑与讨论 |
| 研究收件箱 | `/research` | 项目候选、订阅与显式研究操作 |
| 历史检索 | `/history` | 找回保留的原始消息 |

导航统一由服务端生成，只有一个当前目的地标记。工程设计放在侧栏底部的「更多」中，进入工程设计页面时自动展开该入口。页面加载前恢复侧栏偏好，展开或收起时使用既有合成层动画，避免宽度逐帧重排带来的残留与跳动。移动端导航和文档目录分别控制。

论文详情在各宽度下独立呈现；项目与记忆在窄屏下使用列表/详情切换：选择后直接进入详情，返回时恢复列表原来的位置，不把详情接在几十条列表后面。论文链接保留所选 ID，刷新后仍能打开详情。

论文详情分为“学习记录”和“论文资料”。学习记录顶部显示学习状态、掌握程度和最近学习日期，状态与自评按需展开。主题笔记默认收起，标出最近讨论与待厘清状态，学习依据可展开查看。资料页集中显示书目信息、关键词和项目，可复制引用，引用指标按需查询。 对话内提供学习记录回执和失败重试。论文笔记支持本机草稿恢复和原文摘录，列表的「待厘清」可直达需要复习的主题。保存和刷新保留当前页签与未提交草稿，比较表只在内部横向滚动，操作按钮不悬浮遮挡正文。完整用户路径及状态规则见[论文与研究](papers-design.md)。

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

该图表示用户看到的主要状态，具体运行状态和命令状态仍分别保存。任务切换保留草稿、参考和滚动，不把上一任务的迟到结果写入当前任务。

回答菜单使用对齐的单行“重新生成”和“删除回答”，普通操作不附重复说明。错误、执行授权、范围改变等影响决定的信息就地显示。消息显示日期和时间；主对话间隔达到两小时，展示包含日期与时间的对话分隔，打开页面跨过该边界时也会更新。

来源、上下文依据、设置和工作目录以明确入口打开。等待中以简短文案显示当前阶段，失败时说明可采取的操作，技术代码和原始报错留在运行记录中。停止始终可用，较长请求超过五分钟才提示等待处理。回答下方用单个入口直达已保存的论文笔记或阅读进度，失败时原位提供再次尝试。

输入区默认保留两行文字高度，收紧外层留白；超过两行后随输入和自动换行增高，删短或发送后收回。上限为 190 px 且不超过视口高度的 30%，超出时在输入区内滚动。切换聊天宽度或侧栏后重新测量，恢复长草稿时也按内容调整。

## 术语解释

选词解释绑定当前对话、回答和所选词，使用该回答的有界段落作为上下文；本地词表命中时直接展示，否则使用当前配置模型的一次短请求，不另外搜索，也不写入聊天或记忆。

产品名和普通词不应展示模型附加的“缩写全称”。例如 Tesseract 的目标名称正确时，即使模型额外填写 `full_name`，宿主也只忽略该字段，保留解释、例子和已允许的中文名称；流式展示使用同样规则。真正返回其他选词、其他回答或其他对话的结果仍不可展示或缓存。模型返回不一致时提示重试，不把问题一概归因于用户选错词。

## 工程目录

核心五篇固定置顶：导览、架构、Harness、记忆、上下文；其余按专题折叠。短名称用于导航，完整标题用于正文。搜索展开匹配组，退出搜索恢复原展开选择；选中文档保持可见，目录自身滚动，不带走搜索框。

文档编辑保留逐文件草稿，保存前预览差异；页面操作与 Markdown 内容分别显示。更多细节见[工程文档](engineering-design.md)。

## 检索状态

检索诊断仅在工程设计的顶栏显示。打开页面或回到前台时自动检测 arXiv，近期结果、多个标签页与冷却共用，详见[检索与证据](retrieval-reliability.md)。工程页状态圆点配合文字，点击查看最近记录、错误原因、耗时及冷却倒计时，支持 Escape 和点击外部关闭。「更新记录」仅重读本地观测。无记录、过期记录及离线模式采用中性色，未经实际成功请求不显示恢复。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/navigation.py`、`lodestar/web/static/navigation.mjs`、`lodestar/web/static/app.mjs`、`lodestar/web/static/message-view.mjs`、`lodestar/web/static/response-ui.mjs`、`lodestar/web/static/model-settings.mjs`、`lodestar/web/static/index.html`、`lodestar/web/static/actions.mjs`、`lodestar/web/static/appearance.js`、`lodestar/web/static/engineering.mjs`、`lodestar/web/static/style.css`、`lodestar/web/term_help.py`、`lodestar/web/static/term-help.mjs`、`lodestar/web/static/retrieval-status.mjs` |
| 回归 | `tests/test_web_navigation.py`、`tests/web_navigation.test.mjs`、`tests/web_actions.test.mjs`、`tests/web_response_ui.test.mjs`、`tests/web_message_view.test.mjs`、`tests/web_engineering.test.mjs`、`tests/web_timeline.test.mjs`、`tests/web_composer.test.mjs`、`tests/web_drafts.test.mjs`、`tests/test_term_help.py`、`tests/web_term_help.test.mjs`、`tests/retrieval_status_ui.test.mjs` |

继续阅读：[工程文档](engineering-design.md)、[小 lolo](companion-design.md)。
