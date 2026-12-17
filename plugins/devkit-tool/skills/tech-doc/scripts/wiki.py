# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""tech-doc 网页与简报共用词条库。正文里的名词悬停看释义、点开看原文。

只用标准库，`python3 wiki.py …` 与 `uv run wiki.py …` 都能跑。网页与简报的流程、判据都在 references/wiki.md（网页看其中「网页场景」一节）。

子命令：
    wiki.py quotes <wiki.json> --root <原文仓根> [--root …]
        按每条 quote 的 src + line 从原文取整行写进 text（去掉 markdown 行内链接与引用式链接），
        已有 text 的核对它是不是原文行的子串。改写 wiki.json 本身。
    wiki.py build <deck.html> [--wiki <wiki.json>]
        把词条库、样式、悬浮卡与弹窗脚本注入页面（原地改写）。词面在可挂区域里每次出现都挂。不给 --wiki 时读页面里上次嵌入的词条库，
        可在 PACK 之后反复重跑：先剥掉上次注入的全部内容与自动加的链接，再重新挂。
    wiki.py review <deck.html> --out <目录>
        导出给审核子代理读的材料：slides.txt（逐页正文，已挂的写成 ⟦词面→id⟧）、
        hl_unlinked.txt（重点标记里还有未挂文字的元素）、entries.txt（词条一览）。
    wiki.py extract <deck.html> <wiki.json>
        把简报里嵌入的词条库取回成文件，改完再 build --wiki。

wiki.json 结构：
    {
      "block":   ["项目", "方案"],                 # 一词多义的常用词：全局不挂，只能经 pages 指定
      "aliases": {"词面": "词条id"},               # 全局补充别名（词条 title/aliases 之外）
      "pages":   {"3": {"词面": "词条id", "某词": null}},   # 按页指定；null = 该页不挂这个词面
      "links":   [{"prefix": "docs/", "url": "https://git.example.com/g/r/blob/<rev>/docs/{path}#L{line}"}],
      "figs":    {"flow": {"src": "/abs/figures/flow.svg", "caption": "审批流程"}},  # 用 svg-diagram --inline --tokens <简报 HTML> 渲染
      "entries": [{"id": "", "title": "", "aliases": [], "summary": "", "related": [], "figs": ["flow"],
                   "quotes": [{"src": "docs/x.md", "line": 12, "text": ""}]}]
    }
    summary 只取两种形态：「原文逐字片段」（只有这一对「」作摘句边界；片段可用 …… 连接；片段里原文自带的「」改写成『』）或 "AI 理解：≤20 字"。

退出码：0 通过（可能有提醒）；1 输入缺失或格式错；2 有不合格项（quote 对不上原文、页映射指向
不存在的词条或词面不在该页），stderr 逐条列出。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

SKILL_DIR = Path(__file__).resolve().parent.parent
CSS_FILE = SKILL_DIR / "assets" / "wiki.css"
JS_FILE = SKILL_DIR / "assets" / "wiki.js"

QUOTE_MAX = 600
# 不挂链接的元素：封面大标题、已有超链接
NOLINK_TAGS = {"h1", "a"}
# 重点标记：review 导出 hl_unlinked.txt 时按它找「重点标记里还有没挂的字」。挂链接不分重点与普通正文，每次出现都挂
HL_TAGS = {"b", "strong", "h2", "h3", "th"}
HL_CLASSES = {"hl", "bluf", "ask", "lead", "yes", "no", "what", "tag"}
VOID = {"br", "img", "hr", "meta", "link", "input", "wbr", "col", "source", "area", "base", "embed", "track"}

CSS_BEGIN, CSS_END = "/* wiki:begin */", "/* wiki:end */"
BODY_BEGIN, BODY_END = "<!-- wiki:begin -->", "<!-- wiki:end -->"
AUTO_SPAN = re.compile(r'<span\b[^>]*\bdata-auto\b[^>]*>([^<]*)</span>')
SLIDES_START = re.compile(r'<section\b[^>]*class="slide\b')
SLIDES_END = re.compile(r'<div\b[^>]*id="crumb"')
NOTES = re.compile(r'<aside\b[^>]*class="notes"[^>]*>.*?</aside>', re.S)


class Fail(Exception):
    pass


# ---------- 原文取句 ----------

def strip_md_links(t: str) -> str:
    """[文字](url) 与引用式 [文字][标签] 只留文字。"""
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    return re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", t)


