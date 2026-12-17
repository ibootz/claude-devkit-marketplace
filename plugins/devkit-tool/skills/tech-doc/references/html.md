# 单文件 HTML 文档

完整文档先读 [网页设计](web.md)。简报走 [简报流程](deck.md)。HTML 是原稿本身：直接写 HTML、直接改 HTML，不经过 md。交付物只有一个 `<名>.html`，图片、样式、图的源稿（svg-diagram 描述或 `.excalidraw`）全在文件里，离线双击即开。

工具是 `<本 skill 目录>/scripts/html_pack.py`，用 `uv run` 执行，依赖由脚本头的 PEP 723 声明自动安装（首次运行要联网）。下文 `PACK` 指 `uv run '<本 skill 目录>/scripts/html_pack.py'`。

---

## 一、落点

- 交付物（成品）：`<落点>/<名>.html`。文件名与存放目录按用户的命名约定定；用户没有约定、且装了 `devkit-doc-layout` 插件时按它的 `doc-layout` skill 定，本 skill 不另设规则。
- 源稿与图的工作文件：`$TMPDIR/tech-doc/<名>/src.html` 与 `$TMPDIR/tech-doc/<名>/figures/`（未设 `$TMPDIR` 用 `/tmp`，Windows 用 `%TEMP%`）。工作目录里的 `<名>` 取文档名加一段本次任务独有的后缀（如 `订单拆分-1217-a`），几个作者或子代理并行写同名文档时不互相覆盖；成品文件名不带这段后缀。源稿用文件路径引图、不内嵌位图，每次 `PACK pack src.html -o '<落点>/<名>.html'` 出成品；成品不当源稿改。落点旁不留 `figures/`。临时目录在外审意见交给用户、用户不再要求修改后才删；再改时用第六节的 extract 从成品取回。

## 二、起稿

```bash
PACK new "$TMPDIR/tech-doc/<名>/src.html" --title '<标题>' --minutes 15 --reader '<读者一句话>'
```

模板 `assets/doc-template.html` 自带文档站外壳：顶栏（站名、搜索、提问、我的批注、深浅色）、分区标签、左栏导航、右栏本页目录、上下页、抽屉与搜索弹层，起稿时内联 web.css 与 web.js。`--minutes` 是读者愿意花的分钟数（默认 15），决定主线字数上限；`--reader` 写一句读者描述，外审会拿它判断「读者能否看懂」。按 [网页设计](web.md) 的大纲把 main 写成若干 `<article data-page>`。默认用现代极简。用户指定风格时按 [风格表](styles.md) 给 new 传 `--style <id>`。内联 SVG 的颜色和字体随页面变化。修改圆角后重新渲染。

## 三、正文写法

按 [完整文档](doc.md) 取材。按 [组件目录](web.md) 决定默认可见的内容。

