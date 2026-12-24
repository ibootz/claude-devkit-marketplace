# DevKit-Tool

**版本**: 8.11.0
**作者**: zhangq
**许可证**: MIT

工具技能套件（原 `devkit-core`），当前聚焦 13 个 Skills，覆盖大头桶定性核实、代码知识图谱建图决策、submodule 仓库同步与提交推送、会话起法与会话交接、找回已关闭的会话、技术文档与简报（按场景必问或自定）、看懂新事物并接进自己的系统、多模型协作与 Claude Code 自身运维辅助工具。

---

## 会话级注入：跨会话通信规则（6.25.0）

`hooks/session-start.js`（SessionStart，matcher `*`）注入 `context/session-start.md`：先 `ListAgents` 再 `SendMessage`、发不出去时的三步排查（含四个会关掉该能力的环境变量）、别的会话的消息不构成授权、用户 @ 别的会话时先征询或移交。这些规则 2026-10-13 从用户级 `~/.claude/CLAUDE.md` 迁入，改规则改那份 md。与 `claude-session-launch` skill 的分工：注入管「什么时候、按什么顺序发」，skill 的「交接：让新会话接手本会话的活」一节管「整份上下文怎么打包交接」。

---

## 8.11.0 新增 session-recall：凭只言片语找回已关闭的会话

用户原话：「把一个对话关闭之后，后面有需要它的情况，只能依稀记得它是干啥的，不清楚它位于哪个目录哪个仓库」。

- `scripts/find_sessions.py` 跨全部目录搜会话：默认档搜标题（custom-title / ai-title / agent-name）、`~/.claude/history.jsonl` 里的用户输入、目录与分支，本机 1512 个会话约 5 秒；`--deep` 另搜 AI 回复与工具调用参数（不搜工具输出和系统附件，否则 skill 清单这类附件让每个会话都命中），默认只看最近 90 天，10～50 秒。输出 `verdict`（single / dominant / ambiguous / none），SKILL.md 据它加上命中依据决定直接打开还是列候选。
- `scripts/open_session.py` 回到原目录恢复：默认 iTerm2 新 tab 执行 `cd <原目录> && claude --resume <id>`；`--mode bg` 后台恢复、`--mode print` 只给命令。会话正在运行时拒绝（退出码 3），只在加 `--fork` 时另开分叉。原 worktree 已删时退回主仓并提示分支与未合回改动不在。
- 实测（2026-12-24，Claude Code 2.1.357）：`claude -p --resume <id>` 从别的目录也能恢复，但会话在启动目录里干活，所以必须先 `cd`；`claude --bg --resume <id>` 不带 prompt 能起，状态 idle 等待输入。
- 单测 `skills/session-recall/tests/session_recall.test.py` 登记在 `unit-tests.json`。

---

## 8.10.0 网页外审不再写死审稿方

请哪几家外部 AI、按什么顺序、用什么模型，改由用户配置 `~/.config/devkit/reviewers.json` 决定，与 devkit-second-opinion 共用一份：

```json
{
  "reviewers": ["codex", "omp", "claude"],
  "models": { "codex": "gpt-6.3-astra" },
  "efforts": { "codex": "xhigh" }
}
```

- 新增 omp、claude 两家审稿方（2026-12-23 实测都能看截图），原来只有 codex 和 agy。没有配置文件时按 codex、agy、omp、claude 逐家试。
- 订阅到期的，从 `reviewers` 里去掉即可；登录失效或模型不可用时回执会写明怎么处理。
- 四家以外的 CLI 仍要写适配代码。字段说明见 devkit-second-opinion 的 README「配置」一节。

---

## 8.9.0 外审只审一轮、窄屏图默认全图、删简报打印

- 外审：只跑一轮，审稿意见逐条列给用户，不自动改稿、不复审；用户点名要改的改完直接交付。退出码同时写进 stdout 与 `review.md` 首行。
- 外壳：点开大图在宽屏和窄屏都默认「适应全图」，按「放大」切到可读宽度；阶段条的阶段名改成可点标签，条下常显「共 N 步，点阶段名切换」。
- 规则：新增「图宽与复用原图」一节（按页面实际显示字号判能否复用、超宽依次拆图 / `max_width` 收窄 / `data-wide`）；待拍板项超过 5 条时每条常显一行、完整论证收起；词条库给出必做条件。
- 脚本：`pack` 对缩过的位图自动补 `data-read-width`；临时目录名加唯一后缀。
- 简报：删除打印与另存 PDF 的样式、脚本和说明。

---

## 8.8.0 文档站外壳修订与外审口径定死

- 外壳：折叠行箭头对齐；流程条折行不再多画箭头、放不下改竖排；阶段条窄屏竖排；窄屏图按图内字号给可读宽度并可横滑；搜索结果可直接跳到小节；触控区不小于 44px；深色模式下位图压暗垫底。
- 脚本：重复 `pack` 结果不变；参考页不查长表；`--source` 可给多次或给目录；外审补截页底、搜索结果与窄屏图库，截图里看不到的项记「未能核实」；新增退出码 4（只剩外壳问题）；agy 审出的通过标为非终审。
- 规则：源稿与成品分开放；主线最多 8 页；网页篇幅按字数算；图宽按「viewBox 宽 ≤ 图内字号 × 57」；风险统一为摘要常显、明细收起；补齐自定档预填值与网页场景的词条用法。

## 8.7.0 单文件 HTML 文档改为文档站

`tech-doc` 的 [网页外壳](skills/tech-doc/references/web.md) 改成技术文档站：顶栏搜索（⌘K）、分区标签、左栏导航、右栏本页目录、上下页、复制本页、复制为提问、批注、深浅色切换；窄屏用汉堡菜单与面包屑，只有一页时自动去掉左栏。正文写成若干 `<article data-page>`，分几页、每页回答什么由写作者按材料定，并先交大纲再建页。新增提示框 `callout`。

删除网页稿的打印样式与「展开全部」（简报的打印保留）。字数检查改按阅读时间：`new` 与 `assemble` 新增 `--minutes`、`--reader`，主线页可见字数超过分钟数 × 300 时警告；新增原生下拉、重复 id、死链检查。`web_review.py` 改为截桌面与窄屏截图交外部模型看图审查。合篇不再把片段标题重复留在正文。旧稿仍可打包，按单页渲染。

## 8.6.0 单文件 HTML 文档默认生成互动式网页

`tech-doc` 的 [网页组件库](skills/tech-doc/references/web.md) 提供吸顶导航、全文查找、图库、筛选、视图切换、阶段条、柱状图、详情抽屉与词条。首屏给出答案，评审选项与论证默认可见。支持展开全文和打印。起稿、合篇和打包都会提醒复核设计。网页打包检查主视觉、文字密度和长表，可用 `--source` 核对数字。用户点名「精修」时再由 codex 或 agy 增加首屏插画与专用交互图。

修复查找框按一次 Esc 后面板仍拦截点击的问题。`--source` 支持 Markdown 和 HTML 默认可见文字。写法说明补充首屏全景图与分节主视觉的分工、术语释义的事实边界，以及多次打包后按选择器编辑的方法。

