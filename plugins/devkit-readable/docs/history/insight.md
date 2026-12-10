# devkit-insight

> **历史文档**：这是插件 `devkit-insight` 并入 `devkit-readable` 1.0.0（2026-12-10）前的 README，原样保留作设计记录。现行行为、开关与命名以 [`devkit-readable` 的 README](../../README.md) 为准；文中的旧插件名、旧 skill 命名空间（如 `devkit-tool:show-me`）与落盘写 `vscode://` 链接等旧规则均已失效。

教学洞察附加件：在真正做了技术判断的地方给一个 ★ Insight 框。

**它可以和任何输出风格插件同时开着。** 这是它与官方 `explanatory-output-style` 的唯一区别，也是它存在的理由。

## 为什么不直接用 explanatory-output-style

官方那个插件注入的是一整套风格，其中一句是 `When providing insights, you may exceed typical length constraints`——它同时授权了「给洞察」和「可以写长」。所以它跟 `devkit-style-plain-talk` 的「一语中的、简单问题一两句答完」直接对撞，两个开着会打架，只能二选一。

本插件把「给洞察」这一件事单独摘出来，不带任何长度授权、不规定用段落还是列表。于是：

| 组合 | 效果 |
|---|---|
| 只开 `devkit-insight` | 默认风格 + 洞察框 |
| `plain-talk` + `devkit-insight` | 说人话 + 洞察框（干练答案，技术判断处补一个框） |
| `devkit-style-adhd` + `devkit-insight` | ADHD 风格 + 洞察框 |
| `explanatory-output-style` + 本插件 | **不要这么用**，两份洞察规则重复 |

## 什么时候会给洞察框

注入文本要求两条同时满足：本轮真的做了非平凡的技术判断，且其中有**这个代码库特有**的门道。纯问答、状态汇报、执行命令、调格式一律不给。

这条触发条件是本仓补充的。官方原文写的是 `before and after writing code, always provide brief educational explanations`——`always` 在问答类轮次里会塞出无意义的洞察框，所以这里收窄了。

## 与 devkit-discipline 的关系

不冲突。`devkit-discipline` 管的是纪律（拍板材料要含哪些信息要素、引用要带行号、求真、简体中文），本插件只加一种额外输出形态，不碰那些要求。

## 维护约定

- 规则文本在 `style/insight.md`，`hooks/session-start.js` 只负责读出并注入；改完新会话生效。1.1.1 起由 bash + 内联 Python 改为 JS（`node` 调起），注入文本逐字不变。
- 注入走 `additionalContext`，纯注入零拦截，不受 `.claude/rules/project/hook-restraint.md` 的判据要求约束（见该文件「适用边界」节）。
- ★ Insight 的格式与「聚焦本代码库特有门道」两点取自官方 `explanatory-output-style`，出处见 `hooks/session-start.js` 文件头注释。
- 版本登记三处：本目录 `plugin.json` + 仓库两份 marketplace 清单，改完跑 `node scripts/check-versions.js`。
