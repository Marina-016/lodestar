# 小 lolo

桌面小 lolo 的可执行文件、窗口、设置和托盘使用与网页一致的 浅紫圆角底的无限沙漏。更新 lodestar.ico 后，下次启动会自动重建桌面陪伴程序。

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

| 能力或设置 | 当前值 |
| --- | --- |
| 开启窗口 | `python -m lodestar companion --port 8124` |
| 服装 | `--skin pajamas` 或 `--skin maid` |
| 大小 | `--size`，64–320 px |
| 动画与关闭 | `--no-motion`、`--stop` |
| 桌面支持 | Windows 独立窗口，编译缓存放在 `desktop-companion`，按源码摘要区分 |
| 其他平台 | 浏览器使用页面小 lolo |
| 页面自动大小 | 常规桌面空间最小 104 px，窄桌面窗口最小 88 px，最高 112 px。空间不足时优先留出输入区 |
| 状态 | 本机接口提供姿态、粗粒度运行状态和桌面支持标记。编译日志保留本地 |

## 行为验收

| 输入或场景 | 可观察结果 |
| --- | --- |
| 切换小 LOLO 皮肤并停止桌面实例 | 皮肤资源随安装可用。停止只针对该实例，工作空间仍可访问。 |

## 对应实现与验证

| 项目 | 入口 |
| --- | --- |
| 实现 | `lodestar/desktop/__init__.py`、`lodestar/desktop/LoloDesktop.cs`、`lodestar/web/static/companion.mjs`、`lodestar/web/http_routes.py` |
| 回归 | `tests/test_desktop_companion.py`、`tests/web_companion.test.mjs` |

继续阅读：[交互设计](ui-design.md)。
