# 单文件 HTML 文档

前置答案定了单文件 HTML（完整文档或简报）时读。HTML 是原稿本身：直接写 HTML、直接改 HTML，不经过 md。交付物只有一个 `<名>.html`，图片、样式、图的源稿（svg-diagram 描述或 `.excalidraw`）全在文件里，离线双击即开。

工具是 `<本 skill 目录>/scripts/html_pack.py`，用 `uv run` 执行，依赖由脚本头的 PEP 723 声明自动安装（首次运行要联网）。下文 `PACK` 指 `uv run '<本 skill 目录>/scripts/html_pack.py'`。

---

## 一、落点

- 交付物：`<落点>/<名>.html`。文件名与存放目录按用户的命名约定定；用户没有约定、且装了 `devkit-doc-layout` 插件时按它的 `doc-layout` skill 定，本 skill 不另设规则。
- 图的工作文件：`$TMPDIR/tech-doc/<名>/figures/`（未设 `$TMPDIR` 用 `/tmp`，Windows 用 `%TEMP%`）。打包后它们已经进了 HTML，交付前删掉这个临时目录，落点旁不留 `figures/`。

## 二、起稿

```bash
PACK new '<落点>/<名>.html' --title '<标题>'
```

它按 `assets/doc-template.html` 生成骨架：样式、左侧目录位 `<nav class="toc">`、正文位 `<main>`。正文写在 `<main>` 里。默认用现代极简，用户指定风格时按 [`styles.md`](styles.md) 选好风格，给 `new` 传 `--style <id>`。内联 SVG 的颜色和字体实时跟随。圆角写进了路径，修改后要重新渲染。

## 三、正文写法

doc.md 第一到第三步的规则照用，只是落成 HTML 标签：

| 内容 | 写法 |
|---|---|
| 编制说明 | `<p class="meta">日期、依据与范围、读者假定</p>`，紧跟 `<h1>` |
| 章节 | `<h2>` / `<h3>`，不写 id 时打包自动按标题生成；页内链接写 `<a href="#id">` |
| 行 × 列的对照、时间线 | `<table>`，表头用 `<th>` |
| 先后步骤 | `<ol>`；并列要点 `<ul>`，细节嵌套 `<ul>` |
| 关键结论、关键数字 | `<strong>` |
| 代码、命令、日志 | `<pre><code>`；行内 `<code>` |
| 例外标注（推断、未核实；已证实的不标） | `<span class="tag">推断</span>`，不放进表格单元格 |
| 大段分隔 | `<hr>` |

- 文字里的 `<` `>` `&` 写成 `&lt;` `&gt;` `&amp;`，代码块里同样。
- 链接只放读者能打开的：网址、页内 `#id`。仓库文件写仓库内相对路径的文字，或 GitLab / GitHub 网页地址；不写 `file://`、`vscode://`，它们在读者机器上打不开。
- 不引外部 CSS、JS、字体；不用 mermaid——文件里没有 mermaid 运行时，打包会拒绝（退出码 2）。

## 四、配图

doc.md 第四步的六条照用。图注写在图前：`<p class="caption-lead">图 N 说的是：……</p>`。按图的复杂度与用户要求三选一：

**svg-diagram（默认）**

1. 先调 `devkit-readable:diagram-types` 定图型，再调 `devkit-readable:svg-diagram`。将 JSON 写入临时 `figures/`。先拼上 svg-diagram 的 skill 目录再执行 `python3 <svg-diagram 目录>/scripts/render.py 01-overview.json --inline --tokens <本文档> -o 01-overview.svg`。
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
PACK pack '<落点>/<名>.html'
```

原地改写：本地 SVG 内联为 `<svg>`，位图转为 base64。成功输出一行：文件大小、内嵌图片张数、svg-diagram 描述份数、Excalidraw 源稿份数、警告条数。

| 退出码 | 含义 | 处理 |
|---|---|---|
| 1 | 图片不存在、模板占位符没替换、id 重复 | 按 stderr 那一行改 HTML 后重跑 |
| 2 | 含 mermaid | 改用 svg-diagram 或手写 SVG |

警告逐条处理，交付时为 0 条，或在回复里说明保留的理由：
- 本地文件链接、`file://` / `vscode://` 链接、远程图片——读者打不开，删掉或改写成文字、内嵌图片。
- 页内链接目标不存在——改 `href` 或给目标标题加 `id`。
- 图片缺 `alt`——补上，与图注一致。
- 文件超过 20 MB——调小 `--max-width`，钉钉、邮件传不上大文件。

打包后在浏览器里看一遍：图都显示、目录能跳。macOS `open`，Windows `start`；子代理不打开，交主会话。然后删掉临时 `figures/`。

## 六、修改已有 HTML

- 改文字：直接编辑 HTML 正文，再 `pack`。
- 改图时先运行 `PACK extract '<名>.html' "$TMPDIR/tech-doc/<名>/figures"`，取回 `<名>.json` 或 `<名>.excalidraw`。
- 按第四节修改源稿并重新渲染。将对应的 `<svg data-diagram="图名">…</svg>` 整段换成 `<img data-diagram="图名" src="新图.svg" alt="图注">`。白板图更新 `img[data-excalidraw]` 的 `src`，指向新 PNG。
- 再执行 `pack`，更新图和同名内嵌源稿。
- 换风格：按 [`styles.md`](styles.md) 替换 `:root` 并更新 `<meta name="tech-doc-style">`。圆角变了重渲 SVG，含 Excalidraw 图时按新令牌重画再 `pack`。

## 七、多篇合成一个 HTML

多个子代理并行写各篇时，每篇写成**正文片段**文件 `<篇号>-<篇位>.html`：只含 `<h1>` 起的正文标签，不含 `<html>` `<head>` `<body>`。片段里的 `id` 全组唯一，建议以篇号开头（`20-core`）。篇间链接写 `<a href="20-essence.html#20-core">`，图照第四节写绝对路径或相对片段文件的路径。

```bash
PACK assemble 10-guide.html 20-essence.html ... -o '<落点>/<名>.html' --title '<标题>' --style '<id>'
```

`--style` 优先于第一篇的 `<meta name="tech-doc-style" content="<id>">`。两者都没有时用 `modern-minimalist`。只写正文片段时在每次合篇命令里传同一个风格 id。输入完整文档时取 `<main>` 的内容和内嵌图源。

按命令行顺序拼进模板，每篇包成 `<section class="part" id="part-<文件名>">`，篇间链接改成页内跳转，再执行一遍 `pack`（第五节的退出码与警告同样适用）。
