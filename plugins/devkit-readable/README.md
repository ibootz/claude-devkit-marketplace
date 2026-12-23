# devkit-readable — 让 AI 的输出更容易读

**版本**：2.3.0
**作者**：zhangq
**许可证**：MIT（`skills/excalidraw-diagram` 移植自上游 MIT 项目，见 [历史 · excalidraw-diagram](docs/history/excalidraw-diagram.md#许可)）

AI 的回复里常有三类阅读障碍：提到的文件点不动、引用别处章节只写个编号、该画图的地方用散文硬讲。
本插件把这三件事合在一处管：每轮注入「文件链接与章节引用」规约，会话开始时注入洞察框规则，另带四个画图技能。

2026-12-10 由五个插件与 `devkit-tool` 的两个技能合并而来，合并前的设计记录见文末「历史」。

---

## 装了之后会发生什么

| 时机 | 做什么 | 关闭开关 |
|---|---|---|
| 每轮用户提交、每个子代理启动 | 注入「文件链接与章节引用」规约：对话正文里提到本机文件写成可点击链接，引用别处章节要带标题、提要与链接，落盘 md 一律写相对路径 | `CLICKABLE_PATHS=off` 去掉文件链接部分；`READABLE_CITATIONS=off` 去掉章节引用部分；两个都关则不注入 |
| 会话开始（含 compact 后） | 注入洞察框规则：做了非平凡技术判断、且有本项目特有的门道时，多给一个 ★ Insight 框 | `DEVKIT_INSIGHT=0` |
| 会话开始（仅 Windows） | 检查终端是否支持超链接，不支持时提示怎么配 | `CLICKABLE_PATHS_HYPERLINK_CHECK=off` |
| AI 调 `svg-diagram` / `excalidraw-diagram` 之前 | 画图闸：本会话没调过 `diagram-types` 定图型时拦下这次出图 | `DEVKIT_DIAGRAM_GATE=off` |

开关取值 `off`、`0`、`false` 都算关闭（不分大小写），在启动 Claude Code 的 shell 里设置，新会话生效。

**为什么每轮注入、子代理也注入**：写回复的是主会话，写文档、回执的常是子代理；`UserPromptSubmit` 只到得了主会话，所以同一脚本另挂 `SubagentStart`。

**链接形态按宿主自动选**：macOS 与 Linux 终端写 `file://` 绝对路径加 `#行号`，Windows 写 `vscode://file/…:行号`，VS Code 侧边栏扩展写工作区相对路径，Codex 写 inline code 路径。
落盘 md 不跟宿主变，一律写相对 md 所在目录的路径，换台机器、推到远端都能打开。
macOS + iTerm2 要先配一步才能点开，见 [历史 · clickable-paths「安装后必须配这一步」](docs/history/clickable-paths.md#安装后必须配这一步只对-macos--iterm2-那一支)。

---

## 四个画图技能

| 技能 | 管什么 | 什么时候被调用 |
|---|---|---|
| `devkit-readable:show-me` | 按要讲的东西挑最小够用的视图（伪代码、调用树、文件树、对比表、时间线、SVG 图……），定好放正文、写进 md 还是做成 HTML，以及落在哪 | 用户说「画出来 / 图解一下 / show me」，或 `devkit-discipline` 每轮注入的画图规则命中 |
| `devkit-readable:diagram-types` | 从各行业的数百种图型里挑最贴切的一种，说清它为什么胜过次优候选 | 出成品图之前；用户问「该用什么图」 |
| `devkit-readable:svg-diagram` | 默认出图工具，按文档令牌渲染 SVG 或 PNG，支持九种布局和重叠、溢出检查 | `show-me` 判定要出成品图，或用户点名架构图、流程图、时序图等 |
| `devkit-readable:excalidraw-diagram` | 生成可在 excalidraw.com / Obsidian 里继续拖拽编辑的 `.excalidraw` 图，并渲染成 PNG 回看 | 用户点名 Excalidraw 或要能拖拽改的白板图 |

`gallery/` 里是 `svg-diagram` 九种布局的样例图，[分层架构样例图](gallery/layers.svg) 是其中一张。

### 画图闸

2026-12-10 用户拍板加这道闸（plugin-slim 决定记录 Q10=a）：`diagram-types` 此前从没被调用过，出图时直接默认画成架构图或流程图，错过了更贴切的图型；`show-me` 正文里「先定图型」的软约束没人照做。

判据只看三样确定信息，不读对话记录：

1. 这次 `Skill` 调用的技能名是否是 `svg-diagram` 或 `excalidraw-diagram`（带不带 `devkit-readable:` 前缀都算）；
2. 本会话是否调过 `diagram-types`——经 `Skill` 工具调用，或用户自己敲了 `/diagram-types`，都会在系统临时目录下按会话 id 记一个标记文件；
3. 这次调用的 `args` 是否以「图型已定：」开头。

第 1 条命中、第 2、3 条都不满足时拦下，提示里给两条可照抄的出路：先调 `diagram-types`，或在 `args` 开头写「图型已定：<图型>。……」重调。
用户自己敲 `/svg-diagram` 不经过这道闸，Codex 宿主下不检查。

### 前置依赖

| 依赖 | 谁要用 | 怎么装 |
|---|---|---|
| Python 3.9+ | `svg-diagram` 的 `render.py`（只用标准库） | 系统自带或官网安装；Windows 把 `python3` 换成 `python` 或 `py -3` |
| [uv](https://docs.astral.sh/uv/) | 转 PNG 的 `to_png.py`、Excalidraw 的 `render_excalidraw.py` | 按官网说明安装；依赖按 PEP 723 写在脚本头，`uv run` 自动建环境 |
| Chromium | 同上；首次使用对应脚本前执行一次它的安装命令 | `uv run '<skill-dir>/scripts/to_png.py' --install-browser`；`uv run '<skill-dir>/references/render_excalidraw.py' --install-browser`（`<skill-dir>` 是插件缓存里对应技能目录的绝对路径） |

缺 uv 或 Chromium 时 `svg-diagram` 仍能出 SVG，只是没有 PNG；连 Python 都没有时 `show-me` 退回 Mermaid。

---

## 维护

| 文件 | 作用 |
|---|---|
| `hooks/clickable-paths.js` | 链接与章节引用注入（`UserPromptSubmit` + `SubagentStart`） |
| `hooks/insight.js`、`style/insight.md` | 洞察框注入（`SessionStart`），改规则改那份 md |
| `hooks/hyperlink-check.js` | Windows 终端超链接检查（`SessionStart`） |
| `hooks/diagram-gate.js` | 画图闸（`PreToolUse` 的 `Skill` + `UserPromptSubmit`） |
| `hooks/tests/*.test.js` | 回归用例，全部登记在 `unit-tests.json` |
| `hooks/tests/golden-claude/` | Claude Code 各宿主的注入基准 |

跑全部用例（仓库根）：`node scripts/run-unit-tests.js plugins/devkit-readable`。
改了注入文字后刷新 golden：`node plugins/devkit-readable/hooks/tests/codex-host.test.js --update-golden`，确认 diff 只含有意的改动再提交。

---

## 2.3.0（2026-12-23）链接只写行内式

- 终端两种形态的注入加一条「每一处都写行内式」。Claude Code 终端不渲染引用式链接，正文标记和文末网址会原样露出（2.1.346、2.1.350、2.1.356 抓屏实测）。
- VS Code 侧边栏没实测过，不加这条；Codex 本来就不写 markdown 链接。
- 回合末的打回由 `devkit-discipline` 5.4.0 负责。

## 2.2.0（2026-12-17）svg-diagram 图宽预算

- spec 顶层新增 `max_width`（命令行 `--max-width` 优先）：超宽时整图按同一比例收紧间距与卡片宽、文字换行，显式写了的字段不动；另可手调 `col_gap` / `row_gap` / `col_min` / `gutter`，甘特图可用 `max_ticks` 减刻度。
- 图例放不下时折行，不再撑宽整图。
- stdout 第二行固定输出 `SIZE`：viewBox 宽、图内正文字号、网页可读上限（正文字号 × 57）；压不进时报 LINT 并给拆图建议。
- 废弃的 `theme` 字段改为 stdout 一行 NOTE 后忽略。
- 落在同一点的箭头沿边错开，Z 形边中段平移到平行通道；仍分不开的共线报新 LINT（同源扇出、同目标扇入不报）。
- 缺省令牌 `tokens/default.json` 同步为 tech-doc 现代极简风格的现行配色。

## 2.0.0（2026-12-13）文档与图共用设计令牌

SVG 和 Excalidraw 从页面 `:root` 取颜色、字体和圆角。无页面时用 [缺省令牌](skills/svg-diagram/tokens/default.json)。[角色映射与传参](skills/svg-diagram/references/tokens.md) 由两个技能共用。

渲染器移除了旧的主题参数和内置字体。渲染 HTML 配图时传 `--tokens page.html --inline`，将 SVG 内联到页面。旧图源仍可读取，重新渲染时会提示弃用字段。

## 1.0.0（2026-12-10）：五个插件与两个技能合并

起因：使用者 2026-12-10 精简插件拍板（决定记录在仓根 `.scratch/plugin-slim/decisions.md`，Q10、Q16b、Q21、Q26）。

- **并入**：`devkit-clickable-paths`（2.5.0）、`devkit-readable-citations`、`devkit-insight`、`devkit-svg-diagram`、`devkit-excalidraw-diagram` 五个插件，以及 `devkit-tool` 的 `show-me`、`diagram-types` 两个技能。技能命名空间随之改为 `devkit-readable:<技能>`。
- **两段注入合成一段**：原先文件链接与章节引用各注入一段，互相指路、内容有重复；合成后标题为「文件链接与章节引用（devkit-readable）」。generic 宿主每轮注入由 3250 字符降到 2470 字符，VS Code 侧边栏扩展由 2865 降到 2148，Codex 由 2645 降到 1833。原有两个开关 `CLICKABLE_PATHS`、`READABLE_CITATIONS` 照旧生效，各管一部分。
- **落盘 md 统一写相对路径**：文件行写成 `[decisions.md:11](../docs/decisions.md#L11)`，章节引用写成 `[文档名 · §5.2 标题](../dir/SKILL.md#52-标题)`；不再写 `vscode://`。相对路径够不着的本机文件写成 inline code 路径。
- **删除队列编号链接规则**：DBG- / CHR- 一类工作队列编号的链接写法连同生成代码删除（该队列插件已删除）。
- **洞察框加开关**：`DEVKIT_INSIGHT=0` 关闭，默认开启。此前只能靠停用整个 `devkit-insight` 插件来关。
- **新增画图闸**：见上文「画图闸」。
- **`show-me` 调整**：「出成品图前先调 `diagram-types`」从开头一节移到「SVG 图」一节，并写明「图型已定：」出口；去掉「调用返回 Unknown skill 时代装 svg-diagram」一步（同插件分发，不会缺）。

---

## 历史

合并前各插件的 README 原样保存在 `docs/history/`，文中的旧插件名、旧命名空间与已删除的规则只作记录：

- [clickable-paths.md](docs/history/clickable-paths.md)：文件链接的三段机制、各宿主实测、Windows 终端超链接检查的成因。
- [readable-citations.md](docs/history/readable-citations.md)：章节引用为什么要自足、锚点怎么算、三种阅读场景的表现。
- [insight.md](docs/history/insight.md)：为什么不直接用官方 explanatory-output-style、触发判据。
- [svg-diagram.md](docs/history/svg-diagram.md)：九种布局、自带检查、版本记录。
- [excalidraw-diagram.md](docs/history/excalidraw-diagram.md)：相对上游的改动、参考图库、素材库、许可。
- [show-me-and-diagram-types.md](docs/history/show-me-and-diagram-types.md)：两个技能在 `devkit-tool` 时的说明；逐版本改动记录在 [`devkit-tool` 的 README](../devkit-tool/README.md)（6.20.0 起各节）。
