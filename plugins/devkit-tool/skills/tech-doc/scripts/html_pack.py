# /// script
# requires-python = ">=3.9"
# dependencies = ["beautifulsoup4>=4.12", "pillow>=10"]
# ///
"""单文件 HTML 文档的打包工具：SVG 图内联，位图转 base64，源稿一并藏进文件，并自动生成目录。

子命令（由 uv 按上方 PEP 723 声明自动装依赖）：
    uv run html_pack.py new <doc.html> --title 标题 [--style <id>]
        按 assets/doc-template.html 新建一份空文档，正文写在 <main> 里。
    uv run html_pack.py pack <doc.html> [-o out.html] [--max-width 2000] [--source 原文.md或.html]
        把本地 SVG 内联，位图转为 data URI，并把图的源稿嵌进文件：
          - 图片旁有同名 .excalidraw → <script type="application/json" class="excalidraw-src">；
          - 否则图片本身或同名 .svg 里嵌着 <metadata id="diagram-spec">，或图片旁有同名 svg-diagram
            描述 .json（顶层含九种布局键之一）→ <script ... class="diagram-src">。
        填充 <nav class="toc">，做离线自检。网页稿按 references/web.md 检查主视觉和首帧密度。
        默认原地改写。
    uv run html_pack.py assemble <part1.html> [<part2.html> ...] -o out.html --title 标题 [--style <id>]
        多篇正文片段或文档的 <main> 按顺序拼进模板，篇间链接
        `20-essence.html#某id` 改写成页内 `#某id`，再执行 pack。
    uv run html_pack.py extract <doc.html> <输出目录>
        把内嵌源稿还原成文件：svg-diagram 描述 → <名>.json，Excalidraw → <名>.excalidraw，
        供改图后重新渲染、再 pack 回去。

退出码：0 成功；1 输入缺失、图片缺失、模板占位符没替换、id 重复；2 含 mermaid。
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

from bs4 import BeautifulSoup, Tag

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "assets" / "doc-template.html"
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}
BRIEF = """设计简报｜按网页设计老手的标准制作公开发布的互动式网页。兼顾审美与实用，避免把 Word / md 整篇搬上屏幕。
首屏一句话回答。每节只讲一个问题。默认只露主线，细节、原文、明细表和风险清单点开再看。
一屏一个焦点。用留白、字号层级和对齐保持克制冷静。避开渐变字、emoji、成排徽章、满页卡片和滥用动效。
让每个筛选、切换和点选详情回答真实问题。检查键盘、窄屏和 prefers-reduced-motion。
拍板所需的论证与选项始终可见。用「展开全部」核对通读和打印。先读 references/web.md。"""
REMINDER = "设计复核｜按公开发布的互动式网页交付，避免 Word / md 全文平铺。首屏一句答案，每节一问一焦点，只露主线和拍板论证与选项，详情可全部展开。保持克制冷静，兼顾审美与实用。检查键盘、窄屏与减弱动效。交付前跑 web_review.py 外审。"
WARN_BYTES = 20 * 1024 * 1024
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


def template_html(title: str, body: str, style: str | None = None) -> str:
    from doc_styles import styled_template
    t = styled_template(TEMPLATE, style) if style else TEMPLATE.read_text(encoding="utf-8")
    for name in ("css", "js"):
        asset = TEMPLATE.with_name(f"web.{name}").read_text(encoding="utf-8")
        t = t.replace("{{WEB_" + name.upper() + "}}", asset)
    return t.replace("{{TITLE}}", escape(title)).replace("{{BODY}}", body)


# ---------- pack ----------

def encode_image(p: Path, max_width: int) -> str:
    data = p.read_bytes()
    mime = MIME.get(p.suffix.lower(), "application/octet-stream")
    if mime in ("image/png", "image/jpeg", "image/webp") and max_width > 0:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            if im.width > max_width:
                im = im.resize((max_width, round(im.height * max_width / im.width)), Image.LANCZOS)
                buf = io.BytesIO()
                fmt = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}[mime]
                im.save(buf, fmt, optimize=True, **({"quality": 88} if fmt != "PNG" else {}))
                if buf.tell() < len(data):
                    data = buf.getvalue()
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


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
    if nav is None or (nav.contents and not nav.get("data-auto")):
        return  # 没有目录位，或作者手写了目录
    nav.clear()
    nav["data-auto"] = "1"
    if soup.select_one('html[data-tech-doc="web"]'):
        for i, section in enumerate(soup.select("main section"), 1):
            head = section.find(["h1", "h2", "h3"])
            label = section.get("data-nav") or (head.get_text(strip=True) if head else f"第 {i} 节")
            if not section.get("id"):
                section["id"] = unique_name(slugify(label), seen)
            link = soup.new_tag("a", href="#" + section["id"])
            link.string = label
            nav.append(link)
        return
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


def pack_soup(soup: BeautifulSoup, base: Path, max_width: int, warnings: list[str]) -> None:
    # 显式 data-diagram / data-excalidraw 用于改图时替换旧稿。仅给自动命名的图分配新名字。
    used = {tag["data-name"] for tag in soup.select("script[data-name]")}
    for _, attr, _ in SOURCES.values():
        used.update(tag[attr] for tag in soup.select(f"[{attr}]"))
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
            img["src"] = encode_image(p, max_width)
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
    fill_toc(soup)


def check_packed(soup: BeautifulSoup, raw: str, warnings: list[str], source=None) -> None:
    """打包与只读外审共用同一套成品检查。"""
    from web_checks import inspect_web
    inspect_web(soup, warnings, source)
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
    n_img += len(soup.select("svg"))
    n_dia = len(soup.select("script.diagram-src"))
    n_exc = len(soup.select("script.excalidraw-src"))
    print(f"已生成 {out.resolve()}（{size / 1024:.0f} KB，内嵌图片 {n_img} 张，svg-diagram 描述 {n_dia} 份，Excalidraw 源稿 {n_exc} 份，警告 {len(set(warnings))} 条）")
    return 0


def cmd_pack(a) -> int:
    from web_checks import read_source
    src = a.doc.resolve()
    if not src.is_file():
        raise Fail(f"输入不存在：{src}")
    soup = BeautifulSoup(src.read_text(encoding="utf-8"), "html.parser")
    warnings: list[str] = []
    pack_soup(soup, src.parent, a.max_width, warnings)
    source = getattr(a, "source", None)
    if source and not source.is_file():
        raise Fail(f"原文不存在：{source}")
    return write_out(soup, (a.output or src).resolve(), warnings,
                     read_source(source) if source else None)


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


def cmd_assemble(a) -> int:
    from doc_styles import STYLE_IDS

    parts = [p.resolve() for p in a.parts]
    for p in parts:
        if not p.is_file():
            raise Fail(f"输入不存在：{p}")
    used_ids = set()
    part_ids = {p: unique_name(f"part-{p.stem}", used_ids) for p in parts}
    names = {p.name: p for p in parts}

    body, sources = [], []
    terms = {"entries": [], "figs": {}, "aliases": {}, "links": []}
    articles, figures = [], []
    lead = ""
    style = a.style
    used = set()
    for index, p in enumerate(parts):
        frag = BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser")
        if index == 0 and not style:
            meta = frag.select_one('meta[name="tech-doc-style"]')
            style = (meta.get("content") if meta else None) or STYLE_IDS[0]
            if style not in STYLE_IDS:
                raise Fail(f"{p} 的风格 id 无效：{style}。用 --style 指定合篇风格。")
        for meta in frag.select('meta[name="tech-doc-style"]'):
            meta.decompose()
        inner = frag.main or frag.body or frag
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
        for a_tag in inner.find_all("a", href=True):
            href = a_tag["href"]
            path_part, _, frag_id = href.partition("#")
            if path_part and Path(unquote(path_part)).name in names and not is_remote(href):
                target = local_path(path_part, p.parent)
                if target not in part_ids:
                    target = names[Path(unquote(path_part)).name]
                a_tag["href"] = f"#{frag_id or part_ids[target]}"
        # 片段里的相对图片路径按片段所在目录解析，先转成绝对路径
        for img in frag.select("img[src]"):
            s = img["src"]
            if not s.startswith("data:") and not is_remote(s):
                img["src"] = local_path(s, p.parent).as_uri()
        collect_wiki(frag, index, terms, articles, figures)
        # 保留各篇的锚点。完整网页的首篇导语作为全篇首屏。
        hero = inner.select_one(".hero")
        if index == 0 and hero:
            lead = "".join(str(x.extract()) for x in hero.select(".lead,.meta,.panorama"))
        if hero and not hero.get_text(strip=True) and not hero.select_one("img,svg"):
            hero.decompose()
        if inner.h1:
            inner.h1.name = "h2"
        tag = "article" if inner.section else "section"
        body.append(f'<{tag} class="part" id="{escape(part_ids[p])}">\n{inner.decode_contents()}\n</{tag}>')
    body.insert(0, f'<header class="hero"><h1>{escape(a.title)}</h1>{lead}</header>')
    raw = template_html(a.title, "\n".join(body), style)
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
    out.parent.mkdir(parents=True, exist_ok=True)
    body = f'''<header class="hero">
<h1>{escape(a.title)}</h1>
<p class="lead"><!-- 一句话答案 --></p>
<p class="meta"><!-- 日期、依据与范围 --></p>
</header>
<!-- 按 references/web.md 复制分节并替换主视觉
<section data-nav="短标题">
<h2>读者的问题？</h2>
<p>一句回答。</p>
<div class="cards"><article><h3>要点</h3><p>说明</p></article></div>
<details data-drawer><summary>查看依据</summary><p>原文与细节</p></details>
</section>
-->'''
    out.write_text(template_html(a.title, body, a.style), encoding="utf-8")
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
    p = sub.add_parser("pack"); p.add_argument("doc", type=Path); p.add_argument("-o", "--output", type=Path)
    p.add_argument("--source", type=Path, help="按 Markdown 原文或 HTML 默认可见文字核对主线数字")
    p.add_argument("--max-width", type=int, default=2000, help="位图宽于此值时等比缩小，0 表示不缩")
    p = sub.add_parser("assemble"); p.add_argument("parts", nargs="+", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True); p.add_argument("--title", required=True)
    p.add_argument("--max-width", type=int, default=2000)
    add_style_argument(p, inherit=True)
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
