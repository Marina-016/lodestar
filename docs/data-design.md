# 数据库结构

## 数据存放

| 数据库 | 默认位置 | 职责 |
| --- | --- | --- |
| 应用数据库 | `workspace/web/web.db` | 对话、任务、项目、论文学习、记忆、日程及后台运行 |
| 工程文档修订库 | `workspace/web/engineering/revisions.db` | Markdown 保存版本与修改前快照 |
| CLI 研究库 | 由 CLI 运行配置指定 | 独立的研究与实验数据，通过对应 CLI 与实验报告查看 |

## 产品数据关系

| 产品对象 | 主要数据表 | 关系与写入边界 |
| --- | --- | --- |
| 对话与任务 | `web_items`、`conversations`、`messages`、`web_runs`、`web_events` | 会话关联对话消息，执行与事件保留运行过程 |
| 论文与归属 | `library_papers`、`library_paper_projects`、`paper_origins` | 论文可关联多个项目，并保留被收录的来源 |
| 论文学习 | `paper_study_state`、`paper_study_changes`、`paper_discussion_notes`、`paper_note_clips` | 当前学习状态和掌握程度保存在同一条状态记录，变更留痕。对话整理与选段整理进入学习记录，用户主动写下的笔记保存在学习状态记录中 |
| 日程 | `user_agenda` | 保存用户安排与变更状态 |
| 文档修订 | `engineering_revisions` | 按文档根目录、相对路径和时间定位版本 |

## 页面行为

