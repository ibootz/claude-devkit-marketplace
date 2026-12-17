# /// script
# requires-python = ">=3.9"
# dependencies = ["beautifulsoup4>=4.12", "pillow>=10"]
# ///
"""单文件 HTML 文档的打包工具：SVG 图内联，位图转 base64，源稿一并藏进文件，网页稿规整成文档站的页。

子命令（由 uv 按上方 PEP 723 声明自动装依赖）：
    uv run html_pack.py new <doc.html> --title 标题 [--style <id>] [--minutes 15] [--reader '一句读者描述']
        按 assets/doc-template.html 新建一份文档站外壳，正文写成 <main> 里的若干 article[data-page]。
        --minutes 写进 <meta name="tech-doc-read-minutes">，--reader 写进 <meta name="tech-doc-reader">。
    uv run html_pack.py pack <doc.html> [-o out.html] [--max-width 2000] [--source 原文.md或.html或目录 …]
        把本地 SVG 内联，位图转为 data URI，并把图的源稿嵌进文件：
          - 图片旁有同名 .excalidraw → <script type="application/json" class="excalidraw-src">；
          - 否则图片本身或同名 .svg 里嵌着 <metadata id="diagram-spec">，或图片旁有同名 svg-diagram
            描述 .json（顶层含九种布局键之一）→ <script ... class="diagram-src">。
        网页稿（html[data-tech-doc="web"]）按当前模板重建外壳：保留标题、令牌、风格与读者 meta、
        main 正文、页脚版本、词条注入与图源；没有 article[data-page] 的旧稿把整个 main 包成一页
        （data-page="main"）。每页生成页头 h1，再按 references/web.md 做离线自检。默认原地改写。
    uv run html_pack.py assemble <part1.html> [<part2.html> ...] -o out.html --title 标题 [--style <id>]
        [--minutes 15] [--reader '…']
        每个片段变成一页 article：data-page 取文件主干去掉序号前缀，data-title 取片段 h1（h1 不留在
        正文）或首个 h2；片段根元素带的 data-group / data-tab / data-ref 保留。篇间链接
        `20-essence.html#某id` 改写成 `#某id`，只写文件名的改写成该页 `#slug`，再执行 pack。
    uv run html_pack.py extract <doc.html> <输出目录>
        把内嵌源稿还原成文件：svg-diagram 描述 → <名>.json，Excalidraw → <名>.excalidraw，
        供改图后重新渲染、再 pack 回去。

退出码：0 成功；1 输入缺失、图片缺失、模板占位符没替换、id 或页 slug 重复；2 含 mermaid。
"""
from __future__ import annotations

import argparse
from html import escape
import base64
import io
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup, Comment, Tag

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "assets" / "doc-template.html"
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}
BRIEF = """设计简报｜按网页设计老手的标准制作公开发布的互动式网页，外壳是文档站：顶栏搜索、分区标签、左侧栏、本页目录。
正文写成若干 article[data-page]：data-title 页标题（外壳生成 h1，正文不写 h1），data-tab 分区，data-group 侧栏分组，data-ref 标参考页。
首页先放 <p class="lead"> 一句话答案。每节只讲一个问题。默认露出主线、拍板论证与选项、影响拍板的风险摘要（待拍板项超过 5 条时每条露一行：问句、推荐、一句代价）；细节、原文、明细表和风险明细点开再看。
结论、说明、风险用 <aside class="callout tip|info|warn"><b>标题</b>正文</aside>。一屏一个焦点，避开渐变字、emoji、成排徽章和滥用动效。
让每个筛选、切换和点选详情回答真实问题。检查键盘、窄屏和 prefers-reduced-motion。
源稿与成品分开：源稿留在临时工作目录、图用文件路径引用，每次 pack 源稿 -o 成品；成品不当源稿再改。先读 references/web.md。"""
REMINDER = "设计复核｜按公开发布的互动式网页交付，避免 Word / md 全文平铺。首页一句答案，每页每节一问一焦点，露出主线、拍板论证与选项和影响拍板的风险摘要，细节与风险明细收进抽屉与折叠。保持克制冷静，兼顾审美与实用。检查键盘、窄屏与减弱动效。交付前跑 web_review.py 外审（一轮，意见逐条列给用户）。"
WARN_BYTES = 20 * 1024 * 1024
DEFAULT_MINUTES = 15
# svg-diagram 的描述：顶层恰含其一；SVG 里的内嵌格式与 devkit-readable 里 svg-diagram 的 render.py 一致
DIAGRAM_KEYS = ("zones", "nodes", "participants", "tree", "lanes", "tasks", "entities", "matrix", "canvas")
SPEC_RE = re.compile(r'<metadata id="diagram-spec"><!\[CDATA\[(.*?)\]\]></metadata>', re.S)
# 两种源稿：script 的 class、img 上记名字的属性、extract 还原的扩展名
SOURCES = {"excalidraw": ("excalidraw-src", "data-excalidraw", ".excalidraw"),
           "diagram": ("diagram-src", "data-diagram", ".json")}