每份网页（含精修）打包到 0 警告后，必须运行 [交付前外审](skills/tech-doc/references/web.md#交付前外审)。`web_review.py` 默认调用 codex，不可用时转 agy，逐项核对六条设计要求，将结论、证据和修改建议写入同目录的 `<主干>.review.md`。有不通过项就修改并复审，最多三轮。仍不通过或两家均不可用时，在回复中说明。

## 8.5.0 合篇保留风格，简报支持内联词条图

`html_pack.py assemble` 可用 `--style <id>` 指定风格，省略时沿用首篇的风格。同名图源自动编号。词条弹窗可显示和放大内联 SVG，删除源文件后仍可重建。简报检查计入 SVG 缩放，正文预算和挂词排除图内文字。修正卡片、标签、按钮的对比度和深色简报留白。旧稿换风格前先迁移模板与图稿。

## 8.4.0 文档与简报内置 10 套风格

`html_pack.py new` 和 `deck.py new` 支持 `--style <id>`。可选风格见[风格表](skills/tech-doc/references/styles.md)。

## 8.2.0 文档与图共用设计令牌

`tech-doc` 的文档和简报默认采用现代极简。打包时本地 SVG 会内联，颜色和字体跟随页面，图源可用 `html_pack.py extract` 取回。修改圆角后需要重新渲染图稿。Markdown 继续引用 SVG 或 PNG 文件。

## 8.1.0：tech-doc 前置问题分两档，临时文档不再打断

起因：使用者 2026-12-13 指出 8.0.0「每次都问」太重——agent 任务途中写一份给人看的临时 md 也会停下来问八题。拍板 1a、2a、3a：

- **必问**：新写正式交付物（要发给别人或进仓库长期留存的方案、报告、需求、复盘、简报、教程、手册）。
- **自定**（命中任一即不问，取预填值）：任务途中的临时文档、评审或改写已有文档、用户原话已说清用途和格式、正文约一屏以内、参数带「前置已定：」、无人值守。拿不准按必问。
- 自定时回复开头列一行取值（如「前置按：人 / 技术 / 本组同事 / 了解 / md / 细读，要改说一声」），无人值守写进回执。
- devkit-discipline「受众含人时调 tech-doc」不改，问不问只在 tech-doc 一处判。`context/doc-format.md` 同步措辞。

---

## 8.0.0：tech-doc 并入 tech-doc-lite，动笔前先问前置问题（破坏性变更）

起因：使用者 2026-12-13 要求把两个写文档的技能合成一个，并且每次生成前都先问清读者与用途，再定格式与写法；经两轮拷问逐项拍板。

- 删除 `tech-doc-lite`，简报流程并进 `tech-doc`：原正文移到 `references/deck.md`，`pages.md`、`wiki.md`、`deck.py`、`wiki.py`、`deck-template.html`、`wiki.css`、`wiki.js` 一并移入 `tech-doc` 对应目录。引用 `devkit-tool:tech-doc-lite` 的外部文字须改成 `devkit-tool:tech-doc`，故升 major。
- `tech-doc` 的 SKILL.md 改为只放前置问题与路由：八道题（读者是人还是 AI、用途九选一加其他、技术与否、熟悉度、读完要做什么、交付格式、有人讲还是自己看、阅读时间）。先问人 / AI 与用途，读者是 AI 即转 `writing-for-agents`；其余各题按用途预填推荐值，一次列出，可回「按推荐」。题目在回复正文里问，不用 `AskUserQuestion`。无人值守取预填值并在回执里列出；上游以「前置已定：」一行传入时不再问。
- 完整文档的五步移到 `references/doc.md`；`references/doc-types.md` 新增「需求说明」「复盘」两类骨架。
- 推翻 2026-12-04「不为格式发问、默认单文件 HTML」：`context/doc-format.md` 改为先调 tech-doc、由它问前置问题，HTML 只作多数用途的推荐项。
- `new-thing-understand` 开工访谈并入前置问题、把答案记进 `run-log.md` 的「前置已定：」一行传给 tech-doc；`new-thing-leverage` 沿用这一行，没记的就问（原先没记的按 md）。
- 简报临时目录由 `$TMPDIR/tech-doc-lite/` 改为 `$TMPDIR/tech-doc-deck/`；回归用例改名为 `tests/tech-doc-wiki.test.py`、`tests/tech-doc-deck-wiki.test.py`。

---

## 7.2.0：tech-doc 与 tech-doc-lite 写出的文档减负

起因：使用者 2026-12-13 反馈两个技能生成的文档琐碎、难读下去。经三家旁审定位六个原因，使用者拍板两个技能一次改齐（Q1 选 a，词条一条按使用者意见改），并用「修订直接改正文」替换此前「删除线 + 顶部失效标注」的维护约定（Q2 选 a）。

- `tech-doc`：断言改为只标例外——已证实的不加标签，推断、判断、未核实在句中写明，表格与图里不放强度标签，出处集中进附录。
- `tech-doc`：新增「修订直接改正文」——现行文档只写当前事实，不用删除线、失效横幅、新旧图并列、追加更正，改动记在文末「修订记录」或版本控制。
- `tech-doc`：新增「先删后交」——每节问删掉它读者会少知道什么；检索、核对过程与工具原始输出不进正文；正文超过约 2 万字符先查是否一篇服务两个目的。
- `tech-doc`：原名只在读者后面用得上时括注，旧称集中进附录术语表；图后文字只补图上看不出来的，不逐框复述（`references/figures.md`、`references/doc-types.md` 同步）。自检清单按以上改写。
- `tech-doc-lite`：词面每次出现都挂词条（原先普通正文同页只挂第一次）；呈现改为鼠标悬停——平时只留淡虚线，悬停弹出释义卡（标题、释义、第一条原文），点击才打开完整词条；Tab 聚焦同样出卡片，触屏靠点击。`scripts/wiki.py`、`assets/wiki.js`、`assets/wiki.css`、`references/wiki.md` 与回归用例同步。
- `tech-doc-lite`：读者假定按稿型分开——`sync` 稿按材料写明的听众定，听众是开发时可直接用代码名。

---

## 7.1.0：cascade-pull 并入子模块边界规则

起因：使用者 2026-12-10 精简插件拍板（Q30），内网插件里一个讲 submodule gitlink 操作的 skill 删除，其中的通用规则并入本插件 `cascade-pull`，只适用于特定内部环境的 hook 绕法留在原插件。

- `cascade-pull` 新增「子模块边界：每层先验身份，worktree 与冲突」一节：逐层用 `--show-toplevel` 核实身份、`.git` 是文件不代表不是仓、dry-run 清单与上级层逐字相同即落错层、子模块 worktree 从父仓 gitlink 的 SHA 起、基线合并与多 gitlink 冲突的处理；新增「完成判据」一节。
- `cascade-pull` 的 `when_to_use` 补触发短语「gitlink 冲突怎么解」「worktree 里子模块是空的」「dry-run 清单像父仓的」「批量脚本在子模块目录上结果不对」，合并了两组同义短语，description 加 when_to_use 合计 400 字符（上限 400）。
- README 顶部版本号由过时的 6.54.2 改为当前版本。

---

## 7.0.0：精简技能，修正失效路径与过时判据

起因：使用者 2026-12-10 精简插件拍板（决定记录在仓根 `.scratch/plugin-slim/decisions.md`）。技能数 17 → 15。

- 删除 `discover-unknowns`（头脑风暴挖未知）与 `session-review-import`（导入他人 NAS 会话记录）两个 skill，README 与两份 `plugin.json` 的技能清单同步。
- `marketplace-cache-sync`：删掉第六步「升级 dws CLI」及 `scripts/upgrade-dws.py`、`tests/upgrade-dws.test.py`、`unit-tests.json` 对应条目、`references/verification-log.md` 的 dws 一节；description 去掉 dws 触发词，skill 只管 Claude Code 插件市场与缓存。
- `marketplace-cache-sync` 第四步判断「改了 hook 要不要重启」由两处检测改为三处：新增读 `hooks/hooks.json` 的事件名。原两条判据漏掉 `devkit-discipline` 这类形态——`plugin.json` 没有 `hooks` 字段、脚本名也不含 `session-start`，`SessionStart` / `PreCompact` 只登记在 `hooks/hooks.json` 里。
- `claude-session-launch`：网关配置文件不再写死本机路径，改为占位 `~/.claude/settings.<网关名>.json`，写明由使用者自备；其余本机用户名路径换成通用示例。`restore-subscription` 里的同一文件名举例一并改成该占位。
- `tech-doc` 第零步与 `new-thing-understand` 第 1 步的交付格式与 `context/doc-format.md`（2026-12-04 起）对齐：默认单文件 HTML、不为格式发问，无人值守同样取 HTML；只在用户点名格式、文件名或落点定了格式、评审改写已有文档时交别的格式。
- `show-me` 工作项目录的举例去掉已删除的 `devkit-task-keeper` 条目目录；`hooks/session-start.js` 注释去掉对它的引用。
- `show-me`（选视图）与 `diagram-types`（定图型）两个 skill 移入新插件 `devkit-readable`，技能数 15 → 13；`tech-doc`、`new-thing-understand` 里的引用改为 `devkit-readable:show-me`、`devkit-readable:svg-diagram`、`devkit-readable:excalidraw-diagram`。下文各版本记录里的旧名保留原样。
- 配合 `devkit-readable` 的画图闸（每个会话第一次调 `svg-diagram` / `excalidraw-diagram` 前要求先定图型）：`tech-doc-lite`（`SKILL.md`、`references/pages.md`、`references/wiki.md`）、`new-thing-understand`（`SKILL.md`、`references/fact-base.md`）里图型已由本技能流程定好的调用点，写明 args 以「图型已定：<图型>」开头；`tech-doc` 的 `references/figures.md`、`references/html.md` 图型未定，改为先调 `devkit-readable:diagram-types`。未改 description 与版本号。

---

## 6.54.2：跟随文档规范插件改名

起因：使用者 2026-12-10 嫌 `org` 容易读成「组织 / 机构」，把 `devkit-doc-org` 改名为 `devkit-doc-layout`，它的 skill 从 `doc-org` 改名为 `doc-layout`。

- `skills/tech-doc-lite/SKILL.md`、`skills/tech-doc/references/html.md`：指路的插件名与 skill 名跟着改，行为不变。

---

## 6.54.1：去掉对已删除插件 devkit-spec 的指路

起因：使用者 2026-12-10 删除 `devkit-spec` 插件（规范驱动开发，已过时），它的 `spec-analyze` 等技能不再存在。

- `skills/new-thing-leverage/SKILL.md`：`when_to_use` 的不触发分支改为「方向已定、要拷问方案或写接口与任务拆分（走 grilling）」；正文写明接口设计、数据迁移、任务拆分不在本 skill 范围内；收尾建议的下一步改为「用 grilling 拷问推荐路径」。`references/articles.md` 的「下一步」同步。
- `skills/discover-unknowns/SKILL.md`：`when_to_use` 删去「写 spec.md（走 spec-analyze）」；收尾摘要的「建议的下一步」不再指向 devkit-spec。

---

## 6.54.0：tech-doc 的 HTML 模板目录移到左侧吸边，正文加宽

起因：使用者 2026-12-08 要求 HTML 博客骨架的目录移到左侧并贴住页面左边缘，正文主体宽度扩大一些。

- `skills/tech-doc/assets/doc-template.html`：目录栏宽 240px，贴住视口左边缘，随页面固定（`position:sticky`、满视口高、可单独滚动），右侧加一条分隔线；正文最宽从 720px 改为 900px，在目录右侧的剩余空间里居中；没有目录时正文在整页居中。窄于 960px 时目录照旧挪到正文上方，打印时照旧隐藏目录。
- 页面结构与类名不变，`html_pack.py` 不用改。new+pack 实测警告 0 条，1440px 与 800px 两种宽度截图核对过。

---

## 6.53.0：落点与新插件 devkit-doc-org 的文档组织规范对齐

起因：使用者 2026-12-08 定下文档组织规范（新插件 `devkit-doc-org`）：图放 `figures/`，过程记录放 `records/` 且文件名带 `YYYYMMDD-` 日期前缀。6.49.0 说过命名与目录规则由一个专门的 skill 管，这个 skill 就是 `devkit-doc-org:doc-org`。

- `skills/show-me/SKILL.md`：留作资产的图写到 `<工作项目录>/figures/`，不再用 `diagrams/`。临时目录 `claude-diagrams/` 不变。
- `skills/new-thing-understand/references/sources.md`：调研分路的出处底本写到 `<产物目录>/records/<YYYYMMDD>-<路名>.md`，不再用 `.research/`。
- `skills/tech-doc-lite/SKILL.md`、`skills/tech-doc/references/html.md`：用户没有命名约定、且装了 `devkit-doc-org` 时，文件名与目录按 `doc-org` skill 定。只加了这一句指路，规则本身不写进这两处；撞名时向用户要新名字的做法不变。

没装 `devkit-doc-org` 时，tech-doc 与 tech-doc-lite 的行为和 6.52.0 一样。

---

## 6.52.0：HTML 模板不再提供配图的配色变量

起因：使用者 2026-12-08 指出，HTML 骨架只管文档排版，不应指定正文里 SVG 配图的配色，配图配色交给 svg-diagram 等画图规范。

- `skills/tech-doc/assets/doc-template.html` 删掉 `--svc`、`--plat`、`--ext`、`--target`、`--out` 及各自的描边变量，`:root` 里只剩页面排版用的颜色。
- `skills/tech-doc/references/html.md`「四、配图」的手写 SVG 一条改为：按 `references/figures.md`「三、全篇统一」配色表把颜色值直接写进 `style`，不再引用模板变量。已打包的旧 HTML 自带当时的样式，不受影响。

---

## 6.51.0：tech-doc 的 HTML 模板换成极简白样式

起因：使用者 2026-12-08 要求模板以简洁、扁平为主，兼顾美观大方，按主流博客风格出几套供选；四套样例（极简白、技术文档、卡片杂志、暖纸阅读）渲染对比后选定极简白。

- `skills/tech-doc/assets/doc-template.html` 改为白底单栏：正文居中、最宽 720px，目录移到右侧并随页面固定，表格只画横线，标签改为圆角胶囊，窄于 960px 时目录挪到正文上方。
- 页面结构与类名（`nav.toc`、`main`、`.meta`、`.tag`、`.caption-lead`、`section.part`）不变，`html_pack.py` 不用改；手写 SVG 用的角色配色变量（`--svc`、`--plat`、`--ext`、`--target`、`--out` 及描边）沿用原值，与 `references/figures.md`「三、全篇统一」保持一致。

---

## 6.50.0：SessionStart 注入「文档默认交付单文件 HTML」

起因：使用者 2026-12-04 要求生成文档时，除非特别要求格式，优先生成单文件 HTML，图片等附件直接融进 HTML；并指定这条规则放在插件的 SessionStart 注入里，不写进 tech-doc，也不写进全局 CLAUDE.md。

- 新增 `context/doc-format.md`：给人读的文档默认交单文件 HTML，只在用户点名格式、文件名定了格式（`README.md` 等）、改写已有文档时交别的格式；声明优先于各 skill 里「动笔前问格式」「无人值守取 md」的写法；写给 AI 的文件不归它管。
- `hooks/session-start.js` 改为按序拼接 `context/` 下两份文件：`session-start.md`（跨会话通信）仍只注入 Claude Code，`doc-format.md` 两个宿主都注入。`hooks/tests/session-start-host.js` 同步改为 7 条用例，全过。
- tech-doc、new-thing-understand、new-thing-leverage 的 SKILL.md 原文不动。

---

## 6.49.0：简报文件名去掉 `-简报` 后缀，命名与目录规则移出 tech-doc / tech-doc-lite

起因：使用者 2026-12-04 要求生成的文件名不带「-简报」字样，并说明文档怎么命名、怎么组织目录与文件，改由一个专门的 skill 管。

- **tech-doc-lite**：删掉「`<名>` 以 `-简报` 结尾」「落点默认当前目录、压缩本地文档时放原文旁边、取原文名加 `-简报`」；页内称呼仍叫「简报」。改为文件名与目录按用户的命名约定定。去掉后缀后，压缩 tech-doc 写的 HTML 完整版时会与原文同名：`deck.py new` 本就拒绝覆盖，正文补一句撞名时向用户要名字、不自行改名。
- **tech-doc** `references/html.md`：删掉「落点默认当前目录」，同样交给命名约定。图的临时工作目录（`$TMPDIR/tech-doc*/<名>/`）与 md 交付旁的 `figures/` 属于交付格式，保留。
- **留在 tech-doc 的边界**（使用者 2026-12-04 拍板）：「更正改回原处」及其自检项、编制说明里的「与上一版的关系」管的是一篇文档内部的错句与版本说明，不随命名、目录、废弃整份文档的规则移出。

---

## 6.48.0：tech-doc-lite 每份简报都挂词条，`deck.py check` 没词条判不合格

起因：一份对客简报连交 4 版都没挂一个词条，使用者指出后才补上。复盘有三环都没拦住：词条原先写在第四步完成判据之后，是「读者零背景时」才做的条件式段落，哪一步的完成判据都不含它；那次会话加载 skill 79 秒后上下文自动压缩，摘要保留了 `DECK check` 却丢了词条那段，之后没有重读 SKILL.md；`deck.py check` 不看词条，没词条也退出码 0、提醒 0。使用者定：不论读者是零背景的外人还是熟悉的人，都按 wiki 方式挂足词条。

- **词条改为必做的第五步**（原第五步交付顺延为第六步），带完成判据：`DECK check`（不带 `--pre-wiki`）退出码 0、逐页提醒已补或写理由、浏览器点过。description 与 `WIKI` 工具说明同步去掉「可加」。
- **`deck.py check` 查词条**：全稿没有一处 `data-auto`（`wiki.py build` 挂上的词条链接）判不合格，提示里写 `references/wiki.md` 的绝对路径与下一步命令——上下文被压缩后，这条脚本输出就是还在的提醒；有词条时，一处都没挂的正文页逐页提醒；汇总行加「词条可点 N 处」。新增 `--pre-wiki`，只给第四步、还没挂词条的那几轮用。`deck.py new` 的输出也提醒交付前要挂词条。
- 新增单测 `tests/tech-doc-lite-deck-wiki.test.py`，钉住上面三种判定。

---

## 6.47.0：tech-doc-lite 产物改叫「简报」，新增 wiki 式词条弹窗

起因：一份 21 页简报交给对该领域零背景的读者，压掉的概念让人读不懂；使用者要求「从来没接触过这一领域的人进来也能看懂」；另定产物名字里不带「汇报」，改叫「xxx-简报」，因为它本质上是由整体进入详细的一种新阅读方式。

- **改名**：产物文件名以 `-简报` 结尾，skill 正文、`deck.py` 起稿占位、`tech-doc` 的路由句一律称「简报」；「给领导汇报」「汇报版」仍是触发词，稿型名 `决策汇报` 不变。
- **词条弹窗**（可选，读 `references/wiki.md`）：`scripts/wiki.py` 把词条库挂进简报。`quotes` 按出处行号取原文并去掉 markdown 链接（含引用式 `[x][y]`）、核对是原文子串；`build` 挂链接——重点标记（加粗、标题、导语、表头等）里每次出现都挂，普通正文同页同词面只挂第一次，一词多义的常用词全局屏蔽、按页指定，长词面优先；`review` 导出两轮审核子代理（逐页名词审计、零背景读者通读）的材料。词条库嵌在 HTML 里，`build` 可在打包后反复重跑（先剥掉上次注入的内容再重挂，连跑两次输出相同）；图的源文件在就用源文件，删了沿用已内嵌的那张；`pages` 某个词面一处都没挂上时提醒。弹窗样式与交互在 `assets/wiki.css`、`assets/wiki.js`。
- **出处链接**：写页规则加一条——按目标站点实际版本写 URL，老版本 GitLab（如 11.x）不带 `/-/`；第四步完成判据加外链抽样 `curl`。
- 新增单测 `tests/tech-doc-lite-wiki.test.py`，钉住上面几条挂链接与取原文判据。

---

## 6.46.0：新增 tech-doc-lite，给上级、决策者看的单文件 HTML 汇报稿

起因：`tech-doc` 写出的方案、分析报告论证完整，但递给上级时太长，一眼看不到结论和要他拍板的事。`tech-doc` 保持不变，新增 `tech-doc-lite` 专做汇报稿：

- 交付一个 16:9 幻灯片式的单文件 HTML：双击打开，← → 翻页，N 看讲稿备注，S 切成上下滚动阅读；不执行 JS 的预览环境与打印时自动变成一页一张的滚动版。
- 决策汇报的第二页固定是「一页结论」：建议、三个理由、要拍板的事；之后每页支撑其中一句，标题写结论句，各页标题串起来读就是整个汇报。
- 每页有字数与组件预算（标题 22 字、导语一行 54 字、正文 220 字（一页结论页 260 字）、卡片 4 张 × 4 条、表格 6 行 × 5 列）。`scripts/deck.py check` 先静态检查预算，再用 Chromium 逐页测内容是否被裁掉、是否压到页脚、图是否缩得太小，并出逐页截图与一张总览图；`deck.py new` 按 `assets/deck-template.html` 起稿。
- 只标例外：已证实的不标，未定的加「待定」角标，依据写进页脚；代码标识符不上正文页。
- 复杂图交给 svg-diagram（样式跟随模板令牌，内联 SVG），打包复用 `tech-doc` 的 `html_pack.py`。

`tech-doc` 第零步加一条路由：用户要简版、汇报版、讲稿，或明说拿去给上级汇报时，改调 `tech-doc-lite`；只是有事等拍板的方案仍走 `tech-doc`。description 补一句分工。

---

## 6.45.0：图上的箭头说明写业务上发生了什么，代码名降到次行

`tech-doc` 的每图检查第 3 条（[`SKILL.md`](skills/tech-doc/SKILL.md)、[`references/figures.md`](skills/tech-doc/references/figures.md)）与 `references/html.md` 的手写 SVG 要求补上：箭头主说明写给对业务零上下文的读者看，接口、表、字段放次行小字或节点副注，不单独出现；状态值带含义；参与方配一句它是做什么的。起因是一张 17 步时序图的箭头全是 `tag/adopt(tagCode+tagId)` 这类代码名，不熟业务的人看不出每步做了什么。与 devkit-svg-diagram 1.2.0（时序消息加 `desc` 次行）、devkit-excalidraw-diagram 1.9.0 同一口径。

---

## 6.44.0：svg-diagram 用不了时先代装、再出 SVG、最后才退 Mermaid，不再退 Excalidraw

`show-me` 的「svg-diagram 用不了时」、`tech-doc` 的 `references/figures.md`、`new-thing-understand` 的配图一节改为三步：调用返回 `Unknown skill` 时先问用户要不要代装（同意则 AI 执行 `claude plugin install`、用户 `/reload-plugins` 后照常出图）；只有转 PNG 跑不通（缺 `uv` / Chromium）时用 SVG 交付（`render.py` 只用标准库）；都不行才改写 Mermaid（`new-thing-understand` 原位放文本箭头图标「待补图」）。不再退到 `devkit-excalidraw-diagram`。原因：Excalidraw 的坐标全靠 AI 手算，没有穿线、重叠、越框检查，2026-11-24 一个会话就因 svg-diagram 未装退到 Excalidraw，出了箭头起点错、分支线折回、两个箭头叠在一起的图。Excalidraw 仍在用户点名时使用。下一节 6.43.0 里的「降级链」以本节为准。

---

## 6.43.0：默认出图从 Excalidraw 改为 svg-diagram

`show-me`、`tech-doc`、`new-thing-understand`、`new-thing-leverage` 里「默认 / 一律 Excalidraw」的地方，改为默认调 `devkit-svg-diagram:svg-diagram`（JSON 描述加脚本渲染成 SVG 与 PNG，样式跟随文档令牌）。Excalidraw 只在用户点名要 Excalidraw、`.excalidraw` 文件，或要能拖拽编辑的白板图时才用。降级链：未装 svg-diagram 退到 devkit-excalidraw-diagram，两者都没装或渲染跑不通再退 mermaid。`tech-doc` 的 `html_pack.py` 同步支持 svg-diagram：`pack` 时图片本身或同名 `.svg` 里内嵌的描述（没有时取同名 `.json`）嵌进 `<script class="diagram-src">`，`<img>` 记 `data-diagram`；`extract` 还原成 `<名>.json`；同名 `.excalidraw` 仍优先按 Excalidraw 源稿处理。`references/html.md`、`figures.md`（配色表加 svg-diagram `role` 一列）、`SKILL.md` 第零步表格同步。

同版新增 `diagram-types`（图型选型）：要画图时，按「读者要看到什么」从软件与业务八类、行业十六类图型里挑一种，说清它擅长表达什么、为什么胜过次优候选；只管选哪种图，不涉及用什么工具画。`SKILL.md` 放选型步骤、主索引（读者要看到什么 → 候选图型 → 区分判据）、常见误选、跨领域借法（运行图、地铁图、爆炸图、洛伦兹曲线等借给软件话题）；全量目录在 `references/software.md`（第一～八类）与 `references/cross-domain.md`（第九～二十四类）。`show-me` 第一节加一句：要出成品图时先调它定图型。

同版并入外来「图谱与风格引擎」规范（决定见仓根 `docs/adr/0001-diagram-style-catalogue-integration.md`）：`diagram-types` 的完成判据多附一项「拓扑」，「把图型再抽象一层」加一条「指令图换风格只动载体层」；`show-me` 加一段：泳道、甘特、ER、组织架构树、四象限按 svg-diagram 的布局表选，表里没有的用其 `canvas` 自由坐标模式，样式跟随文档令牌，无页面时用缺省令牌，不因缺预制布局改走 Excalidraw 或 mermaid。

---

## 6.42.0：marketplace-cache-sync 增加 dws CLI 升级脚本

**一句话：** `marketplace-cache-sync` 新增 `scripts/upgrade-dws.py`：默认只检查钉钉 Workspace CLI（dws）当前版本与最新版本，`--apply` 才升级；升级后回读 `dws version --format json` 核实版本，回读对不上就失败。

- **判据**：是否有新版看 `dws upgrade --check --format json` 的 `needs_upgrade` / `latest_version`；该检查查询 npm registry，本机实测偶发 `TLS handshake timeout`（同机 `curl` 同一 URL 返回 200）。脚本失败后重试一次，仍失败就回落到 `dws version --format json` 的 `version_check` 缓存：缓存说可升级就标「缓存，可能过期」继续；缓存说已是最新就只报告「未实时确认」并 exit 1；缓存没有可用结论才按检查失败报错。不把失败当成已是最新。
- **升级**：`dws upgrade --version <latest> -y`；带版本号只是钉住刚检查到的版本，仍会取 npm registry 元数据。registry 不可达时用 `--registry https://registry.npmmirror.com` 显式换源（第三方镜像，不自动切换）。升级会按官方清单覆盖预制 skill（本机实测 6 个位置），同名旧 skill 备份在 `~/.dws/skill-backups/<时间戳>/`；回滚 `dws upgrade --rollback -y`。
- **实测**：2026-11-16 本机 dws v1.0.66 → v1.0.68，二进制 17.01 MiB、技能包 3.30 MiB；升级后 `needs_upgrade` 为 false。离线判据 41 条在 `tests/upgrade-dws.test.py`，登记在 `unit-tests.json`。
- **触发**：skill 的 description / when_to_use 增加「升级 dws / dws 有新版本」；第六步与前五步互相独立，可单独跑。

**回退：** 删 `skills/marketplace-cache-sync/scripts/upgrade-dws.py` 与 `tests/upgrade-dws.test.py`，从 `unit-tests.json` 删对应行，回退 SKILL.md 的第六步与描述。

---

## 6.41.2：tech-doc 画图前先调 show-me

2026-11-17～19 有 3 个写文档的会话把 mermaid 直接写进 md，事前都没调 show-me。原因之一是 tech-doc 第四步只写「图的载体与落点按 show-me 定」，读起来像参考而不是动作。现在改成「动笔画第一张图前先调 `devkit-tool:show-me`」，mermaid 只在 show-me 判定走退路时才写；自检加一条对应检查。同批 devkit-discipline 4.16.0 收紧每轮注入、给 write-guard 加了 mermaid 提醒，起因与统计见那边 README 的 4.16.0 一节。

---

## 6.38.0：新增 new-thing-understand、new-thing-leverage；子代理可以自己出 Excalidraw 图

**一句话：** 新增两个通用 skill。`new-thing-understand` 帮使用者看懂一个对他来说是新的东西（技术、理论、系统、组织内部的新业务等），产出导读、本质、机制、坐标、融会贯通几篇文章并以一次检验检查点收尾；`new-thing-leverage` 先做萃取访谈，再出纳入、融入两类方案文章，把新事物和使用者自己的系统接起来。

**来源：** 2026-11-06 至 11-09 六轮设计拷问逐题拍板，起点是一篇讲用 AI 解析新业务设计文档的帖子；每条写法规则的理论出处与证据强度另有一份调研（45 个理论）。设计记录与调研都在仓外工作目录，未入库。

- **认知 skill 的耗时**：分速览、标准、深入三档，开工时选。初值是速览首份可读产物约 30 分钟、整组约 40 分钟，标准约 40、60 分钟，都是推断，未实测。提速靠并行：主会话写一份事实底稿，各篇由子代理同时写；自查拆 3 路，每路限来源数与时长；导读、本质写完先交。依据是 2026-11-06 单个子代理串行调研 45 个理论实测跑了 122.5 分钟。
- **图由写篇的子代理自己画**：2026-11-09 三次实测，后台 Sonnet 子代理能加载 Excalidraw skill、渲染、读回 PNG 修图（25、65、77 个元素分别 71、75、190 秒）。`show-me` 的子代理一节随之改写：原规则「子代理不出 Excalidraw 图」的理由（加载不了 skill 全文、不能渲染回看）不成立。实测 8 次渲染里 1 次因页面加载超时静默失败、PNG 停在旧版，而子代理的命令接了 `tail` 截掉了报错，所以两处都加了「核对 PNG 修改时间、不截断渲染输出」。
- 未实测：两个 skill 的触发率与整趟运行耗时；子代理自己构思一张图要多久；多个子代理同时渲染是否互相干扰。
- 删除了未发布的初稿 `domain-onboarding`，其中术语表、状态机、异常链路的做法并入 `new-thing-understand` 的机制篇，两种演练并入检验检查点的可选加练。

**回退：** 删 `skills/new-thing-understand/`、`skills/new-thing-leverage/`；`show-me` 的子代理一节回退到 6.37.0。

## 6.37.0：discover-unknowns 允许 AI 自行调用

**一句话：** 去掉 `discover-unknowns` 的 `disable-model-invocation: true`。AI 在开工前或做到一半，撞上一组会改变做法、只有用户能答的未知，或还说不清该问什么时，可以自己调起它；用户照样可以用 `/devkit-tool:discover-unknowns` 手动调用。

**来源：** 用户 2026-11-06 要求：「把 discover-unknowns skill 的只能由人来调用的配置去掉，ai 也可以在运行中需要发现未知的时候调用一把」。

- description 改写，新增 `when_to_use`。AI 自行调用要三条同时满足：答案会改变架构、范围、数据模型或技术选型；读代码、文档、对话都查不到，只有用户能答；未知不止一个且互相牵连，或者还说不清该问什么。只有一个问题且选项清楚的，照常直接问，不走本 skill。
- 正文新增「AI 自行调用时」一节，叠加四条：第一句先说清撞上了哪些未知、会改变什么；只挖挡住当前这一步的未知；子代理或无人值守时不发起访谈，列出默认答案、标「待确认」交回；出完摘要回到被打断的任务。
- 代价：设了 `disable-model-invocation` 的 skill 不进模型的 skill 列表（改动前的会话里实测，列表中没有本 skill）；现在进了，每个会话常驻多出约 460 字的 description 与 `when_to_use`。自行调用的触发率与误触发率都未实测。
- 顺带：两份市场清单的 description 仍写「12 技能」，`.codex-plugin/plugin.json` 的 description 漏了 6.36.0 新增的 `session-review-import`；都按实际目录改为 13，codex 侧与 `.claude-plugin/plugin.json` 用同一句。

**回退：** 在 `skills/discover-unknowns/SKILL.md` 的 frontmatter 加回 `disable-model-invocation: true`。

## 6.35.0：删 4 个零使用 skill；orphan-process-cleaner 支持 macOS 并分两类查后台进程

**一句话：** 删除 `effort-report`、`init-architect`、`key-module-analysis`、`deps-investigator`；`orphan-process-cleaner` 重写为 macOS 与 Linux 通用，分「逃逸」与「未逃逸但长驻」两类列出 Claude Code 拉起的后台进程。用户 2026-10-29 逐个拍板。

**删除（动机）：** 2026-08-11～10-29 本机约 1017 个会话里，这 4 个 skill 的 Skill 工具调用与斜杠命令调用都是 0，用户提问里也没扫到对应需求（正则扫描，会漏同义说法）。每个 skill 的说明在每个会话的 skill 清单里常驻。需要时用 `git revert` 或从 6.34.0 的提交里取回目录。

**orphan-process-cleaner 重写（动机）：** 用户原话「优化使其支持mac系统，并加强逃逸后台程序的检查，同时检查虽然没有逃逸出claudecode 但是在后台持久运行的服务和程序」。旧版只认 GNU `ps --ppid` / `pstree`，在 macOS 上实测不可用，且只按任务句柄判断，抓不到 `nohup` 后被 launchd 收养的进程。

- 新增只读脚本 `scripts/find_bg_procs.py`，分三类列出：逃逸（父进程链上已没有活着的 claude）、长驻（claude 还在，Bash / Monitor 拉起的任务已跑满 `--min-age`，默认 10 分钟）、组件（MCP server 等，默认只给计数）。
- 识别依据：父进程链、环境变量 `CLAUDECODE` / `CLAUDE_PID`（macOS 用 `ps -E`）、包装 shell 标记、进程组，并到会话 jsonl 里反查启动它的那次工具调用。各判据的本机实测记录在 `references/signals.md`。
- 默认只列不杀；用户逐个点名后先 SIGTERM，等 5 秒仍在再 SIGKILL；子代理不得 kill。
- 已知盲区：macOS 上 `/bin`、`/usr/bin` 下的进程读不到环境，单独逃逸时会漏检；Linux 分支未在真机实测。
- 单测 `skills/orphan-process-cleaner/tests/find_bg_procs.test.py` 登记在 `unit-tests.json`。

**回退：** `git revert` 本版提交。

## 6.34.0：交接写法并入 claude-session-launch；codegraph-hint 只认真建过的图

**一句话：** 删除 `handoff-to` skill，交接文档的写法搬进每次起会话都会加载的 `claude-session-launch`；`codegraph-hint` 不再把家目录下 codegraph 的配置目录当成代码图谱。用户 2026-10-29 拍板（Q2-a）。

**交接写法并入（动机）：** 10-13 起主会话启动后台会话 34 次，其中 30 次的初始 prompt 指向一份交接 md，而这些会话加载 `handoff-to` 的次数为 0（主会话统计，本条为转述）。`claude-session-launch` 的 description 与正文有四处指路到 `handoff-to`，指路一次都没被走。

- 搬过来的：落点（临时目录 `claude-handoff/`）、四条内容规则（只给指针、去敏、断言标已实测 / 未实测、用户原话照引）、文档骨架与完成判据、初始 prompt 的消息格式、改仓库文件时追加收尾段、用户让新会话直接开工时的替换、不借交接绕过权限。现在是 `claude-session-launch` 的「交接：让新会话接手本会话的活」一节。
- 压缩掉的：「交给已在运行的会话」分支 80 天零使用，只留一段——同样写文档，`ListAgents` 取注册名后 `SendMessage` 发「路径 + 三行摘要 + 必读指令」，云端或 Remote Control 会话贴全文。`ListAgents` 模糊匹配表、回执行、Codex 下的排查清单删去（排查顺序仍在 `context/session-start.md`）。
- 不再能用的：`/devkit-tool:handoff-to <会话名>` 这条斜杠命令。

**codegraph-hint 误触发（动机）：** 旧判据从 cwd 逐级向上找 `.codegraph/` 目录，遇到 git 仓根或 worktree 才停。cwd 不在 git 仓里时（如多个仓的父目录）一路走到家目录，命中 `~/.codegraph`——那是 codegraph 自己的配置目录，本机实测里面只有 `daemons/`、`beta-signup.json`、`telemetry.json`、`update-check.json`。682 个注入回合里 553 个是这样误触发的（主会话统计，转述）。

- 新判据一：`.codegraph/codegraph.db` 是文件才算建过图。这是 codegraph 自己的判据——1.6.2 源码 `directory.js` 的 `isInitialized` 注释原文 `Must have codegraph.db, not just .codegraph folder`（已实测读到）。
- 新判据二：上溯到 `os.homedir()` 即停，不看家目录自己的 `.codegraph`。
- 连带变化（已实测）：本机一个只提交了 `.codegraph/.gitignore`、没在本机建图的仓，以及一个 `.codegraph/` 里只有 `graph.db`（不是 `codegraph.db`）的仓，旧版会注入、新版不注入。codegraph 1.6.2 的代码里搜不到 `graph.db`，推断那份库不是当前版本 codegraph 产出的，CLI 也用不上它。
- 回归用例 13 → 18 条，新增 5 条：只有 `.gitignore` 的 `.codegraph/`、家目录下的非仓目录、cwd 就是家目录、家目录 `.codegraph` 里放了 `codegraph.db` 也不看、家目录下已建图的仓照常注入。前 4 条在旧版 hook 上实测失败。

**回退：** `git revert <本次提交>`，`handoff-to` 目录与旧判据一并恢复。只想临时关掉 codegraph 注入时设 `CODEGRAPH_HINT=off`。

---

## 插件定位

- 聚焦高复用的分析、排障与协作能力，专门收纳与具体业务无关的通用工具类技能
- 不再内置原 `devkit-dev` 的开发工作流技能，避免与当前市场定位重叠
- 不再内置原 `devkit-git` 的独立 Git 技能，避免与更成熟的外部插件重复
- 不再内置缺陷修复技能
- 新增 Claude Code 自身运维类能力：孤儿进程清理、插件市场与全部已安装插件缓存刷新

## Skills 分组

### 分析与诊断

- `bucket-audit` — 大头桶定性核实：启发式分桶的桶名写进报告会被当成事实，下游裁剪/ROI 全建在名字上。本 skill 在决策前做实证核实——复现分桶判据、回原始 transcript 拿未截断全文、精确对账、检索手段自证、**全量归类**（自描述信号优先、禁抽样代替全量）、宽/紧双窗口时间关联检验桶名暗示的成因；定性被推翻时按「改数据层 → 加权重算下游系数 → 留改正记录」三步改正，并立桶名纪律：起名描述内容（碰的是什么），不描述机制推断（为什么要做）。
- `codegraph-index` — codegraph 代码知识图谱的**建图决策**技能：先判某仓该不该建（源文件 ≥ 800 且日常检索跨文件调用关系才建；文档仓一律不建——实测 codegraph 不给 md 产任何节点），再判何时建（禁止挂 `SessionStart` 自动建，实测首次全量 9,810 文件 57.2s、峰值 RSS 4.2 GB）。核心结论：**worktree 图不可共用父仓的图**（分支新增类在 worktree 图查得到、主仓图查不到，用 `projectPath` 指父仓会静默拿到旧分支符号），长命 feature worktree 才各自建、短命 fix worktree 不建。另含 7 个已验证的坑（纯中文查询命中率为 0、watcher 进程叠加、`codegraph daemon` 是交互式菜单不可脚本调用等）与拆除路径。

  **6.4.1 起明确 CLI-only：禁止执行 `codegraph install`，本插件也不会自动接任何 MCP。**四条实测理由——MCP 面 `tools/list` 只有 `codegraph_explore` 一个工具（README 声称"unlisted but functional"的 `codegraph_node` 按名调用**无任何响应、连 error 都没有**，`query`/`callers`/`impact`/`affected`/`files` 在 MCP 侧全拿不到）；explore 单次 25 KB ≈ 6.5k token，而 CLI `query` 几百字节，成本方向是反的；MCP `initialize` 每会话每 subagent 固定下发 4597 字符 ≈ 1.2k token instructions；那段 instructions 原文 `Trust codegraph's results — don't re-verify them with grep` 与本地核实纪律冲突且服务端下发改不掉。已装过的机器用 `codegraph uninstall -t claude -l global -y --keep-cli` 拆（实测 4 处全清、CLI 保留）。

  6.4.2 起配套一个**纯注入 hook** `hooks/codegraph-hint.js`：cwd 归属的仓已建图时注入两行（强化用 codegraph、抑制拿 `Grep`/`Glob` 全仓搜符号与为找代码而整读文件），未建图的仓输出 **0 字节**。6.5.0 起**双挂 `UserPromptSubmit` + `SubagentStart`**——前者只到主会话，子代理由 `Agent`/`Task` 编程派发、收不到它；实证某会话主会话收到 20 次而全项目 23 份 transcript 里 codegraph 实调为 0（真正检索的是子代理）。两路共用同一脚本，输出的 `hookEventName` 从入参回声，写死任一个都会让另一路静默失效。gating 向上找 `.codegraph/` 时读 `.git` 文件的 gitdir 区分边界——`/modules/` 穿过（父仓建图会把 submodule 源码一并索引）、`/worktrees/` 停（未建图 worktree 不得认领父仓那份属于另一分支的图）。6.34.0 起「建过图」只认 `.codegraph/codegraph.db` 文件（光有 `.codegraph/` 目录不算），非仓目录上溯到家目录即停。`CODEGRAPH_HINT=off` 关闭；`bash hooks/tests/codegraph-hint-gating.sh` 跑 18 条回归。

### 协作与辅助

- `claude-session-launch` — 再起一个 Claude Code 会话干活时的两条路与选型判据：`claude --bg`（被 `claude agents` 托管，有 8 位短 id、`attach` / `logs` / `stop`）对上 osascript 弹 iTerm2 tab（普通 TTY 进程，Claude Code 侧零管控入口）。**选型要害是「托管」而不是「顺手」**。默认启动命令带 `--allow-dangerously-skip-permissions`（等同常见别名 `cy`，只让 bypass 可切换、不直接开启）；`-n` 给的名字就是 `claude agents` 面板里显示的名字与 `SendMessage` 寻址键，起会话时就按 `<分片依据>-<任务短语>` 起名。后台会话在 git 仓里会被放进基于主分支的 worktree、干完不自动合回，所以改仓库文件的活要在初始 prompt 末尾追加收尾段（提交 → `ExitWorktree {"action":"keep"}` 回主仓 → 合回主分支 → 推送 → 删 worktree 与临时分支，冲突或被拒即停）。教训一条（6.33.3 起写进 skill）：会话还在 worktree 里时，harness 拒绝一切用 `git -C` 指向主仓的命令，6.33.x 旧模板因此在合回这一步必然失败；`ExitWorktree` 的工具描述要求只在用户要求时调用，所以收尾段里要写明这是授权的主动调用。含四个实测坑：`claude logs <id>` 是满屏 ANSI 的 TTY 快照、不能贴给人也不能喂下游（结构化只走 `claude agents --json`）；判前后台看 `kind`（取值 `background` / `interactive`）而**不是** `type` / `mode`（那两个键根本不存在，拿它们判会静默走错分支），且 8 位 `id` 只有后台会话才有、所以 `attach` / `logs` / `stop` 对前台会话不可用；AppleScript 应用名是 `iTerm` 不是 `iTerm2`（`pgrep -l iTerm2` 查不到进程，不能据此判断 iTerm 没在跑）；osascript 新建 tab 的 cwd 继承 iTerm 默认目录而非发起目录、且**不报错**——所以显式 `cd /abs/path &&` 是默认做法不是可选项。另明确划界：派活给已存在的会话走 `ListAgents` + `SendMessage`，要会话接手本会话上下文（含新起一个来接手）先按本 skill 的「交接：让新会话接手本会话的活」写交接文档（6.34.0 起由 `handoff-to` 并入），本会话内并行干活走 `Agent` 子代理，本地测试服务走 Bash 的 `run_in_background`，三者都不该用起会话代替。
- `show-me`、`diagram-types` 两个 skill 已移入 `devkit-readable`（见「7.0.0」一节），原说明保存在该插件的 `docs/history/show-me-and-diagram-types.md`。
- `tech-doc` — 写给人读的文档与简报，6.30.0 新增，8.0.0 并入 `tech-doc-lite`。正式交付物动笔前问八道前置问题。临时文档、改写或需求明确时用自定档。单文件 HTML 文档先读 [网页设计](skills/tech-doc/references/web.md)。HTML 内置 10 套风格，配图跟随页面令牌。按答案走完整文档（md 或单文件 HTML，五步：判类型、套骨架、写正文、配图、自检，见 `references/doc.md`）或简报（16:9 单文件 HTML 幻灯片，一页一个结论，逐页预算与溢出检查、词条悬停，见 `references/deck.md`），或先完整版再压成简报。九类文档骨架在 `references/doc-types.md`，每条写作规则的来源在 `references/sources.md`。
- `tech-doc-lite` — 已于 8.0.0 并入 `tech-doc`（简报流程见其 `references/deck.md`）。
- `new-thing-understand` — 看懂一个新事物：开工一次问齐（资料、使用者背景、进步陈述、落点、档位），资料清点与冲突预检、自查一手来源（四种来源标签），主会话写事实底稿后由子代理并行写导读、本质、机制、坐标、融会贯通并默认用 `svg-diagram` 配图，主会话回看后做一次检验检查点（讲给人听或答机制题，先答后馈，盲区回填）。6.38.0 新增。
- `new-thing-leverage` — 把看懂的新事物接进使用者自己的系统：先接上认知产物（缺就调 `new-thing-understand` 补最小集），按 10 项模板做萃取访谈，再按目的出纳入、融入方案文章，每篇止于方案级（2～3 条路径、推荐、事前验尸、待对齐清单）。6.38.0 新增。
- `commit-push` — 提交推送一步做完，不反问「要不要提交推送」：调用即当轮授权。普通仓走 commit → `git pull --rebase` → push（先提交再变基的原因：`git pull --rebase` 拒绝带未暂存变更运行）；worktree 里只提交、`--no-ff` 合回主分支、清理 worktree 与临时分支、不推远端；`.gitmodules` 存在时转介 `cascade-pull` / `cascade-push`；改的是 Claude Code 插件源（仓根有 marketplace.json 且改动在 `plugins/**`）时收尾刷缓存：先升版本号（CLI 判新比 version，不升则 update 恒 no-op）、push 后走两层刷新并提示用户运行 `/reload-plugins`。
- `orphan-process-cleaner`
- `session-recall` — 凭只言片语找回已关闭的会话：跨全部目录搜标题、用户输入与对话正文，选定后在 iTerm2 新 tab 里 cd 回原目录 `--resume`。详见「8.11.0」一节。
- `marketplace-cache-sync` — 市场源 + 已安装插件缓存两层同步，含缓存清理。6.27.1 起清理阶段以版本目录下 `.in_use/<pid>` 里仍存活的进程为主判据保留在用版本（6.27.0 只看刷新前快照，实测会删掉常驻 `claude agents`、别的项目会话、以及快照前已被 autoUpdate 顶掉的本会话版本共 3 个在用目录），`temp_git_*` 也改由清理阶段收、只收两小时内无改动的（别的会话正在进行的 clone 同样零引用）。6.27.0 起历史版本清理改由 `probe-refresh.py --stage cleanup` 做：两边路径先规范化再求白名单差集（Windows 上 `installPath` 是 `C:\...`、Git Bash `find` 给 `/c/...`，文字比对会把全部在用版本判成可删），并自动剔除本会话正在加载的版本、反向检查非空或缺刷新前快照时拒删；探测器在 Windows 上把清单写进 `%TEMP%`，与 Git Bash 的 `/tmp` 对齐；第二步对比 user scope 落后的项目级记录点名「该项目内实际加载的是旧版」。`commit-push` 的插件收尾同步改为刷全部 scope。6.22.0 起第二步默认连未启用的安装记录一起刷（禁用的插件下次重新启用时不再加载旧版；只刷已启用的加 `--enabled-only`），project scope 跨大版本落后也直接刷、不再停下询问，改为在报告里逐条列出。6.17.0 修正了 url 独立仓源的剪枝判据：原先比 `gitCommitSha`，而 CLI 比的是**远端仓根 `.claude-plugin/plugin.json` 的 `version`**（`gitCommitSha` 从不参与），实测 54 条被判待刷的 url 源记录 54 条回执全是 `already at the latest version`、白付 22.5 分钟；改成一次 HTTP GET 取远端 manifest（不 clone，按 `(url, revision)` 去重后 110 条记录只发 15 个请求、0.8s），同一批数据从 73 条待刷降到 4 条、与真跑一遍的结果 100% 吻合。同时修掉「`source` 钉了 `sha` 却去探 `ref` 的 HEAD」这个结构性误判，并把「候选端点全部 404」与「探测失败」分开——前者是确定答案（仓里没 manifest），跟着 CLI 回落去比 sha。判据两侧共 27 条离线断言在 `tests/probe-refresh-url-criterion.test.py`。6.2.1 起修正了「让新版本生效」的判据：默认 `/reload-plugins` 即可（实测能热载 skill / agent / hook 脚本与新增的 `PreToolUse` / `PostToolUse` / `UserPromptSubmit` 挂载点），**只有** `SessionStart` / `SessionEnd` / `PreCompact` 这类生命周期挂载点变动才必须重启会话——`/reload-plugins` 不重放生命周期事件，否则会出现「每轮注入已是新版指针、它引用的静态主体却从未投放」的割裂状态。6.2.2 起补上 project/local scope 插件的刷新：常规刷新循环默认只处理 `user` scope，只装在项目目录下（`project`/`local` scope）的插件会静默刷新失败且无任何报错提示；新增按 (id, projectPath) 逐条 `cd` 进目标项目再刷新的写法，并记录了 `--scope project` 靠 cwd 隐式定位、cwd 不匹配时静默假成功的陷阱。6.42.0 至 6.54.2 附带过 dws CLI 升级脚本，此后已删除。

- `restore-subscription` — 把因自定义模型配置（第三方 API 中转 / 本地 LLM）而回不到 Claude 订阅鉴权的会话切回订阅。核心是**三层污染源**模型：shell 环境变量 / settings 文件的 `env` 段 / **daemon 进程继承**——第三层最隐蔽，`claude daemon run` 由某个加载过第三方配置的 claude 拉起后常驻，此后一切由它承载的后台会话全部继承，与当前终端干不干净无关。两条实测结论：会话形态可变（交互式会话切进 `claude agents` 视图会转为 `bg` 归 daemon 管，当场中毒，判据是 transcript 里的 `sessionKind` 字段而非进程 env）；换 daemon 可由 AI 全自动完成（前提是 AI 自身进程链干净），换完新起会话默认走订阅。判成败只认 transcript 的实际应答模型，不认 `/login` 是否成功。

### submodule 仓库操作（`cascade-*` 配对）

两个 skill 覆盖带 submodule 的仓库在**拉取**与**推送**两个方向上的完整流程，共用 `cascade-` 前缀表示配对关系。**前缀不表示两者的作用域相同——恰恰相反，这是使用前必须先认准的一件事**：

| skill | 方向 | 作用域 | 会不会产生提交 |
|---|---|---|---|
| `cascade-pull` | 拉取同步（消费上游） | **只处理父仓 `.gitmodules` 直接声明的一层**，禁止 `--recursive` | 模式 A 不产生；模式 B 在父仓产生一次 gitlink bump |
| `cascade-push` | 提交推送（生产上游） | **递归全嵌套树**，按路径深度降序由内向外逐层处理 | 每层各一次 commit，`--push` 才推远端 |

- `cascade-pull` — 6.11.0 从 `radnove-core` 搬入（原名 `repo-sync-pull`），内容为纯 Git/submodule 通用语义、无公司特定依赖。核心是**三方差异模型**（G=gitlink / W=工作树 HEAD / R=远端 tip），把"子模块显示 dirty"与"gitlink 该不该前进"分成两件独立的事判断；三条铁律为只处理直接子模块不递归、移动 gitlink 前必须列出新旧 commit message 给用户确认、模式由用户当次选而非 AI 预设。另含 `--is-ancestor` 报"回退"的判读方法（本地缺对象 vs 真分叉是两种成因，merge 壳不等于内容丢失）。三个脚本 `diagnose-sync.sh` / `sync-to-gitlink.sh` / `preview-gitlink-bump.sh` 兼容 bash 3.2。
- `cascade-push` — 嵌套 submodule 由内向外逐层提交推送，链式更新每层父仓的 gitlink，push 后逐层 `git ls-remote` 回读核验远端 SHA。自带 `cascade-push.py`，默认 dry-run 只打印计划，`--apply` 才提交、`--push` 才推送，把不可逆的 push 隔成独立显式动作。detached HEAD 直接中止不自动切分支。

## 典型用法

```bash
# 架构初始化
请帮我分析代码库并生成 CLAUDE.md

# 分析关键模块
请帮我梳理认证模块的边界和风险

# 刷新插件市场与全部已安装插件缓存
帮我拉取一下最新的 marketplace 并刷新插件缓存
```

## 目录结构

```text
plugins/devkit-tool/
├── .claude-plugin/plugin.json
├── hooks/
│   ├── codegraph-hint.js   # 纯注入（双挂 UserPromptSubmit + SubagentStart）：已建图仓才输出两行 codegraph 引导
│   └── tests/codegraph-hint-gating.sh    # gating 回归用例（18 条，判据两侧都覆盖）
├── tests/
│   ├── probe-refresh-url-criterion.test.py  # url 源判据回归（27 条，纯离线不发请求）
│   ├── tech-doc-deck-wiki.test.py           # 简报词条判定回归（离线）
│   ├── tech-doc-pack.test.py                # 词条图打包、简报预算、合篇与图源往返回归（离线）
│   ├── tech-doc-style.test.py               # tech-doc 10 套风格令牌、对比度与 new 命令回归
│   ├── tech-doc-web.test.py                 # 网页预算、词条、合篇与打包
│   └── tech-doc-wiki.test.py                # wiki.py 挂链接与取原文判据回归（离线）
└── skills/
    ├── cascade-pull/       # 带 submodule 的仓库同步拉取（只处理直接声明的一层）
    │   └── scripts/        # diagnose-sync.sh / sync-to-gitlink.sh / preview-gitlink-bump.sh
    ├── cascade-push/       # 嵌套 submodule 由内向外逐层提交推送（递归全嵌套树）
    │   └── scripts/        # cascade-push.py
    ├── codegraph-index/
    ├── claude-session-launch/   # 再起一个 Claude Code 会话：--bg 后台 vs osascript 弹 iTerm2 tab
    ├── marketplace-cache-sync/
    │   ├── scripts/        # probe-refresh.py
    │   └── references/     # verification-log.md
    ├── orphan-process-cleaner/
    ├── session-recall/     # 找回已关闭的会话：find_sessions.py 搜、open_session.py 回原目录恢复
    ├── tech-doc/           # 给人读的文档与简报：先问前置问题，再走完整文档（md / 单文件 HTML）或简报（HTML 幻灯片）
    ├── new-thing-understand/  # 看懂一个新事物：多篇文章 + 检验检查点
    ├── new-thing-leverage/    # 萃取访谈后出纳入、融入方案
    ├── commit-push/        # 提交推送一步做完（worktree 合回 / cascade 转介 / 插件缓存收尾）
    └── restore-subscription/    # 自定义模型场景切回订阅鉴权（三层污染源 + daemon 替换）
```

## 维护说明

- 技能清单以 `.claude-plugin/plugin.json` 为准
- 每个 skill 的具体流程以对应目录下的 `SKILL.md` 为准
- `dev-feature`、`dev-review`、`dev-test`、`init`、`planner`、`ui-ux-designer`、`get-current-datetime`、`bugfix` 已从当前插件中移除
- 该插件不再声明独立 Git 技能，相关能力建议交由专门插件提供
- **不内置拦截类 hook**：`guard-full-read.js`（大文件全文读取拦截）自 5.1.0 删除；`block-cd.js`（污染 cwd 的独立 `cd` 拦截）已迁至 `working-discipline` 插件。6.4.2 新增的 `hooks/codegraph-hint.js` 是**纯注入类**（只输出 `additionalContext`、不阻止任何操作），按本仓 `.claude/rules/project/hook-restraint.md` 末节「这条规则自己的适用边界」不受克制原则约束