def source_line(roots: list[Path], src: str, line: int) -> str:
    for r in roots:
        p = r / src
        if p.is_file():
            lines = p.read_text(encoding="utf-8").split("\n")
            if not 1 <= line <= len(lines):
                raise Fail(f"{src}:{line} 超出文件行数 {len(lines)}")
            return strip_md_links(lines[line - 1]).strip()
    raise Fail(f"{src} 在 --root 下都找不到")


def clip(t: str) -> str:
    if len(t) <= QUOTE_MAX:
        return t
    cut = max(t.rfind(c, 0, QUOTE_MAX) for c in "。；.;")
    return (t[: cut + 1] if cut > 0 else t[:QUOTE_MAX]) + "……"


def fill_quotes(data: dict, roots: list[Path]) -> list[str]:
    errs = []
    for it in data.get("entries", []):
        for q in it.get("quotes", []):
            try:
                full = source_line(roots, q["src"], int(q["line"]))
            except Fail as e:
                errs.append(f"{it['id']}: {e}")
                continue
            if not full:
                errs.append(f"{it['id']}: {q['src']}:{q['line']} 是空行")
                continue
            given = strip_md_links(q.get("text") or "").rstrip("…").strip()
            if not given:
                q["text"] = clip(full)
            elif given not in full:
                errs.append(f"{it['id']}: {q['src']}:{q['line']} 的 text 不是原文行的子串，删掉 text 重跑即按行取原文")
            else:
                q["text"] = given if len(given) < len(full) else clip(full)
    return errs


# ---------- 词条渲染 ----------

def md_inline(t: str) -> str:
    t = html.escape(strip_md_links(t))
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    return t.replace("&lt;br&gt;", "<br>")


def _norm(t: str) -> str:
    return re.sub(r"[\s“”『』\"'*`]", "", strip_md_links(t))


def summary_html(it: dict) -> str:
    s = it.get("summary", "").strip()
    if s.startswith("AI 理解"):
        return '<span class="wtag">AI 理解</span>' + md_inline(re.split(r"[：:]", s, maxsplit=1)[-1].strip())
    # 原文自带的「」在摘句里改写成『』（外层「」是摘句边界），比对时两种括号都不算字。
    allq = re.sub("[「」]", "", _norm("".join(q.get("text", "") for q in it.get("quotes", []))))
    frags = re.findall(r"「([^」]+)」", s)
    outside = re.sub(r"「[^」]+」", "", s).strip("，。；：、 ")
    if frags and not outside and all(_norm(p) in allq for f in frags for p in f.split("……") if _norm(p)):
        return '<span class="wtag ok">原文摘句</span>' + md_inline(s)
    return '<span class="wtag">AI 整理</span>' + md_inline(s)


def src_url(links: list[dict], src: str, line: int) -> str | None:
    for l in links:
        if src.startswith(l["prefix"]):
            return l["url"].replace("{path}", src[len(l["prefix"]):]).replace("{line}", str(line))
    return None


def quote_html(q: dict, links: list[dict]) -> str:
    text = q.get("text", "")
    if text.count("|") >= 2:  # markdown 表格行拆成一行小表
        cells = [c.strip() for c in text.strip().strip("|").split("|")]
        body = '<table class="wq"><tr>' + "".join(f"<td>{md_inline(c)}</td>" for c in cells) + "</tr></table>"
    else:
        body = "<p>" + md_inline(text) + "</p>"
    label = html.escape(f"{q['src']}:{q['line']}")
    url = src_url(links, q["src"], q["line"])
    cite = f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{label}</a>' if url else label
    return f'<blockquote class="wq">{body}<cite>出处：{cite}</cite></blockquote>'


def article_html(it: dict, by: dict, data: dict) -> str:
    figs = "".join(
        f'<figure class="wf" data-fig="{html.escape(f)}"><figcaption>图：'
        f'{html.escape(data.get("figs", {}).get(f, {}).get("caption", f))}</figcaption></figure>'
        for f in it.get("figs", []))
    quotes = "".join(quote_html(q, data.get("links", [])) for q in it.get("quotes", [])) or \
        '<p class="wnone">原文没有专门定义，上面的释义是 AI 理解。</p>'
    rel = [r for r in it.get("related", []) if r in by and r != it["id"]]
    rel_html = ('<div class="wrel">相关词条：' + "、".join(
        f'<a href="#" class="wk" data-k="{r}">{html.escape(by[r]["title"])}</a>' for r in rel) + "</div>") if rel else ""
    return (f'<article data-id="{it["id"]}"><h3>{html.escape(it["title"])}</h3>'
            f'<p class="wsum">{summary_html(it)}</p>{figs}{quotes}{rel_html}</article>')


