# Lodestar · lolo 个人工作空间

面向学习与项目工作的本地 AI 助手：持续对话、研究论文、维护记忆与学习证据，在明确授权的目录中修改文件、执行检查和生成真实产物。

当前版本为 **0.5.0，本地单用户**。主入口是白色 Web 工作空间，默认地址 `http://127.0.0.1:8124/`。模型负责选择工具，宿主负责权限、范围、预算、运行状态和真实回执。

## 快速开始

Python 3.10+，在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m lodestar ui --port 8124 --no-browser
```

已有 `.env` 时保留原文件。在本机配置当前模型服务、端点和密钥；模板默认禁用真实模型调用。离线体验显式设置 `LODESTAR_LLM_MODE=mock`、`LODESTAR_SEARCH_MODE=mock`。打开页面和刷新不调用模型，浏览器不接收服务端密钥。

## 当前能力

| 工作面 | 可以做什么 | 设计说明 |
| --- | --- | --- |
| 主对话与任务 | 持续交流、任务委派、流式回答、停止和接续 | [对话 Harness](docs/dialogue-harness.md) |
| 论文研究 | 检索、收藏、阅读、引用、项目评估和订阅 | [论文与研究](docs/papers-design.md) |
| 记忆与学习 | 按个人、项目、任务维护事实、修订和学习证据 | [记忆设计](docs/memory-design.md) |
| 项目与本地工作 | Git 工作区、资料许可、目录读写、命令审批和产物 | [项目](docs/projects-design.md)、[本地工作](docs/local-work-assistant.md) |
| 工程设计 | 中文专题、流程图、编辑差异、修订和引用讨论 | [工程文档](docs/engineering-design.md) |
| 日程与小 lolo | 近期日程便签、运行姿态、Windows 桌面窗口 | [上下文](docs/context-design.md)、[小 lolo](docs/companion-design.md) |

例如：“结合这个项目，找出值得验证的论文方法；先给出证据与验证步骤。”需要改代码时先连接当前对话的工作目录，命令在执行前逐次批准。

## 系统与文档

```mermaid
flowchart LR
  A[当前消息与获准材料] --> B[有界上下文]
  B --> C[模型原生工具循环]
  C <--> D[研究 记忆 任务 本地工具]
  D --> E[真实回执与持久记录]
  C --> F[回答 引用与产物]
  E --> F
```

从[工程导览](docs/engineering-guide.md)开始；模块职责见[系统架构](docs/agent-architecture.md)，运行、备份和后台见[运行维护](docs/operations.md)，贡献约定见 [CLAUDE.md](CLAUDE.md)。工程页直接读取仓库 `docs`；修改文档不会自动执行设计。

文档以当前专题维护，每篇列出实现与回归入口。离线检查会提示链接、映射或核对摘要漂移；人工核对和相关回归完成后才登记基线。

```powershell
python -m unittest discover -s tests -q
node --test tests/web_*.test.mjs tests/local_work_ui.test.mjs
python scripts/check_engineering_docs.py
python scripts/preflight_public_release.py
```

Node 只用于静态资源构建和前端离线测试，主应用不需要 Node 服务。真实模型的语义验收与离线功能检查分别报告，方法见[验证方法](docs/validation.md)。

## 数据与使用边界

Web 默认数据位于 `workspace/web`，核心库为 `web.db`，与 CLI 研究数据库分开。已有库启动前自动创建完整性检查通过的 SQLite 快照；工程修订、真实产物和 Git 工作区另有文件，完整备份方式见运行维护。清理设计文档不删除用户聊天、记忆、修订库和运行数据。

个人事实可跨任务共享，项目事实仅同项目，任务备注保持局部。后台读过论文不等于用户掌握。修改、停用或遗忘会更新后续上下文边界，可见历史保留；遗忘不撤回云端已收到的信息，也不删除旧备份。

项目登记、文件外发许可、当前对话目录权限和命令批准分别管理。文件工具拒绝越界和凭据路径；批准的命令不是操作系统沙箱。建议、实际执行、实验结果与采用决定分别保存。

服务只监听本机，没有公网账号和多租户隔离。论文订阅后台检查默认关闭，不调用模型；日程尚无闹钟投递。外部搜索与模型额度以实际服务为准，本地预算不保证云端零费用，不自动切换收费服务或模型。

旧橙色回放 UI、专用对话适配及 Vercel 回放入口已退休；仍在使用的 CLI 研究、实验、离线夹具及数据迁移保留。版本变化见[更新记录](CHANGELOG.md)。

Apache-2.0，详见 [LICENSE](LICENSE)。