| 操作 | 结果 |
| --- | --- |
| 打开「工程设计 → 数据库结构」 | 从当前应用连接的 SQLite 文件读取表、视图、字段、声明类型、默认值、主外键、索引与建表定义 |
| 切换数据库 | 下拉菜单同时显示数据库名称与文件名，并标记当前数据库；支持键盘选择 |
| 浏览表与视图 | 左侧目录支持按表名、字段或用途搜索；选中表后，表名下方显示一句用途说明 |
| 查看表结构 | 默认显示字段，按需切换外键、索引和 SQL；没有外键或索引时省略对应页签 |
| 查看引用关系 | 点击外键的引用表可跳转，目录同步定位该表 |
| 刷新结构 | 重新读取数据库元数据，反映已执行的迁移 |
| 编辑本文档 | 修改「数据表说明」并保存后，表详情同步显示新说明。数据规则按规格对齐流程通过代码和迁移实施 |
| 读取范围 | 接口 `GET /api/engineering-schema` 使用只读连接，返回 SQLite 元数据 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 打开工程设计中的数据库结构 | 能查到真实表、字段和约束。当前实例没有对应数据库时显示缺失状态。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/web/database_schema.py`、`lodestar/web/http_routes.py`、`lodestar/web/static/database-schema.mjs`、`lodestar/web/static/engineering.html`、`lodestar/web/static/engineering.mjs`、`lodestar/web/static/engineering.css` |
| 回归 | `tests/test_database_schema.py`、`tests/test_engineering.py`、`tests/web_database_schema.test.mjs` |

继续阅读：[论文数据规则](papers-design.md)、[工程文档](engineering-design.md)、[运行维护](operations.md)。

## 数据表说明

| 数据表 | 用途 |
| --- | --- |
| `agent_sessions` | 记录每个会话关联的用户、项目、任务和当前证据。 |
| `assistant_memories` | 保存 LOLO 的记忆条目、适用范围及保留状态。 |
| `assistant_memory_revisions` | 保存每条记忆的修订内容、操作和时间。 |
| `assistant_memory_sources` | 记录支持每条记忆的原始对话消息。 |
| `concepts` | 保存研究概念、已有认识、可信度和笔记。 |
| `concepts_fts` | 提供研究概念名称的全文检索。 |
| `concepts_fts_config` | 保存概念全文索引的配置。 |
| `concepts_fts_data` | 保存概念全文索引的数据块。 |
| `concepts_fts_docsize` | 记录每条概念索引条目的词元数量。 |
| `concepts_fts_idx` | 记录概念全文索引的数据块位置。 |
| `conversations` | 保存对话标题、创建时间和更新时间，供消息归属与续聊使用。 |
| `dialogue_working_state` | 保存对话中正在使用的目标、约束等信息及其来源。 |
| `eval_runs` | 保存评测用例的执行方式、评分和结果。 |
| `experiments` | 保存研究实验的假设、方案与观察结果。 |
| `feedback` | 保存用户对研究结果有用性及改进方向的反馈。 |
| `knowledge_updates` | 记录从研究结果提取的知识更新提案及依据。 |
| `learning_events` | 记录用户讨论、尝试或展示技术掌握程度的学习证据。 |
| `library_paper_projects` | 关联论文和项目，并保存论文在该项目中的优先级、相关性与标签。 |
| `library_papers` | 保存论文的题名、作者、发表信息、关键词和链接。 |
| `local_artifacts` | 保存本地任务产物的文件位置、快照、大小和状态。 |
| `local_commands` | 保存本地命令的用途、运行状态、输出和退出结果。 |
| `local_file_changes` | 记录本地文件改动的路径、差异和恢复所需的备份信息。 |
| `local_workspaces` | 保存会话或任务绑定的工作目录、访问模式和版本。 |
| `memory_reviews` | 记录对概念记忆的审核决定及审核前后的状态。 |
| `messages` | 保存每个会话中的消息角色、正文及相关元数据。 |
| `paper_candidate_assessments` | 保存候选论文阅读后的价值评估与结论。 |
| `paper_candidate_experiments` | 保存候选论文的实验结果及产物位置。 |
| `paper_candidate_investigations` | 保存候选论文的后续调查结果及报告位置。 |
| `paper_candidate_plans` | 保存根据候选论文的阅读与评估制定的后续方案。 |
| `paper_candidate_reads` | 记录候选论文的阅读结果和可追溯证据。 |
| `paper_discussion_notes` | 保存 LOLO 从论文学习对话整理的主题笔记及原消息关联。 |
| `paper_impact_cache` | 按来源缓存论文影响力数据及最近一次获取状态。 |
| `paper_index_messages` | 记录已扫描消息及其指纹，供论文来源索引增量更新。 |
| `paper_note_clips` | 保存用户选中的对话原文、LOLO 整理的笔记和整理状态。 |
| `paper_notebook_audits` | 保留论文笔记生成所用的上下文及来源，方便追溯。 |
| `paper_notebook_edits` | 保存用户编辑后的论文主题笔记和当前版本号。 |
| `paper_origins` | 记录论文从哪条消息、项目或入口收录。 |
| `paper_recommendations` | 保存推荐论文、命中条件及其收件箱状态。 |
| `paper_study_changes` | 记录论文学习状态、掌握程度和个人笔记的变更历史。 |
| `paper_favorites` | 本地个人收藏及收藏时间，独立于学习与掌握证据。 |
| `paper_study_state` | 保存每篇论文当前的学习状态、掌握程度和个人笔记。 |
| `paper_watch_runs` | 记录每次论文追踪的执行时间、状态及结果。 |
| `paper_watches` | 保存项目的论文追踪条件、频率和下次运行时间。 |
| `project_documents` | 保存项目文档的路径、标题及供检索使用的正文。 |
| `project_documents_fts` | 提供项目文档的路径、标题和正文全文检索。 |
| `project_documents_fts_config` | 保存项目文档全文索引的配置。 |
| `project_documents_fts_data` | 保存项目文档全文索引的数据块。 |
| `project_documents_fts_docsize` | 记录每篇项目文档索引条目的词元数量。 |
| `project_documents_fts_idx` | 记录项目文档全文索引的数据块位置。 |
| `projects` | 保存项目的基本资料、链接、说明和技术栈。 |
| `research_tasks` | 保存研究任务的目标、计划、查询和执行状态。 |
| `sources` | 保存研究任务引用的论文、网页及其来源信息。 |
| `trace_events` | 按发生顺序记录研究任务的执行轨迹。 |
| `user_agenda` | 保存日程标题、起止时间、备注、状态和可选周期规则。周期系列只存一条，在查询日期范围内展开。 |
| `web_background_settings` | 保存 LOLO 后台功能的开关。 |
| `web_events` | 保存一次对话运行期间产生的事件及其内容。 |
| `web_followups` | 记录运行中追问的内容、所关联的运行及处理状态。 |
| `web_items` | 保存主对话和任务入口的名称、设置、状态及会话关联。 |
| `web_migrations` | 记录已经执行的 Web 数据迁移，防止重复处理。 |
| `web_model_health` | 按服务、模型和请求类型保存最近一次可用性观测。 |
| `web_notes` | 保存会话或任务下的工作备注及编辑版本。 |
| `web_notifications` | 保存后台通知的内容、状态和已读标记。 |
| `web_plan_notes` | 保存项目实验方案的假设、步骤、观察与决策。 |
| `web_project_checkouts` | 保存项目绑定的本地 Git 检出目录。 |
| `web_project_files` | 保存导入项目文件的内容快照、来源提交及读取授权。 |
| `web_project_revisions` | 保存项目设置版本及允许模型读取项目说明的选项。 |
| `web_project_sources` | 保存项目关联的仓库、分支和 README 同步信息。 |
| `web_project_vaults` | 保存项目连接的本地笔记库位置和类型。 |
| `web_project_versions` | 记录项目仓库同步过的分支、提交和时间。 |
| `web_research_jobs` | 保存项目研究作业的参数、执行状态和结果。 |
| `web_runs` | 保存一次对话请求的运行状态、配置和结果。 |
| `web_tool_effects` | 记录同一条消息触发的工具写入结果，避免重试时重复执行。 |
| `engineering_revisions` | 保存工程设计文档的历史版本和修改前快照。 |

精读快照 `study_snapshots` 按论文和 arXiv 版本保存本地文本、摘要哈希、生成档案及提取时间。删除论文时级联删除快照。PDF 缓存独立保留。

项目档案 `project_briefs` 以项目和修订号防止旧页面覆盖。模块索引 `project_module_index` 按项目、路径和指纹复用，文件许可删除时清理。建议状态 `project_suggestion_reviews` 按项目与证据哈希隔离。