# ---------- 挂链接 ----------

def term_map(data: dict, by: dict) -> dict[str, str]:
    m: dict[str, str] = {}
    for it in by.values():
        for a in [it["title"], *it.get("aliases", [])]:
            a = a.strip()
            if len(a) >= 2 and a not in m:
                m[a] = it["id"]
    for a in data.get("block", []):
        m.pop(a, None)
    for a, i in data.get("aliases", {}).items():
        m[a] = i
    return m


def wk(i: str, t: str) -> str:
    return f'<span class="wk" data-k="{i}" data-auto tabindex="0">{t}</span>'


def wrap_page(sec: str, terms: dict[str, str], *, web=False) -> tuple[str, set[str]]:
    """返回挂好链接的页面与这一页实际挂上的词面。"""
    if not terms:
        return sec, set()
    keys = sorted(terms, key=len, reverse=True)  # 长词面优先
    pat = re.compile("|".join(re.escape(html.escape(k, quote=False)) for k in keys))
    unesc = {html.escape(k, quote=False): k for k in keys}
    seen: set[str] = set()
    stack: list[tuple[str, bool, bool]] = []  # (标签名, 不挂区, 重点标记)
    out = []
    for p in re.split(r"(<aside\b[^>]*class=\"notes\"[^>]*>.*?</aside>|<!--.*?-->|<[^>]+>)", sec, flags=re.S):
        if not p:
            continue
        if p.startswith("<aside") or p.startswith("<!--"):
            out.append(p)
            continue
        if p.startswith("</"):
            m = re.match(r"</([a-zA-Z0-9]+)", p)
            name = m.group(1).lower() if m else ""
            while stack:
                if stack.pop()[0] == name:
                    break
            out.append(p)
            continue
        if p.startswith("<"):
            m = re.match(r"<([a-zA-Z0-9]+)", p)
            name = m.group(1).lower() if m else ""
            if name and name not in VOID and not p.endswith("/>"):
                cm = re.search(r'class="([^"]*)"', p)
                cls = set(cm.group(1).split()) if cm else set()
                nolink = name in NOLINK_TAGS or (name == "span" and "wk" in cls) or name in ("script", "style")
                if web and name in ("button", "summary", "option", "pre", "code"):
                    nolink = True
                hl = name in HL_TAGS or bool(cls & HL_CLASSES)
                stack.append((name, nolink, hl))
            out.append(p)
            continue
        if any(x[1] for x in stack):
            out.append(p)
            continue

        def rep(mo: re.Match) -> str:
            k = unesc[mo.group(0)]
            seen.add(k)
            return wk(terms[k], mo.group(0))
        out.append(pat.sub(rep, p))
    return "".join(out), seen


