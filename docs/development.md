# 开发约定

## 修改顺序

1. 从已保存的 [产品规格](agent-prd.md)或专题正文定位变更，核对实现入口和调用方。涉及行为变化时，以用户编辑的规则为实施依据。
2. 沿已有职责修改，保留权限、事务、取消、费用边界及真实回执；不将业务堆回 HTTP 或前端入口。
3. 按行为和风险验证，更新对应中文文档及索引关系。
4. 审阅差异和回归结果后，按篇登记已核对的版本。其他待对齐文档继续保留原基线。

实现以现有专题的规则和行为验收为依据，文件结构和算法可以调整。改完代码与回归后更新专题的实现映射，并执行 `python scripts/pack_design_implementation.py` 刷新重建基底。第三方资源和图片随文档资源包维护。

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
python scripts/check_engineering_docs.py --pending
python scripts/check_engineering_docs.py
python scripts/preflight_public_release.py
```

| 任务 | 入口 |
| --- | --- |
| 应用运行 | Python 服务与随包静态资源 |
| 前端回归 | Node 测试脚本 |
| Windows 持续集成 | Python 默认使用 UTF-8，确保中文检查结果可写入日志。隔离执行的重建脚本独立处理输出编码。 |
| 更新 Mermaid 或 KaTeX 产物 | `npm ci` 后执行 `npm run build:diagrams` 或 `npm run build:math`，生成的包和许可说明随改动更新 |

## 代码清理规则

无使用方的入口要连同路由、配置、资源和专属测试一起退休；被新页面替代的旧分支要移除。迁移、修订、真实执行记录和离线夹具不能只因名称陈旧删除。不要把 `workspace`、用户日志、真实产物或凭据提交到 Git。

文档按领域维护当前状态，不追加日期命名的交付流水账。过程记录留在 Git 或独立运行报告，当前文档中的未来能力必须明确标“未实现”。

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 查看一篇刚保存的行为变更 | 先定位实现和现有回归，验收后才更新核对记录。另一个待对齐规格持续可见。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/cli.py`、`lodestar/web/server.py`、`lodestar/web/chat_runs.py`、`pyproject.toml`、`package.json`、`.github/workflows/tests.yml`、`scripts/check_engineering_docs.py` |
| 回归 | `tests/test_web_dispatch.py`、`tests/test_runtime_initialization.py`、`tests/test_engineering_audit.py` |

继续阅读：[验证方法](validation.md)、[工程文档](engineering-design.md)。