| 内容 | 写法 |
|---|---|
| 页 | `<article data-page="slug" data-title="页标题" data-tab="分区" data-group="分组">`，参考页加 `data-ref`。页内不写 h1 |
| 标题与结论 | 首页开头 `<p class="lead">` 一句话答案，结论用 `<aside class="callout tip">` |
| 分节 | 页内 `<section><h2>读者问题？</h2>…</section>`，h2/h3 进右栏本页目录。未写 id 时自动生成 |
| 论证与选项 | 方案取舍用 cards 并排。关键数字用 strong。拍板依据常显；待拍板项超过 5 条时按 [待拍板项多时怎么露](web.md#待拍板项多时怎么露) |
| 数量比较 | `<table data-bars>`。普通长表放进详情 |
| 路线与步骤 | data-views 切换路线。data-views="steps" 点选步骤 |
| 证据与例外 | rows 里的 summary 写主张与状态，details 里写依据 |
| 原文、代码、日志 | `<details data-drawer>` 内用 p、pre、code |
| 划分大段 | 按问题切 section，沿用模板留白与细线 |

- 文字里的 `<` `>` `&` 写成 `&lt;` `&gt;` `&amp;`，代码块里同样。
- 链接只放读者能打开的：网址、页内 `#id`。仓库文件写仓库内相对路径的文字，或 GitLab / GitHub 网页地址；不写 `file://`、`vscode://`，它们在读者机器上打不开。
- 不引外部 CSS、JS、字体；不用 mermaid——文件里没有 mermaid 运行时，打包会拒绝（退出码 2）。

## 四、配图

doc.md 第四步的六条照用。图注写在图前：`<p class="caption-lead">图 N 说的是：……</p>`。图 N 全站按页序连续编号（主线页在前、参考页接着编），不按页重新从 1 起；抽屉里的图同样编号。按图的复杂度与用户要求三选一：

**svg-diagram（默认）**

0. 原材料里已有的图（svg-diagram 的 JSON、`.excalidraw`、成品 SVG 或 PNG）先按 [图宽与复用原图](web.md#图宽与复用原图) 的判据核对：过了直接复用，不过按那里的出路拆、收窄或标 `data-wide`。复用旧 JSON 前删掉顶层废弃的 `"theme"` 字段，再用当前版本的 render.py 带本文档的 `--tokens` 重渲、看过结果再用；直接拿旧 SVG 可能和本文档令牌不一致。
1. 画新图按 SKILL.md 开头的画图入口：`show-me` → `diagram-types` 定图型 → `devkit-readable:svg-diagram`。将 JSON 写入临时 `figures/`。先拼上 svg-diagram 的 skill 目录再执行 `python3 <svg-diagram 目录>/scripts/render.py 01-overview.json --inline --tokens <本文档> -o 01-overview.svg`。
2. 在正文引用本地 SVG，路径相对本文档或使用临时文件的绝对路径。示例为 `<figure><img src="figures/01-overview.svg" alt="图 1 全景"></figure>`。
3. `pack` 把图片替换成内联 `<svg>`，把 `alt` 写入 `aria-label`，并将图源保存到 `script.diagram-src`。也可以直接把渲染片段放进 `<figure>`，给 `<svg>` 加 `aria-label` 和唯一的 `data-diagram="01-overview"`，保留图源元数据供打包提取。

**Excalidraw（用户点名或要求可拖拽白板时）**

按目标页面令牌生成 `.excalidraw`，与同名 PNG 一起放进临时目录。正文用 `<img>` 引 PNG 并写 `alt`。`pack` 将 PNG 转为 base64 data URI，将白板源稿保存到 `script.excalidraw-src`。位图默认最大宽度为 2000 像素，可用 `--max-width` 调整。

**手写 SVG（只用于简单图：≤5 个方框、一条时间轴、几根柱子）**
- 直接写 `<figure><svg viewBox="0 0 宽 高" role="img" aria-label="图注">…</svg></figure>`，不经过文件。
- 颜色和字体在 `style` 里引用页面令牌，如 `style="fill:var(--foreground);font-family:var(--font-sans)"`。
- 每个方框有 `<text>` 标签，每条箭头旁有业务动作标签（接口、表、字段放下一行小字）；文字写 `style="font-family:inherit"`，中文才不掉成衬线字体。
- 超过上面的规模就改用 svg-diagram：手写 SVG 的布局全靠算坐标，复杂图容易重叠。

## 五、打包与检查

每次改完正文或换了图都重跑：

```bash
PACK pack "$TMPDIR/tech-doc/<名>/src.html" -o '<落点>/<名>.html'
```

不带 `-o` 时原地改写。本地 SVG 内联为 `<svg>`，位图转为 base64，图源藏进 `script.diagram-src` / `script.excalidraw-src`；重复 pack 幂等，不再被任何图引用的旧图源会被清掉。成功时先输出文件大小、内嵌图片张数、svg-diagram 描述份数、Excalidraw 源稿份数、警告条数。末行提醒复核网页设计。

| 退出码 | 含义 | 处理 |
|---|---|---|
| 1 | 图片不存在、模板占位符没替换、id 重复 | 按 stderr 那一行改 HTML 后重跑 |
| 2 | 含 mermaid | 改用 svg-diagram 或手写 SVG |

逐条消除警告，直到打包成功且警告为 0 条。
- 新网页按 [交付检查](web.md#交付检查) 核对主视觉、文字密度与长表。可加 `--source` 核对数字：给原文 md、html、txt 文件或目录，可给多次；HTML 原文取默认可见文字，不计标签属性、脚本、样式和收起正文。误报的处理见 [交付检查](web.md#交付检查)。
- 本地文件链接、`file://` / `vscode://` 链接、远程图片——读者打不开，删掉或改写成文字、内嵌图片。
- 页内链接目标不存在——改 `href` 或给目标标题加 `id`。
- 图片缺 `alt`——补上，与图注一致。
- 文件超过 20 MB——调小 `--max-width`，钉钉、邮件传不上大文件。

打包后在浏览器里看一遍：图都显示、目录能跳。macOS `open`，Windows `start`；子代理不打开，交主会话。临时 `figures/` 按第一节的时机删。

### 交付前外审

每份成品（含合篇、精修）最后一次 `pack` 0 警告后，跑一轮外审。先拼上本 skill 目录再执行，有原文时追加与 pack 相同的 `--source`：

```bash
uv run '<本 skill 目录>/scripts/web_review.py' '<落点>/<名>.html'
```

审稿意见逐条列给用户，不按意见自动修改，也不跑第二轮。截了什么、退出码含义与处置都以 [交付前外审](web.md#交付前外审) 为准。

## 六、修改已有 HTML

- 先读 [网页设计](web.md)。按公开发布的互动式网页复核主线与收起边界。有源稿就改源稿再 `pack -o` 出成品；只有成品时先把成品复制成临时目录下的源稿，在它上面改，再按第五节打包、检查。按外审意见做的修改完成后不再外审，除非用户点名。
- `pack` 会重新序列化 HTML，属性顺序可能变化，`data-drawer` 也会变成 `data-drawer=""`。多次编辑时每次读取最新文件，按 id 或选择器（如 `details[data-drawer]`）定位节点，不按原字符串替换。
- 旧稿（hero 加 section、没有 article）可直接打包，整个 main 当成一页渲染。整篇重做时先交大纲，用 new 起文档站骨架，再按页迁入正文和图源。
- 改图时先运行 `PACK extract '<名>.html' "$TMPDIR/tech-doc/<名>/figures"`，取回 `<名>.json` 或 `<名>.excalidraw`。
- 按第四节修改源稿并重新渲染。将对应的 `<svg data-diagram="图名">…</svg>` 整段换成 `<img data-diagram="图名" src="新图.svg" alt="图注">`。白板图更新 `img[data-excalidraw]` 的 `src`，指向新 PNG。
- 再执行 `pack`，更新图和同名内嵌源稿。
- 换风格：按 [`styles.md`](styles.md) 替换 `:root` 并更新 `<meta name="tech-doc-style">`。圆角变了重渲 SVG，含 Excalidraw 图时按新令牌重画再 `pack`。

## 七、多篇合成一个 HTML

先读 [网页设计](web.md)，先交大纲。每篇写成正文片段 `<篇号>-<篇位>.html`，合篇后每个片段成为文档站的一页：页 slug 取文件主干去掉序号前缀（重名自动去重），页标题取片段的 h1（只当页标题，不留在正文），没有 h1 取首个 h2（留在正文）；片段根元素可带 `data-tab`、`data-group`、`data-ref`，片段本身已是多页时保留各页。指向片段文件的链接改写成 `#slug`。首篇开头写全篇的 `<p class="lead">`。全站标题由 --title 提供。片段里的 `id` 全组唯一，建议以篇号开头（`20-core`）。篇间链接写 `<a href="20-essence.html#20-core">`，图照第四节写绝对路径或相对片段文件的路径。

```bash
PACK assemble 10-guide.html 20-essence.html ... -o '<落点>/<名>.html' --title '<标题>' --style '<id>' --minutes 15 --reader '<读者一句话>'
```

`--style` 优先于第一篇的 `<meta name="tech-doc-style" content="<id>">`。两者都没有时用 `modern-minimalist`。只写正文片段时在每次合篇命令里传同一个风格 id。输入完整文档时取 `<main>` 的内容和内嵌图源。

合篇按命令行顺序生成页序与上下页。篇间链接改成页内跳转，导航按页重建。合篇自动执行 pack，再按第五节检查。
