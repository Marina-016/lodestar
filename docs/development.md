# 开发约定

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 修改顺序

1. 找到对应专题，核对实现入口和当前调用方；先区分主对话、CLI 研究、实验夹具和数据迁移。
2. 沿已有职责修改，保留权限、事务、取消、费用边界及真实回执；不将业务堆回 HTTP 或前端入口。
3. 按行为和风险验证，更新对应中文文档及索引关系。
4. 审阅差异后登记核对基线，再运行文档检查与必要回归。

```mermaid
flowchart LR
  A[需求与现状] --> B[定位模块和调用方]
  B --> C[修改实现]
  C --> D[行为验证]
  D --> E[更新设计及映射]
  E --> F[人工核对后登记基线]
  F --> G[离线检查与交付]
```

## 模块边界

后端职责见[系统架构](agent-architecture.md)；前端 `app.mjs` 是聊天状态唯一拥有者，设置、上下文、渲染和本地工作各自通过明确接口协作。不要为了缩短文件引入隐式全局状态或通用框架。

普通对话保持原生工具循环，不新增固定研究阶段或宽泛关键词路由。不引入 LangChain / LangGraph 编排。`agent/loop.py`、实验执行器、演示数据夹具和迁移均有当前用途；删除前必须核对真实调用方。

## 开发命令

```powershell
python -m unittest discover -s tests -q
node --test tests/web_*.test.mjs tests/local_work_ui.test.mjs
python scripts/check_engineering_docs.py
python scripts/preflight_public_release.py
```

主应用不依赖 Node 服务；Node 只用于离线测试及 Mermaid / KaTeX 静态资源构建。修改相关依赖后执行 `npm ci` 和 `npm run build:diagrams` / `npm run build:math`，提交需要的本地构建产物及许可说明，不手改压缩包。实际脚本名称以 `package.json` 为准。

## 代码清理规则

无使用方的入口要连同路由、配置、资源和专属测试一起退休；被新页面替代的旧分支要移除。迁移、修订、真实执行记录和离线夹具不能只因名称陈旧删除。不要把 `workspace`、用户日志、真实产物或凭据提交到 Git。

文档按领域维护当前状态，不追加日期命名的交付流水账。过程记录留在 Git 或独立运行报告，当前文档中的未来能力必须明确标“未实现”。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/chat_runs.py`、`pyproject.toml`、`package.json`、`.github/workflows/tests.yml`、`scripts/check_engineering_docs.py` |
| 回归 | `tests/test_web_dispatch.py`、`tests/test_runtime_initialization.py`、`tests/test_engineering_audit.py` |

继续阅读：[验证方法](validation.md)、[工程文档](engineering-design.md)。
