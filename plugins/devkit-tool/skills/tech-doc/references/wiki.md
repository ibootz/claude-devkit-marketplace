# 词条：让零背景读者悬停看释义、点开看原文

单文件 HTML 文档先读 [网页设计](web.md)。词条沿用这里的数据格式与 build 命令。网页正文按一页处理。按钮、折叠摘要、选项和代码保持原样。下文的逐页审核与 DECK 检查只用于简报。

给简报加一层 wiki 式词条：正文里的名词带一条淡虚线，鼠标悬停弹出释义卡（标题、释义、第一条原文），点击打开完整词条（全部原文逐字摘录、出处链接、配图、相关词条互跳）。
简报压掉的内容由词条兜回来，读者先看整体、卡住时再点进细节。

**达标标准**（使用者原话定的）：从没接触过这一领域的人进来也能看懂。
- 正文里每个名词都交给审核子代理判定要不要挂，不由作者凭感觉挑；
- 词面每次出现都挂，读者在哪一处卡住都能就地悬停看解释（使用者 2026-12-13 定）；
- 每份简报都挂，读者熟悉项目也一样（使用者 2026-12-01 定）。全稿没有词条时 `DECK check` 判不合格。

`WIKI` = `python3 '<本 skill 目录>/scripts/wiki.py'`（只用标准库；Windows 换成 `python` 或 `py -3`）。子命令与 `wiki.json` 结构见脚本文件头。
工作文件放 `$TMPDIR/tech-doc-deck/<名>/`：`wiki.json`、`review/`、`figures/`。`build` 会把 `wiki.json` 整份嵌进简报，交付后删掉工作目录也能改：`WIKI extract` 取回。

## 一、挂链接的规则（脚本执行，写 `pages` 时要知道）

- 全局词表 = 每个词条的 `title` + `aliases` + `wiki.json` 的 `aliases`，按词面从长到短匹配。
- **每次出现都挂**，重点标记与普通正文一样。版面不乱靠呈现方式：平时只显示淡虚线，悬停才出卡片（样式与交互在 `assets/wiki.css`、`assets/wiki.js`）。
- **一词多义的常用词**（项目、方案、模型、活动、状态、名单、规则……本稿里在不同页指不同东西的）写进 `block`，全局不挂；要挂的那几页在 `pages` 里逐页指定挂哪个词条。也可以用更长的词面精确定位（`"以「方案」为样板": "solution-domain"`），长词面优先匹配。
- `pages` 里值写 `null` = 这一页不挂这个词面，用来纠正挂错。词面必须逐字是该页正文的子串，`build` 会核对。
- 不挂：`h1` 封面大标题、已有超链接内部、讲稿备注、已挂的词内部。
- 内联 SVG 整棵子树不参与挂词、词面校验、计数和审阅。

## 二、步骤

### 1. 简报先过第四步

`DECK check --pre-wiki` 退出码 0、截图看过。词条是在定稿的正文上挂的，正文大改后要重跑第 4～6 步。

### 2. 写词条

逐页列出正文里的名词：业务术语、代号、缩写、角色、文档名、表名、阶段名、带口径的数字（「12 项」「18 个提交」）。对每个零背景读者会卡住的，写一条：

| 字段 | 写法 |
|---|---|
| `id` | 小写英文短横线 |
| `title` / `aliases` | `aliases` 写本稿里实际出现的词面，不写原文里有、本稿没用的说法 |
| `summary` | 只用两种形态：原文一句话说得清的写「『原文逐字片段』」（片段之间可用 `……` 连接，「」外不加字）；原文没有专门定义的写 `AI 理解：……`，≤20 字 |
| `quotes` | 只给 `{"src": 相对原文仓根的路径, "line": 行号}`，1～3 条，行号是亲手 `Read` / `grep` 到的、那一行要能直接说明这个词；`text` 留空，由下一步按行取 |
| `related` | 相关词条 id，弹窗底部互跳 |
| `figs` | 关系、流程、状态流转这类一句话说不清的，调 `devkit-readable:svg-diagram` 画（args 以「图型已定：<图型>」开头；传 `--inline --tokens <简报 HTML>`），在 `wiki.json` 的 `figs` 里登记 `{"src": 绝对路径, "caption": 图名}`；示意性的图在 caption 末尾标「（AI 示意）」 |

一类状态、阶段各有含义时，每个状态单独一条，总词条放 `related` 里，页面上的状态词面挂到各自的状态词条。
词条多（超过约 40 条）时按主题分组派 2～3 个子代理并行写，各写一份 JSON，主会话合并进 `wiki.json` 并查重 id。

**完成判据**：每页的名词都过了一遍；每条词条的 `summary` 是两种形态之一。