class Fail(Exception):
    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


def slugify(text: str) -> str:
    out = []
    for ch in text.strip().lower():
        if ch == " ":
            out.append("-")
        elif ch in "-_" or ch.isalnum() or unicodedata.category(ch).startswith(("L", "N", "M")):
            out.append(ch)
    return "".join(out) or "section"


def is_remote(url: str) -> bool:
    return urlparse(url).scheme in ("http", "https")


def local_path(url: str, base: Path) -> Path:
    raw = unquote(urlparse(url).path) if url.startswith("file:") else unquote(url.split("#")[0].split("?")[0])
    p = Path(raw)
    return p if p.is_absolute() else (base / p).resolve()


def template_html(title: str, body: str, style: str | None = None, minutes: int = DEFAULT_MINUTES,
                  reader: str = "") -> str:
    from doc_styles import STYLE_IDS, styled_template
    t = styled_template(TEMPLATE, style) if style else TEMPLATE.read_text(encoding="utf-8")
    if style and style != STYLE_IDS[0]:
        # 非默认风格不套默认深色色板，也不显示深浅色切换。
        t = t.replace('<html lang="zh-CN" data-tech-doc="web">',
                      f'<html lang="zh-CN" data-tech-doc="web" data-style="{escape(style)}">', 1)
    for name in ("css", "js"):
        asset = TEMPLATE.with_name(f"web.{name}").read_text(encoding="utf-8")
        t = t.replace("{{WEB_" + name.upper() + "}}", asset)
    t = t.replace("{{MINUTES}}", str(minutes)).replace("{{READER}}", escape(reader))
    return t.replace("{{TITLE}}", escape(title)).replace("{{BODY}}", body)


# ---------- pack ----------

def encode_image(p: Path, max_width: int) -> tuple[str, int | None]:
    """返回 data URI 与缩图前的原宽；没有缩图时原宽为 None。"""
    data, shrunk_from = p.read_bytes(), None
    mime = MIME.get(p.suffix.lower(), "application/octet-stream")
    if mime in ("image/png", "image/jpeg", "image/webp") and max_width > 0:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im_width = im.width
            if im.width > max_width:
                im = im.resize((max_width, round(im.height * max_width / im.width)), Image.LANCZOS)
                buf = io.BytesIO()
                fmt = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}[mime]
                im.save(buf, fmt, optimize=True, **({"quality": 88} if fmt != "PNG" else {}))
                if buf.tell() < len(data):
                    data, shrunk_from = buf.getvalue(), im_width
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}", shrunk_from


