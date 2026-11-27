# 小 lolo

核对日期：2026-11-23。本文描述当前实现；未实现的部分单独列出。

## 两种形态

页面中的头像与小 lolo 使用随包静态素材；Windows 桌面小 lolo 是独立本地窗口，通过已有 .NET Framework 编译器构建，不另启模型。

```mermaid
flowchart LR
  A[当前运行的粗粒度状态] --> B[本机状态接口]
  B --> C[页面小 lolo]
  B --> D[Windows 桌面窗口]
  E[用户选择服装 大小 动画] --> D
```

状态接口只提供姿态及运行状态，不暴露用户问题和回答正文。思考、阅读、书写姿态是反馈，不是研究质量或完成程度证明。

## 使用与限制

`python -m lodestar companion --port 8124` 打开桌面窗口；`--skin pajamas` 或 `--skin maid` 选择已有服装，`--size` 为 64–320 px，`--no-motion` 关闭动画，`--stop` 关闭窗口。

桌面设置只包含服装、大小和动画，不提供任意资源路径或执行参数。构建缓存位于当前工作空间的 `desktop-companion`，按源码摘要区分；构建失败保留本地日志，不把编译器文本发送给模型。其他平台仍可使用页面小 lolo，当前没有独立桌面实现。

头像和服装素材、编译缓存、姿态事件与用户学习记录分别维护，不因为展示了“阅读”就生成学习掌握事实。

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/desktop/__init__.py`、`lodestar/desktop/LoloDesktop.cs`、`lodestar/web/static/companion.mjs`、`lodestar/web/http_routes.py` |
| 回归 | `tests/test_desktop_companion.py`、`tests/web_companion.test.mjs` |

继续阅读：[交互设计](ui-design.md)。