### 3. 取原文、定出处链接

```bash
WIKI quotes "$TMPDIR/tech-doc-deck/<名>/wiki.json" --root '<原文仓根>' [--root …]
```

脚本按 `src` + `line` 取整行，去掉 markdown 行内链接与引用式链接 `[文字][标签]`，超 600 字在句号处截断；已有 `text` 的核对它是原文行的子串。退出码 2 时按 stderr 改行号，不手抄原文顶上。

出处链接写进 `wiki.json` 的 `links`：`{"prefix": "docs/", "url": "https://git.example.com/<group>/<repo>/blob/<提交号>/docs/{path}#L{line}"}`。`url` 钉提交号，不用分支名，原文后来再改行号也不漂。
**URL 形态按目标站点的实际版本写**：老版本 GitLab（如 11.x）的文件链接是 `/<group>/<repo>/blob/<rev>/<path>`、提交是 `/<group>/<repo>/commit/<sha>`，中间不带 `/-/`，带了就 404。交付前对 `links` 与正文 `.src` 里的链接各抽两三条 `curl -s -o /dev/null -w '%{http_code}'`（内网站点带 token），确认 200。读者打不开的本机路径不进 `links`，出处只显示文本。

### 4. 构建

```bash
WIKI build '<落点>/<名>.html' --wiki "$TMPDIR/tech-doc-deck/<名>/wiki.json"
```

退出码 2 时 stderr 逐条列出不合格项（`pages` 词面不在该页、指向不存在的词条、图没登记）。两类提醒：「正文里没挂上的词条」——补别名或 `pages`，或删掉这条词条；「pages 某页某词一处都没挂上」——词面跨了标签（一半加粗）、只在 h1 或超链接里，或被更长的词面先匹配走了，换一个落在同一段文字里的词面。

### 5. 第一轮审核：逐页名词审计

```bash
WIKI review '<落点>/<名>.html' --out "$TMPDIR/tech-doc-deck/<名>/review"
```

派一个 `general-purpose` 子代理，任务书照第三节模板填。它只写 `audit.json`，不改简报。
主会话合并：`new_entries` 追加进 `entries`；`edit_entries` 改 `summary`、追加 `quotes` 与 `related`；`page_map` 并进 `pages`；`global_aliases` 并进 `aliases`。合并后重跑第 3、4 步。

### 6. 第二轮审核：零背景读者通读

再派一个子代理，扮演从没接触过这一领域的读者，按页读 `review/slides.txt`（重跑第 5 步的 `review` 拿最新版），对每个已挂的词点开 `entries.txt` 里对应词条核对，产出两类问题：
- **挂错**：同一词面在这一页的意思与所挂词条不是一回事 → 主会话改 `pages`（换 id 或写 `null`）；
- **靠词条救不了的稿面原句**：代词没有先行词（小标题「他做了什么」最先卡人）、省略主语、口径不明的数字 → 写页号、原句、建议改法。

稿面原句只按出处原文改写；改法要靠推断的（某个「底层」到底指什么），不改，列给用户定。改完按第 7 步的顺序重跑。

**完成判据**：两轮的每条意见都处置了（改了，或写明不改的理由）；`WIKI review` 的 `hl_unlinked.txt` 里剩下的只有结构性字样（「回答什么」「一页结论」这类）。

### 7. 打包、检查、浏览器里点一遍

每次改完按这个顺序跑：`WIKI build` → `PACK pack` → `DECK check`（不带 `--pre-wiki`）。
- `wiki.json` 改过就带 `--wiki <wiki.json>`；不带时读简报里上次嵌入的那份，刚改的不生效。工作目录已删时先 `WIKI extract '<简报>' wiki.json` 取回再改。
- 只改了正文、没改词条，可以不带 `--wiki`。
- `build` 可以在 `PACK` 之后反复重跑：它先剥掉上次注入的内容和自动加的链接再重挂。图的源文件还在就用源文件（改过的图才生效），删了就沿用上次打包进来的那张。
- 加页、删页后页号会变，`pages` 的页号键要跟着改；`build` 报「词面不在该页」或「一处都没挂上」多半是这个原因。

浏览器验证用 `agent-browser`（本机文件不需要鉴权，带一个临时 `--profile` 目录即可），在一页重点标记里的词上真实悬停、点击，不靠页面脚本模拟：