def diagram_spec(p: Path) -> dict | None:
    """优先取 SVG 中的渲染源稿，缺失时尝试同名 JSON。页面令牌独立于图源。"""
    svg = p if p.suffix.lower() == ".svg" else p.with_suffix(".svg")
    if svg.is_file():
        m = SPEC_RE.search(svg.read_text(encoding="utf-8", errors="replace"))
        if m:
            try:
                return json.loads(m.group(1).replace("]]]]><![CDATA[>", "]]>"))
            except json.JSONDecodeError:
                pass
    j = p.with_suffix(".json")
    if j.is_file():
        try:
            d = json.loads(j.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        if isinstance(d, dict) and any(k in d for k in DIAGRAM_KEYS):
            return d
    return None


def unique_name(stem: str, used: set[str]) -> str:
    name, n = stem, 2
    while name in used:
        name = f"{stem}-{n}"
        n += 1
    used.add(name)
    return name


def embed_source(soup: BeautifulSoup, img: Tag, kind: str, default_name: str, data) -> None:
    cls, attr, _ = SOURCES[kind]
    name = img.get(attr) or default_name
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    for old in soup.select(f"script.{cls}"):
        if old.get("data-name") == name:
            old.decompose()
    s = soup.new_tag("script", attrs={"type": "application/json", "class": cls, "data-name": name})
    s.string = payload
    (soup.body or soup).append(s)
    img[attr] = name


def fill_toc(soup: BeautifulSoup) -> None:
    nav = soup.select_one("nav.toc")
    seen: set[str] = {t["id"] for t in soup.find_all(id=True)}
    heads = soup.select("main h1, main h2, main h3")
    for h in heads:
        if not h.get("id"):
            base = slugify(h.get_text())
            hid, n = base, 1
            while hid in seen:
                hid, n = f"{base}-{n}", n + 1
            h["id"] = hid
            seen.add(hid)
    if soup.select_one('html[data-tech-doc="web"]'):
        return  # 文档站外壳的导航与本页目录由 web.js 按页生成
    if nav is None or (nav.contents and not nav.get("data-auto")):
        return  # 没有目录位，或作者手写了目录
    nav.clear()
    nav["data-auto"] = "1"
    if len(heads) < 3:
        return
    title = soup.new_tag("div", attrs={"class": "toc-title"})
    title.string = "目录"
    ul = soup.new_tag("ul")
    for h in heads:
        li = soup.new_tag("li", attrs={"class": f"l{h.name[1]}"})
        a = soup.new_tag("a", href=f"#{h['id']}")
        a.string = h.get_text(" ", strip=True)
        li.append(a)
        ul.append(li)
    nav.append(title)
    nav.append(ul)


# ---------- 文档站页面 ----------

NUM_PREFIX = re.compile(r"^\d+[-_. ]*")


def page_articles(main: Tag) -> list[Tag]:
    return main.find_all("article", attrs={"data-page": True}, recursive=False)


def page_head(soup: BeautifulSoup, art: Tag) -> Tag:
    head = soup.new_tag("header", attrs={"class": "page-head"})
    kicker = art.get("data-tab") or art.get("data-group")
    if kicker:
        k = soup.new_tag("p", attrs={"class": "kicker"})
        k.string = kicker
        head.append(k)
    row = soup.new_tag("div", attrs={"class": "head-row"})
    h1 = soup.new_tag("h1")
    h1.string = art["data-title"]
    row.append(h1)
    head.append(row)
    return head


def take_title(container: Tag, fallback: str) -> str:
    """片段或旧稿的 h1 只用作页标题，不留在正文里；没有 h1 时取首个 h2 的文字。"""
    h1 = container.find("h1")
    if h1 is not None:
        title = h1.get_text(" ", strip=True)
        h1.decompose()
        return title or fallback
    h2 = container.find("h2")
    return (h2.get_text(" ", strip=True) if h2 else "") or fallback


def unwrap_hero(container: Tag) -> None:
    """hero 已废弃：保留导语、说明与全景图，去掉外壳。"""
    for hero in container.select("header.hero"):
        hero.unwrap()


def normalize_pages(soup: BeautifulSoup, title: str, warnings: list[str]) -> None:
    """把 main 规整成 article[data-page] 序列，并为每页重新生成页头。"""
    main = soup.main
    if main is None:
        return
    for head in main.select(":scope > article[data-page] > header.page-head"):
        head.decompose()
    arts = page_articles(main)
    if not arts:
        # 旧稿：整个 main 当作一页，hero 的 h1 或首个 h1 作页标题。
        hero = main.select_one("header.hero")
        page_title = take_title(hero, title) if hero is not None and hero.find("h1") else (
            take_title(main, title) if main.find("h1") else title)
        unwrap_hero(main)
        art = soup.new_tag("article", attrs={"data-page": "main", "data-title": page_title})
        for node in list(main.contents):
            art.append(node.extract())
        main.append(art)
        arts = [art]
    else:
        stray = [n for n in main.contents if not (isinstance(n, Tag) and n in arts)
                 and not (isinstance(n, str) and not n.strip()) and not isinstance(n, Comment)]
        if any(isinstance(n, Tag) for n in stray):
            warnings.append("main 下有 article[data-page] 之外的内容，已并入相邻的页；请写进对应 article")
            for node in stray:
                prev = node.find_previous_sibling("article", attrs={"data-page": True})
                target = prev or node.find_next_sibling("article", attrs={"data-page": True})
                node = node.extract()
                if prev is not None:
                    target.append(node)
                else:
                    target.insert(0, node)
    for art in arts:
        slug = art["data-page"].strip() or "page"
        art["data-page"] = slug
        if not art.get("data-title"):
            art["data-title"] = take_title(art, slug)
        for h1 in art.find_all("h1"):
            if h1.get_text(" ", strip=True) == art["data-title"]:
                h1.decompose()
            else:
                h1.name = "h2"
        unwrap_hero(art)
        if not art.get("id"):
            art["id"] = slug
        art.insert(0, page_head(soup, art))


def reshell(raw: str) -> str:
    """按当前模板重建网页稿外壳，只搬运作者内容与注入块。非网页稿原样返回。"""
    soup = BeautifulSoup(raw, "html.parser")
    root_tag = soup.select_one('html[data-tech-doc="web"]')
    if root_tag is None or soup.main is None:
        return raw
    from doc_styles import ROOT, STYLE_IDS
    brand = soup.select_one(".brand,.mark")
    title = (soup.title.get_text(strip=True) if soup.title else "") or (brand.get_text(strip=True) if brand else "")
    meta = lambda name: (soup.select_one(f'meta[name="{name}"]') or {}).get("content")
    style = meta("tech-doc-style")
    style = style if style in STYLE_IDS[1:] else None
    try:
        minutes = int(meta("tech-doc-read-minutes") or DEFAULT_MINUTES)
    except ValueError:
        minutes = DEFAULT_MINUTES
    version = soup.select_one("footer .version")
    sources = [str(t) for t in soup.select("script.diagram-src, script.excalidraw-src")]
    from wiki import BODY_BEGIN, BODY_END, CSS_BEGIN, CSS_END
    wiki_css = re.search(re.escape(CSS_BEGIN) + r".*?" + re.escape(CSS_END), raw, re.S)
    wiki_body = re.search(re.escape(BODY_BEGIN) + r".*?" + re.escape(BODY_END), raw, re.S)
    out = template_html(title, soup.main.decode_contents(), style, minutes, meta("tech-doc-reader") or "")
    if style:
        # 非默认风格保留文档自己的令牌。
        old = ROOT.search("\n".join(t.get_text() for t in soup.select("style")))
        if old:
            out = ROOT.sub(lambda _: old.group(), out, count=1)
    if version is not None and version.decode_contents().strip():
        out = out.replace('<span class="version"><!-- 版本与来源 --></span>',
                          f'<span class="version">{version.decode_contents()}</span>', 1)
    if wiki_css:
        out = out.replace("</style>", wiki_css.group() + "\n</style>", 1)
    tail = (wiki_body.group() + "\n" if wiki_body else "") + "".join(sources)
    return out.replace("</body>", tail + "</body>", 1) if tail else out


def check(soup: BeautifulSoup, raw: str, warnings: list[str]) -> None:
    for ph in ("{{TITLE}}", "{{BODY}}"):
        if ph in raw:
            raise Fail(f"模板占位符 {ph} 没有替换")
    hits = soup.select(".mermaid, code.language-mermaid, pre.mermaid")
    if hits:
        raise Fail("含 mermaid 图，单文件 HTML 里渲染不了：改用 svg-diagram 出图，或直接手写 <svg>。", 2)
    ids: dict[str, int] = {}
    for t in soup.find_all(id=True):
        ids[t["id"]] = ids.get(t["id"], 0) + 1
    dup = [k for k, v in ids.items() if v > 1]
    if dup:
        raise Fail(f"id 重复，页内跳转会错位：{', '.join(dup[:10])}")
    for tag in soup.find_all(["a", "img", "script", "link", "source", "iframe"]):
        for attr in ("href", "src"):
            v = tag.get(attr)
            if not v or v.startswith(("#", "data:", "mailto:")):
                continue
            if v.startswith(("file:", "vscode:")):
                warnings.append(f"本机路径链接，别人的机器上打不开：{v}")
            elif is_remote(v):
                if tag.name != "a":
                    warnings.append(f"<{tag.name}> 引用远程资源，离线打不开：{v}")
            elif tag.name == "a" and v.startswith(("http:", "https:")):
                pass
            else:
                warnings.append(f"<{tag.name} {attr}> 指向本地文件，不随 HTML 带走：{v}")
        if tag.name == "a" and tag.get("href", "").startswith("#") and len(tag["href"]) > 1:
            if tag["href"][1:] not in ids:
                warnings.append(f"页内链接目标不存在：{tag['href']}")


def inline_image(img: Tag, path: Path) -> Tag:
    raw = path.read_text(encoding="utf-8-sig")
    start = re.search(r"<svg\b", raw)
    svg = BeautifulSoup(raw[start.start():], "html.parser").find("svg") if start else None
    if svg is None:
        raise Fail(f"SVG 无法解析：{path}")
    for attr, value in img.attrs.items():
        if attr == "style":
            svg[attr] = f"{svg.get(attr, '')};{value}"
        elif attr == "class":
            svg[attr] = svg.get(attr, []) + value
        elif attr in ("id", "width", "height", "title", "role") or attr.startswith(("aria-", "data-")):
            svg[attr] = value
    if img.has_attr("alt"):
        svg["aria-label"] = img["alt"]
        svg["role"] = "img" if img["alt"] else "presentation"
    img.replace_with(svg)
    return svg


def prepare_svgs(soup: BeautifulSoup) -> None:
    # html.parser lowercases SVG attribute names. Restore geometry and mask attributes on every pack.
    for index, svg in enumerate(soup.find_all("svg"), 1):
        for tag in [svg, *svg.find_all(True)]:
            for attr in ("viewBox", "preserveAspectRatio", "maskUnits", "maskContentUnits",
                         "gradientUnits", "gradientTransform", "clipPathUnits", "markerWidth",
                         "markerHeight", "refX", "refY", "patternUnits"):
                if tag.has_attr(attr.lower()):
                    tag[attr] = tag.attrs.pop(attr.lower())
        # The source script replaces this metadata so multiple diagrams can share one page.
        meta = svg.find("metadata", id="diagram-spec")
        if meta:
            if not svg.has_attr("data-excalidraw"):
                try:
                    spec = json.loads("".join(str(s) for s in meta.contents))
                except json.JSONDecodeError as e:
                    raise Fail(f"第 {index} 张图的 diagram-spec 不是合法 JSON：{e}")
                embed_source(soup, svg, "diagram", f"figure-{index}", spec)
            meta.decompose()
        for mask in svg.find_all("mask", id=re.compile(r"^edge-gaps\b")):
            old = mask["id"]
            mask["id"] = f"diagram-{index}-{old}"
            for tag in svg.find_all(mask=f"url(#{old})"):
                tag["mask"] = f'url(#{mask["id"]})'


def drop_orphan_sources(soup: BeautifulSoup) -> None:
    """删掉没有任何图引用的源稿。替换 main 后重新 pack 时，旧图的源稿不再被引用，留着会越积越多。"""
    for cls, attr, _ in SOURCES.values():
        refs = {tag[attr] for tag in soup.select(f"[{attr}]") if tag.name != "script"}
        for script in soup.select(f"script.{cls}"):
            if script.get("data-name") not in refs:
                script.decompose()


def pack_soup(soup: BeautifulSoup, base: Path, max_width: int, warnings: list[str]) -> None:
    # 显式 data-diagram / data-excalidraw 用于改图时替换旧稿。仅给自动命名的图分配新名字。
    # 已占用的名字只算仍被图引用的：没人引用的旧源稿会被同名新图覆盖，最后统一清掉，重复 pack 不长副本。
    used: set[str] = set()
    for _, attr, _ in SOURCES.values():
        used.update(tag[attr] for tag in soup.select(f"[{attr}]") if tag.name != "script")
    names = {}
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        if not src or src.startswith("data:"):
            continue
        if is_remote(src):
            continue  # check() 统一报
        p = local_path(src, base)
        if not p.is_file():
            raise Fail(f"图片不存在：{src}（解析为 {p}）")
        if not img.get("alt"):
            warnings.append(f"图片缺 alt：{src}")
        if p.suffix.lower() == ".svg":
            img = inline_image(img, p)
        else:
            img["src"], shrunk_from = encode_image(p, max_width)
            # 外壳按 naturalWidth / 2 估位图可读宽度（2 倍图假设）。缩图后 naturalWidth 变小，估算会失准：
            # 作者没写 data-read-width 时按原图宽的一半补上，它是显示宽度（CSS 像素），与缩图无关。
            if shrunk_from and not img.get("data-read-width"):
                img["data-read-width"] = str(round(shrunk_from / 2))
        if p not in names:
            names[p] = img.get("data-diagram") or img.get("data-excalidraw") or unique_name(p.stem, used)
        name = names[p]
        exc = p.with_suffix(".excalidraw")
        if exc.is_file():
            try:
                data = json.loads(exc.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                raise Fail(f"{exc} 不是合法 JSON：{e}")
            embed_source(soup, img, "excalidraw", name, data)
        elif img.name == "svg" and img.find("metadata", id="diagram-spec"):
            img.attrs.setdefault("data-diagram", name)
        else:
            spec = diagram_spec(p)
            if spec is not None:
                embed_source(soup, img, "diagram", name, spec)
    prepare_svgs(soup)
    drop_orphan_sources(soup)
    if soup.select_one('html[data-tech-doc="web"]') and soup.main is not None:
        brand = soup.select_one(".brand")
        normalize_pages(soup, (soup.title.get_text(strip=True) if soup.title else "")
                        or (brand.get_text(strip=True) if brand else ""), warnings)
    fill_toc(soup)


def check_packed(soup: BeautifulSoup, raw: str, warnings: list[str], source=None) -> None:
    """打包与只读外审共用同一套成品检查。"""
    from web_checks import CheckError, inspect_web
    try:
        inspect_web(soup, warnings, source)
    except CheckError as e:
        raise Fail(str(e))
    check(soup, raw, warnings)
    size = len(raw.encode("utf-8"))
    if size > WARN_BYTES:
        warnings.append(f"HTML {size / 1048576:.1f} MB，超过 20 MB，钉钉、邮件可能传不上；调小 --max-width。")


def write_out(soup: BeautifulSoup, out: Path, warnings: list[str], source=None) -> int:
    raw = str(soup)
    check_packed(soup, raw, warnings, source)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(out)
    size = out.stat().st_size
    for w in dict.fromkeys(warnings):
        print(f"警告：{w}", file=sys.stderr)
    n_img = len([i for i in soup.find_all("img") if (i.get("src") or "").startswith("data:")])
    n_img += len(soup.select("main svg, #wiki-figs svg") if soup.select_one("header.site") else soup.select("svg"))
    n_dia = len(soup.select("script.diagram-src"))
    n_exc = len(soup.select("script.excalidraw-src"))
    print(f"已生成 {out.resolve()}（{size / 1024:.0f} KB，内嵌图片 {n_img} 张，svg-diagram 描述 {n_dia} 份，Excalidraw 源稿 {n_exc} 份，警告 {len(set(warnings))} 条）")
    return 0


def cmd_pack(a) -> int:
    from web_checks import read_sources
    src = a.doc.resolve()
    if not src.is_file():
        raise Fail(f"输入不存在：{src}")
    soup = BeautifulSoup(reshell(src.read_text(encoding="utf-8")), "html.parser")
    warnings: list[str] = []
    pack_soup(soup, src.parent, a.max_width, warnings)
    sources = getattr(a, "source", None) or []
    try:
        text = read_sources(sources) if sources else None
    except FileNotFoundError as e:
        raise Fail(str(e))
    return write_out(soup, (a.output or src).resolve(), warnings, text)


def collect_wiki(frag, index, data, articles, figures):
    """沿用本篇已挂好的词面，给词条与图库键加篇号，避免同名冲突。"""
    payload = frag.select_one("script#wiki-data")
    if not payload:
        return
    original = json.loads(payload.string)
    prefix = f"p{index + 1}-"
    for entry in original["entries"]:
        entry["id"] = prefix + entry["id"]
        for key in ("related", "figs"):
            if key in entry:
                entry[key] = [prefix + x for x in entry[key]]
        data["entries"].append(entry)
    data["figs"].update({prefix + k: v for k, v in original.get("figs", {}).items()})
    data["aliases"].update({k: prefix + v for k, v in original.get("aliases", {}).items()})
    data["links"].extend(original.get("links", []))
    for selector, attr in ((".wk[data-k]", "data-k"), ("#wiki-store article", "data-id"),
                           ("#wiki-store [data-fig],#wiki-figs [data-fig]", "data-fig")):
        for item in frag.select(selector):
            item[attr] = prefix + item[attr]
    articles.append(frag.select_one("#wiki-store").decode_contents())
    figures.append(frag.select_one("#wiki-figs").decode_contents())


PAGE_ATTRS = ("data-group", "data-tab", "data-ref")


def fragment_pages(frag: BeautifulSoup, stem: str) -> list[dict]:
    """片段拆成页：已是文档站的保留各页，其余整篇一页。h1 只作页标题。"""
    inner = frag.main or frag.body or frag
    arts = page_articles(inner) if isinstance(inner, Tag) and inner.name == "main" else []
    for art in arts:
        for head in art.select(":scope > header.page-head"):
            head.decompose()
    if arts and not (len(arts) == 1 and arts[0]["data-page"] == "main"):
        return [{"slug": art["data-page"], "node": art, "attrs": {k: art[k] for k in PAGE_ATTRS if art.has_attr(k)},
                 "title": art.get("data-title") or take_title(art, art["data-page"])} for art in arts]
    attrs = {}
    if arts:
        node = arts[0]
        attrs = {k: node[k] for k in PAGE_ATTRS if node.has_attr(k)}
        title = node.get("data-title")
    else:
        node, title = inner, None
        kids = [c for c in node.children if isinstance(c, Tag)]
        loose = [c for c in node.children if isinstance(c, str) and not isinstance(c, Comment) and c.strip()]
        if len(kids) == 1 and not loose and kids[0].name in ("article", "section", "div") and any(
                kids[0].has_attr(k) for k in PAGE_ATTRS + ("data-title",)):
            node = kids[0]
            attrs = {k: node[k] for k in PAGE_ATTRS if node.has_attr(k)}
            title = node.get("data-title")
    hero = node.select_one("header.hero")
    if not title:
        title = take_title(hero, stem) if hero is not None and hero.find("h1") else take_title(node, stem)
    unwrap_hero(node)
    return [{"slug": NUM_PREFIX.sub("", stem) or stem, "node": node, "attrs": attrs, "title": title, "whole": True}]


def cmd_assemble(a) -> int:
    from doc_styles import STYLE_IDS

    parts = [p.resolve() for p in a.parts]
    for p in parts:
        if not p.is_file():
            raise Fail(f"输入不存在：{p}")
    frags = [BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser") for p in parts]
    names = {p.name: p for p in parts}
    # 先定每页 slug：与全部片段里已有的 id 同处一个命名空间。
    taken = {t["id"] for f in frags for t in f.find_all(id=True)
             if not (t.name == "article" and t.get("data-page") == t["id"])}
    plans, first_slug = [], {}
    for i, (p, frag) in enumerate(zip(parts, frags)):
        pages = fragment_pages(frag, p.stem)
        for page in pages:
            page["slug"] = unique_name(slugify(page["slug"]) if page.get("whole") else page["slug"], taken)
        first_slug[p] = pages[0]["slug"]
        plans.append(pages)

    body, sources = [], []
    terms = {"entries": [], "figs": {}, "aliases": {}, "links": []}
    articles, figures = [], []
    style = a.style
    used = set()
    for index, (p, frag, pages) in enumerate(zip(parts, frags, plans)):
        if index == 0 and not style:
            meta = frag.select_one('meta[name="tech-doc-style"]')
            style = (meta.get("content") if meta else None) or STYLE_IDS[0]
            if style not in STYLE_IDS:
                raise Fail(f"{p} 的风格 id 无效：{style}。用 --style 指定合篇风格。")
        for meta in frag.select('meta[name="tech-doc-style"]'):
            meta.decompose()
        # 已打包的文档把图源放在 main 外。重命名时一并更新本篇的引用。
        for cls, attr, _ in SOURCES.values():
            renamed = {}
            for script in frag.select(f"script.{cls}[data-name]"):
                old = script["data-name"]
                script["data-name"] = renamed[old] = unique_name(old, used)
                sources.append(script.extract())
            for image in frag.select(f"[{attr}]"):
                old = image[attr]
                if old not in renamed:
                    renamed[old] = unique_name(old, used)
                image[attr] = renamed[old]
        for mask in frag.select('mask[id^="diagram-"]'):
            old = mask["id"]
            mask["id"] = f"part-{index}-{old}"
            for shape in frag.find_all(mask=f"url(#{old})"):
                shape["mask"] = f'url(#{mask["id"]})'
        for page in pages:
            node = page["node"]
            for a_tag in node.find_all("a", href=True):
                href = a_tag["href"]
                path_part, _, frag_id = href.partition("#")
                if path_part and Path(unquote(path_part)).name in names and not is_remote(href):
                    target = local_path(path_part, p.parent)
                    if target not in first_slug:
                        target = names[Path(unquote(path_part)).name]
                    a_tag["href"] = f"#{frag_id or first_slug[target]}"
            # 片段里的相对图片路径按片段所在目录解析，先转成绝对路径
            for img in node.select("img[src]"):
                src = img["src"]
                if not src.startswith("data:") and not is_remote(src):
                    img["src"] = local_path(src, p.parent).as_uri()
        collect_wiki(frag, index, terms, articles, figures)
        for page in pages:
            attrs = "".join(f' {k}="{escape(v, quote=True)}"' if v != "" else f" {k}"
                            for k, v in page["attrs"].items())
            body.append(f'<article data-page="{escape(page["slug"], quote=True)}" '
                        f'data-title="{escape(page["title"], quote=True)}"{attrs}>\n'
                        f'{page["node"].decode_contents()}\n</article>')
    raw = template_html(a.title, "\n".join(body), style, getattr(a, "minutes", DEFAULT_MINUTES),
                        getattr(a, "reader", "") or "")
    if articles:
        from wiki import inject
        raw = inject(raw, terms, "".join(articles), "".join(figures), web=True)
    soup = BeautifulSoup(raw, "html.parser")
    for source in sources:
        soup.body.append(source)
    warnings: list[str] = []
    pack_soup(soup, a.output.resolve().parent, a.max_width, warnings)
    return write_out(soup, a.output.resolve(), warnings)


def cmd_new(a) -> int:
    out = a.doc.resolve()
    if out.exists():
        raise Fail(f"已存在，不覆盖：{out}")
    if a.minutes <= 0:
        raise Fail("--minutes 必须是正整数")
    out.parent.mkdir(parents=True, exist_ok=True)
    body = f'''<article data-page="overview" data-title="{escape(a.title, quote=True)}">
<p class="lead"><!-- 一句话答案 -->一句话答案。</p>
<section>
<h2>读者的问题？</h2>
<p>一句回答。</p>
<div class="cards"><article><h3>要点</h3><p>说明</p></article><article><h3>要点</h3><p>说明</p></article></div>
<aside class="callout tip"><b>结论</b>需要读者记住或拍板的一句话。</aside>
<details data-drawer><summary>查看依据</summary><p>原文与细节</p></details>
</section>
</article>
<!-- 多页时继续写 article：data-page 唯一 slug（作 #路由），data-title 页标题，
     data-tab 顶栏分区，data-group 侧栏分组，data-ref 标参考页（不计入主线预算）。 -->'''
    out.write_text(template_html(a.title, body, a.style, a.minutes, a.reader or ""), encoding="utf-8")
    print(f"已新建 {out}")
    print(BRIEF)
    return 0


def cmd_extract(a) -> int:
    soup = BeautifulSoup(a.doc.read_text(encoding="utf-8"), "html.parser")
    a.outdir.mkdir(parents=True, exist_ok=True)
    n = 0
    for kind, (cls, attr, ext) in SOURCES.items():
        for s in soup.select(f"script.{cls}"):
            name = s.get("data-name") or f"figure-{n}"
            out = a.outdir / f"{name}{ext}"
            out.write_text(json.dumps(json.loads(s.string or "{}"), ensure_ascii=False, indent=2), encoding="utf-8")
            print(out.resolve())
            n += 1
    print(f"还原 {n} 份。重新渲染后用指向新图的 <img> 替换原图，保留 data-diagram 或 data-excalidraw 和图注，再跑 pack。")
    return 0


def add_reader_arguments(p) -> None:
    p.add_argument("--minutes", type=int, default=DEFAULT_MINUTES,
                   help="读者阅读时间（分钟），写进 meta，主线字数预算按每分钟 300 字算（默认 %(default)s）")
    p.add_argument("--reader", default="", help="一句读者描述，写进 meta，供外审判断读者能否看懂")


def main() -> int:
    from doc_styles import add_style_argument

    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="单文件 HTML 文档打包")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("doc", type=Path); p.add_argument("--title", required=True)
    add_style_argument(p)
    add_reader_arguments(p)
    p = sub.add_parser("pack"); p.add_argument("doc", type=Path); p.add_argument("-o", "--output", type=Path)
    p.add_argument("--source", type=Path, action="append",
                   help="按 Markdown 原文或 HTML 默认可见文字核对数字；可给多次，也可给目录（递归取 md、txt、html）")
    p.add_argument("--max-width", type=int, default=2000, help="位图宽于此值时等比缩小，0 表示不缩")
    p = sub.add_parser("assemble"); p.add_argument("parts", nargs="+", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True); p.add_argument("--title", required=True)
    p.add_argument("--max-width", type=int, default=2000)
    add_style_argument(p, inherit=True)
    add_reader_arguments(p)
    p = sub.add_parser("extract"); p.add_argument("doc", type=Path); p.add_argument("outdir", type=Path)
    a = ap.parse_args()
    try:
        return {"new": cmd_new, "pack": cmd_pack, "assemble": cmd_assemble, "extract": cmd_extract}[a.cmd](a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return e.code
    finally:
        if a.cmd in ("pack", "assemble"):
            print(REMINDER)


if __name__ == "__main__":
    sys.exit(main())
