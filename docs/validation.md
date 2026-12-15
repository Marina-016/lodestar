# 验证方法

## 三种结论分别报告

| 验证 | 能说明 | 不能说明 |
| --- | --- | --- |
| 离线单元与集成 | 状态、范围、预算、执行、序列化和错误行为 | 真实模型研究质量 |
| 隔离 HTTP 与浏览器 | 页面操作、草稿、引用、渲染及本机接口 | 所有网络和设备都正常 |
| 真实模型与公开来源 | 当前配置在给定样本上的语义表现 | 任意任务可靠、论文已复现 |

```mermaid
flowchart TD
  A[变更行为与风险] --> B[相关离线回归]
  B --> C{涉及界面或 HTTP?}
  C -->|是| D[隔离数据库与实际交互]
  C -->|否| E[审阅证据与限制]
  D --> E
  E --> F{需要真实语义验收?}
  F -->|是| G[既有授权与累计账本内测试]
  F -->|否| H[报告离线结论]
  G --> I[人工核对来源与答案]
```

## 可重复执行

```powershell
python -m unittest discover -s tests -q
node --test tests/web_*.test.mjs tests/local_work_ui.test.mjs
python scripts/check_engineering_docs.py
python -X utf8 -m scripts.eval_workspace --scenario quality
```

| 验收程序 | 输入与输出 |
| --- | --- |
| `eval_workspace` | 全新数据目录，默认使用离线模型 |
| `quality` | 固定工具、对话时钟及证据核对时间，经过搜索、阅读、发表查询和 HTTP 持久化 |
| 样本与评分 | 标出合成 QF-1 或公开论文快照，参考答案只用于验收 |
| 选项 | `--help` |

## 人工验收卡

| 场景 | 观察点 |
| --- | --- |
| 连续论文追问 | 指代一致；摘要与正文区分；引用真实；不凑固定报告 |
| 项目建议 | 明确条件、成本、未知点和可验证步骤；不自动采用 |
| 学习与记忆纠正 | 讨论不等于掌握；停用后旧事实不回流；跨项目不泄漏 |
| 本地工作 | 权限与版本冲突准确；命令逐次批准；产物确实存在；停止后无迟到动作 |
| 多任务与草稿 | 切换不串写、不丢草稿；模型设置按运行快照保存 |
| 工程文档 | 编辑冲突保留草稿；保存后的正文进入待对齐；登记单篇保留其他待对齐正文；后续编辑使旧版本的登记失效 |

真实请求含重试累计计数，遇额度错误停止，不自动更换模型或计费方式。离线通过、字数、非空、绿色回归和模型自评都不能代替人工研究质量判断。

遇失败记录复现条件和真实原因，特别区分 Windows 文件占用、WMI、回环网络限制与产品错误；不靠删除断言、忽略异常或反复重跑宣称通过。

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 由同一文档包在空目录重建 | 离线启动并通过 Python、Node 回归。算法和源码排版可以改变，行为预期需要一致。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `scripts/eval_workspace.py`、`scripts/eval_dialogue.py`、`scripts/quality_fixtures.py`、`scripts/quality_fixture_model.py`、`scripts/public_paper_fixtures.py`、`scripts/preflight_public_release.py`、`scripts/check_engineering_docs.py` |
| 回归 | `tests/test_quality_acceptance.py`、`tests/test_public_quality.py`、`tests/test_quality_fixtures.py`、`tests/test_local_work.py`、`tests/test_engineering_audit.py` |

继续阅读：[开发约定](development.md)、[模型与服务](models-and-providers.md)。