```bash
agent-browser open "file://<绝对路径>/<名>.html#2" --profile "$TMPDIR/tech-doc-deck/<名>/profile"
agent-browser wait 800
agent-browser hover '#p2 h2 .wk'           # 悬停
agent-browser wait 300
agent-browser is visible '#wiki-tip'       # true：悬浮卡出来了
agent-browser get text '#wiki-tip'         # 标题、释义、第一条原文
agent-browser click '#p2 h2 .wk'           # 点开完整词条
agent-browser is visible '#wiki-pop'       # true
agent-browser get text '#wbody'            # 释义、原文、出处
agent-browser click '#wbody .wrel a'       # 有相关词条时：跳过去，再 click '#wback' 回来
agent-browser press Escape                 # 关闭
agent-browser close
```

跳页用 URL 的 `#N` 加 `wait`，或 `press ArrowRight`；改完 hash 立即查元素会扑空。

**完成判据**：至少悬停一个词看到悬浮卡，点开一个重点标记里的词和一个带图的词条，弹窗内容、出处链接、返回与关闭都正常；交付回复里写词条数与可点处数（`build` 打印的那两个数）。

## 三、名词审计任务书模板

把尖括号换成实际值，整段作为子代理 prompt；路径都写绝对路径。

```markdown
# 名词审计任务书（必读，存疑重读）

## 背景
<简报绝对路径> 是一份 <N> 页的 HTML 简报，讲 <主题>。页面里的名词悬停出释义卡、点击出完整词条（释义 + 原文摘录 + 出处）。
要求：一个从没接触过这一领域的人进来也能看懂。原则上正文里所有名词都要判定要不要挂解释；所有重点标记的字样（加粗、标题、导语、高亮框、表头里的业务词）都要可悬停。

## 材料（都在 <review 目录>）
- slides.txt：逐页正文（不含讲稿备注），`===== #N =====` 为页号；已挂的写成 ⟦词面→词条id⟧，没写成这样的就是当前不可点。
- hl_unlinked.txt：重点标记里仍有未挂文字的元素（`#页 <标记> 内容`）。纯结构性的字（「回答什么」「一页结论」）可判不挂。
- entries.txt：现有词条，每行 `id  标题  别名  释义  出处`。
原文依据（只读，不得修改任何文件）：<原文仓根与重点文件>。

## 挂链接机制
- 全局词表 = 词条标题 + 别名，长词面优先；词面每次出现都挂。
- 全局屏蔽词（各页含义不同）：<block 列表>。它们要挂，必须用 page_map 按页指定。
- page_map：{"页号": {"词面": "词条id" 或 null}}；词面必须逐字出现在该页正文；null 表示该页不挂；可用更长的词面精确定位。
- h1 封面标题、已有超链接内部和 SVG 图内文字不挂。

## 你要做的
逐页（#1～#<N> 全部）通读 slides.txt，对每个名词（业务术语、代号、缩写、角色、文档名、表名、阶段名、带口径的数字）判断零背景读者在这一处会不会卡住。会卡住而当前没挂的：
1. 挂已有词条：写进 page_map（全稿同义的写进 global_aliases）。
2. 已有词条不对口：新建（new_entries）。一类状态或阶段，每个单独一条，总词条作为 related。
3. 现有释义不足以让零背景读者看懂：写进 edit_entries（只改 summary、加出处、加 related）。

新词条要求：
- quotes 只给 {"src": 相对 <原文仓根> 的路径, "line": 行号}，行号必须是你亲手 Read 或 grep 到的、那一行能直接说明这个词；1～3 条。
- summary：原文一句话说得清的写「『原文逐字片段』」，片段外不加字；原文没有专门定义的写 `AI 理解：……`（≤20 字）。
- id 用小写英文短横线，不与 entries.txt 重复；aliases 写本稿里实际出现的词面。
- 出处只认 <允许的原文范围>。

## 停止条件
#1～#<N> 全部过完；hl_unlinked.txt 每一行都有处置（挂哪个 id，或不挂及理由）。不改 HTML、不跑构建。

## 期望输出
只写一个文件 <review 目录>/audit.json：
{
  "new_entries": [{"id":"","title":"","aliases":[],"summary":"","quotes":[{"src":"","line":0}],"related":[],"why":"哪几页哪个词面要用"}],
  "edit_entries": [{"id":"","summary":"(可选)","add_quotes":[{"src":"","line":0}],"add_related":[],"why":""}],
  "page_map": {"2": {"词面":"词条id"}},
  "global_aliases": {"词面":"id"},
  "hl_decisions": [{"line":"hl_unlinked.txt 原行","action":"挂 xxx / 不挂：理由"}],
  "skipped_nouns": {"2": ["判为不需要解释的名词"]},
  "notes": ["稿面本身表述不清、靠词条救不了的地方：页号 + 原句 + 建议"]
}
回执最后一句报：新词条数、page_map 条数、hl 处置条数、notes 条数。
```