def page_text(sec: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", NOTES.sub("", Figures(sec).hide())))


def _comments(s: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(r"<!--.*?-->", s, re.S)]


def _outside(pos: int, spans: list[tuple[int, int]]) -> bool:
    return not any(a <= pos < b for a, b in spans)


def split_deck(s: str) -> tuple[int, int]:
    """幻灯片区：第一个 <section class="slide…">（模板注释里的示例不算）到 #crumb 之前。"""
    cs = _comments(s)
    a = next((m.start() for m in SLIDES_START.finditer(s) if _outside(m.start(), cs)), None)
    b = next((m.start() for m in SLIDES_END.finditer(s) if _outside(m.start(), cs)), None)
    if a is None or b is None or b < a:
        raise Fail("找不到 <section class=\"slide…\"> 或 #crumb：输入不是 tech-doc 起的简报")
    return a, b


def pages_of(region: str) -> list[str]:
    """按 <section class="slide…"> 切页，第 1 页是封面；注释里的 section 不切。"""
    cs = _comments(region)
    cuts = [m.start() for m in SLIDES_START.finditer(region) if _outside(m.start(), cs)]
    return [region[x:y] for x, y in zip(cuts, cuts[1:] + [len(region)])]


# ---------- 注入与剥离 ----------

def strip_injected(s: str) -> str:
    s = re.sub(re.escape(CSS_BEGIN) + r".*?" + re.escape(CSS_END) + r"\n?", "", s, flags=re.S)
    s = re.sub(re.escape(BODY_BEGIN) + r".*?" + re.escape(BODY_END) + r"\n?", "", s, flags=re.S)
    prev = None
    while prev != s:
        prev, s = s, AUTO_SPAN.sub(r"\1", s)
    return s


def embedded(s: str) -> dict | None:
    m = re.search(r'<script\b[^>]*id="wiki-data"[^>]*>(.*?)</script>', s, re.S)
    return json.loads(m.group(1).replace("<\\/", "</")) if m else None


class Figures(HTMLParser):
    """记录最外层 SVG 的原文位置，保留嵌套图、属性大小写和源稿名。"""

    def __init__(self, source: str):
        super().__init__()
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer(r"\n", source)]
        self.depth = 0
        self.svgs = []
        self.gallery = {}
        self.in_gallery = False
        self.marker = "<!--wiki-svg-"
        while self.marker in source:
            self.marker += "_"
        self.feed(source)
        self.close()

    def position(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        if not self.depth and tag == "div" and dict(attrs).get("id") == "wiki-figs":
            self.in_gallery = True
        if not self.depth and tag == "img" and self.in_gallery:
            if key := dict(attrs).get("data-fig"):
                self.gallery[key] = self.get_starttag_text()
        if tag == "svg":
            if not self.depth:
                self.start = self.position()
                self.key = dict(attrs).get("data-fig") if self.in_gallery else None
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == "div" and not self.depth:
            self.in_gallery = False
        if tag == "svg" and self.depth:
            self.depth -= 1
            if not self.depth:
                end = self.source.index(">", self.position()) + 1
                self.svgs.append((self.start, end))
                if self.key:
                    self.gallery[self.key] = self.source[self.start:end]

    def hide(self):
        """用注释占住图的位置，挂词、校验、统计和审阅都只看正文。"""
        parts, last = [], 0
        for i, (start, end) in enumerate(self.svgs):
            parts.extend((self.source[last:start], f"{self.marker}{i}-->"))
            last = end
        return "".join(parts) + self.source[last:]

    def restore(self, text):
        def original(match):
            start, end = self.svgs[int(match[1])]
            return self.source[start:end]
        return re.sub(re.escape(self.marker) + r"(\d+)-->", original, text)


def fig_tag(k: str, v: dict, old: dict[str, str]) -> str:
    """源文件在就用源文件（改过的图才生效），不在才沿用上次打包进来的那张。"""
    if Path(v["src"]).is_file():
        # 重渲染时沿用打包名，保证替换同一份图源。
        name = re.search(r'\b(data-diagram|data-excalidraw)="[^"]+"', old.get(k, "").partition(">")[0])
        attr = name[0] + " " if name else ""
        return (f'<img {attr}data-fig="{html.escape(k)}" src="{html.escape(v["src"])}" '
                f'alt="{html.escape(v.get("caption", k))}">')
    if k in old:
        return old[k]
    raise Fail(f"图 {k} 的源文件 {v['src']} 不存在，简报里也没有上次打包的这张图")


def validate(data: dict, by: dict, pages: list[str]) -> tuple[list[str], list[str]]:
    errs, warns = [], []
    for it in data.get("entries", []):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", it.get("id", "")):
            errs.append(f"词条 id 只用小写字母、数字、短横线：{it.get('id')!r}")
        s = it.get("summary", "")
        if s.startswith("AI 理解") and len(re.split(r"[：:]", s, maxsplit=1)[-1].strip()) > 20:
            warns.append(f"{it['id']}: AI 理解超过 20 字，长了就该找原文")
        for r in it.get("related", []):
            if r not in by:
                warns.append(f"{it['id']}: related 指向不存在的词条 {r}")
        for f in it.get("figs", []):
            if f not in data.get("figs", {}):
                errs.append(f"{it['id']}: 图 {f} 没在 figs 里登记")
    for a, i in data.get("aliases", {}).items():
        if i not in by:
            errs.append(f"aliases「{a}」指向不存在的词条 {i}")
    for pno, m in data.get("pages", {}).items():
        n = int(pno)
        if not 1 <= n <= len(pages):
            errs.append(f"pages 第 {pno} 页不存在（共 {len(pages)} 页）")
            continue
        txt = page_text(pages[n - 1])
        for k, v in m.items():
            if v is not None and v not in by:
                errs.append(f"pages 第 {pno} 页「{k}」指向不存在的词条 {v}")
            if k not in txt:
                errs.append(f"pages 第 {pno} 页没有词面「{k}」（要逐字是该页正文的子串）")
    return errs, warns


def region_pages(s):
    if 'data-tech-doc="web"' in s:
        main = re.search(r"<main\b[^>]*>(.*?)</main>", s, re.S)
        if not main:
            raise Fail("网页缺少 main 正文")
        return main.start(1), main.end(1), [main[1]]
    a, b = split_deck(s)
    return a, b, pages_of(s[a:b])


def inject(s: str, data: dict, articles: str, figs: str, web: bool) -> str:
    """正文已挂词。合篇与单篇共用同一份浮窗、脚本和词条库。"""
    if web:
        popup = '<dialog id="wiki-pop" hidden aria-label="完整词条"><div class="wbox">'
    else:
        popup = '<div id="wiki-pop" hidden><div class="wbox" role="dialog" aria-modal="true">'
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    store = (
        BODY_BEGIN
        + '<script type="application/json" id="wiki-data">' + payload + "</script>"
        + '<div id="wiki-store" hidden>' + articles + "</div>"
        + '<div id="wiki-figs" hidden>' + figs + "</div>"
        + popup
        + '<div class="wbar"><button type="button" id="wback">‹ 返回</button><span id="wpath"></span>'
        '<button type="button" id="wclose">关闭 Esc</button></div><div id="wbody"></div></div>'
        + ("</dialog>" if web else "</div>")
        + "<script>" + JS_FILE.read_text(encoding="utf-8") + "</script>" + BODY_END + "\n")
    s = s.replace("</style>", CSS_BEGIN + "\n" + CSS_FILE.read_text(encoding="utf-8") + CSS_END + "\n</style>", 1)
    return s.replace("</body>", store + "</body>", 1)


def build(s: str, data: dict) -> tuple[str, dict]:
    drawings = Figures(s)
    s = strip_injected(drawings.hide())
    by: dict = {}
    for it in data.get("entries", []):
        if it["id"] in by:
            raise Fail(f"重复的词条 id：{it['id']}")
        by[it["id"]] = it
    a, b, pages = region_pages(s)
    web = 'data-tech-doc="web"' in s
    errs, warns = validate(data, by, pages)
    if errs:
        raise Fail("\n".join(errs))
    base = term_map(data, by)
    new_pages = []
    for i, sec in enumerate(pages, 1):
        t = dict(base)
        pm = data.get("pages", {}).get(str(i), {})
        for k, v in pm.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        page, hit = wrap_page(sec, t, web=web)
        new_pages.append(page)
        for k, v in pm.items():
            if v is not None and k not in hit:
                warns.append(f"pages 第 {i} 页「{k}」一处都没挂上：词面跨了标签、只在 h1 或超链接里，"
                             "或被更长的词面先匹配走了")
    region = "".join(new_pages)
    figs = "".join(fig_tag(k, v, drawings.gallery) for k, v in data.get("figs", {}).items())
    articles = "".join(article_html(it, by, data) for it in by.values())
    s = inject(s[:a] + region + s[b:], data, articles, figs, web)
    used = set(re.findall(r'class="wk" data-k="([^"]+)" data-auto', region))
    stats = {"entries": len(by), "linked_entries": len(used), "links": region.count("data-auto"),
             "unused": sorted(set(by) - used), "warns": warns}
    return drawings.restore(s), stats


# ---------- 审阅材料 ----------

HL_EL = re.compile(
    r"<(b|strong|h2|h3|th)\b[^>]*>(.*?)</\1>"
    r"|<(span|div|p|li|td)\b[^>]*class=\"([^\"]*\b(?:" + "|".join(sorted(HL_CLASSES)) + r")\b[^\"]*)\"[^>]*>(.*?)</\3>",
    re.S)
WK_RE = re.compile(r'<span\b[^>]*class="wk"[^>]*data-k="([^"]+)"[^>]*>(.*?)</span>', re.S)


def review(s: str, out: Path) -> int:
    s = Figures(s).hide()
    _, _, pages = region_pages(s)
    data = embedded(s) or {"entries": []}
    out.mkdir(parents=True, exist_ok=True)
    lines, miss = [], []
    for pno, sec in enumerate(pages, 1):
        body = NOTES.sub("", sec)
        for m in HL_EL.finditer(body):
            inner = m.group(2) if m.group(1) else m.group(5)
            bare = html.unescape(re.sub(r"<[^>]+>", "", WK_RE.sub("", inner))).strip(" ，。；：、（）()")
            if re.search(r"[一-鿿A-Za-z]{2,}", bare):
                shown = html.unescape(re.sub(r"<[^>]+>", "", WK_RE.sub(r"⟦\2→\1⟧", inner))).strip()
                miss.append(f"#{pno} <{m.group(1) or m.group(4)}> {shown}")
        t = WK_RE.sub(r"⟦\2→\1⟧", body)
        t = re.sub(r"</(p|li|tr|h1|h2|h3|div|figcaption)>", "\n", t)
        t = re.sub(r"</t[dh]>", " | ", t)
        t = html.unescape(re.sub(r"<[^>]+>", "", t))
        t = "\n".join(x.strip() for x in t.split("\n") if x.strip())
        lines.append(f"===== #{pno} =====\n{t}\n")
    (out / "slides.txt").write_text("\n".join(lines), encoding="utf-8")
    (out / "hl_unlinked.txt").write_text("\n".join(miss) + "\n", encoding="utf-8")
    (out / "entries.txt").write_text("".join(
        f"{it['id']}\t{it['title']}\t别名={'/'.join(it.get('aliases', []))}\t{it.get('summary', '')}\t出处="
        + ";".join(f"{q['src']}:{q['line']}" for q in it.get("quotes", [])[:2]) + "\n"
        for it in data.get("entries", [])), encoding="utf-8")
    print(f"已写 {out}/slides.txt、hl_unlinked.txt（{len(miss)} 处重点标记仍有未挂文字）、entries.txt（{len(data.get('entries', []))} 条）")
    return 0


# ---------- 命令 ----------

def load_json(p: str) -> dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Fail(f"读不了 {p}：{e}")


def cmd_quotes(a) -> int:
    data = load_json(a.wiki)
    errs = fill_quotes(data, [Path(r) for r in a.root])
    Path(a.wiki).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = sum(len(it.get("quotes", [])) for it in data.get("entries", []))
    if errs:
        print("\n".join("不合格  " + e for e in errs), file=sys.stderr)
        return 2
    print(f"quote {n} 条已按原文行取齐并核对")
    return 0


def cmd_build(a) -> int:
    p = Path(a.deck)
    s = p.read_text(encoding="utf-8")
    data = load_json(a.wiki) if a.wiki else embedded(s)
    if data is None:
        raise Fail("页面里没有嵌入的词条库，首次构建要给 --wiki")
    try:
        s, st = build(s, data)
    except Fail as e:
        print("\n".join("不合格  " + x for x in str(e).split("\n")), file=sys.stderr)
        return 2
    p.write_text(s, encoding="utf-8")
    for w in st["warns"]:
        print("提醒  " + w)
    print(f"词条 {st['entries']} 条，正文挂上 {st['linked_entries']} 条，共 {st['links']} 处可点")
    if st["unused"]:
        print("提醒  正文里没挂上的词条（检查别名或 pages）：" + "、".join(st["unused"]))
    return 0


def cmd_review(a) -> int:
    return review(Path(a.deck).read_text(encoding="utf-8"), Path(a.out))


def cmd_extract(a) -> int:
    data = embedded(Path(a.deck).read_text(encoding="utf-8"))
    if data is None:
        raise Fail("页面里没有嵌入的词条库")
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"已取回 {a.out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="tech-doc 简报的词条弹窗")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("quotes"); p.add_argument("wiki"); p.add_argument("--root", action="append", required=True)
    p.set_defaults(f=cmd_quotes)
    p = sub.add_parser("build"); p.add_argument("deck"); p.add_argument("--wiki"); p.set_defaults(f=cmd_build)
    p = sub.add_parser("review"); p.add_argument("deck"); p.add_argument("--out", required=True); p.set_defaults(f=cmd_review)
    p = sub.add_parser("extract"); p.add_argument("deck"); p.add_argument("out"); p.set_defaults(f=cmd_extract)
    a = ap.parse_args()
    try:
        return a.f(a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
